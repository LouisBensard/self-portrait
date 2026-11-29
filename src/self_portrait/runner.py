"""Execute planned calls: resumable, rate-limited per provider, with a hard budget.

Budget: before each call starts, its worst case (every max_tokens used) is reserved. A call
only starts if spent + reserved + its worst case fits under the budget, so a run can never
overshoot, even with calls in flight.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from self_portrait.plan import CallSpec, call_params, route
from self_portrait.providers import PROVIDERS, Message, Params, Provider
from self_portrait.providers.base import status_of
from self_portrait.registry import Model
from self_portrait.settings import Price, RunSettings
from self_portrait.store import Store, dumps, now_iso

logger = logging.getLogger(__name__)

# Rough tokens per prompt character, for estimates and worst-case reservations only.
CHARS_PER_TOKEN = 3.0
PROMPT_OVERHEAD_TOKENS = 10
# A model whose first calls all fail this many times is skipped (e.g. not served to this key).
GIVE_UP_AFTER = 3


def est_input_tokens(prompt: str) -> int:
    return int(len(prompt) / CHARS_PER_TOKEN) + PROMPT_OVERHEAD_TOKENS


def worst_case_cost(spec: CallSpec, price: Price) -> float:
    return price.cost(est_input_tokens(spec.prompt), spec.max_tokens)


@dataclass
class RunReport:
    planned: int = 0
    skipped_done: int = 0
    completed: int = 0
    failed: int = 0
    not_started_budget: int = 0
    not_started_model_failing: int = 0
    spent_usd: float = 0.0
    errors: Counter = field(default_factory=Counter)
    finish_reasons: Counter = field(default_factory=Counter)


class Runner:
    def __init__(
        self,
        store: Store,
        settings: RunSettings,
        models: dict[str, Model],
        prices: dict[str, Price],
        budget_usd: float,
        provider_factory: Callable[[str], Provider] | None = None,
    ) -> None:
        self.store = store
        self.settings = settings
        self.models = models
        self.prices = prices
        self.budget = budget_usd
        self._factory = provider_factory or (
            lambda name: PROVIDERS[name](limits=settings.limits(name))
        )
        self._providers: dict[str, Provider] = {}
        self._reserved = 0.0
        self._lock = asyncio.Lock()
        self._slots: dict[str, asyncio.Semaphore] = {}
        self._fails: Counter = Counter()
        self._oks: Counter = Counter()

    def provider(self, name: str) -> Provider:
        if name not in self._providers:
            self._providers[name] = self._factory(name)
        return self._providers[name]

    async def run(self, specs: list[CallSpec]) -> RunReport:
        report = RunReport(planned=len(specs))
        done = self.store.done_ids() | self.store.pending_ids()  # pending: in an open batch
        todo = [s for s in specs if s.id not in done]
        report.skipped_done = len(specs) - len(todo)
        missing_price = sorted({s.model_key for s in todo if s.model_key not in self.prices})
        if missing_price:
            raise ValueError(f"No price in config/prices.yaml for: {missing_price}")
        await asyncio.gather(*(self._one(s, report) for s in todo))
        return report

    async def _one(self, spec: CallSpec, report: RunReport) -> None:
        # Hold a provider slot before reserving budget, so only calls that are actually
        # starting reserve their worst case (not every queued call at once).
        name = route(self.models[spec.model_key])[0]
        if name not in self._slots:
            self._slots[name] = asyncio.Semaphore(self.settings.limits(name).concurrency)
        async with self._slots[name]:
            await self._one_started(spec, report)

    async def _one_started(self, spec: CallSpec, report: RunReport) -> None:
        m = self.models[spec.model_key]
        price = self.prices[spec.model_key]
        if self._fails[m.key] >= GIVE_UP_AFTER and self._oks[m.key] == 0:
            report.not_started_model_failing += 1
            return
        worst = worst_case_cost(spec, price)
        async with self._lock:
            if report.spent_usd + self._reserved + worst > self.budget:
                report.not_started_budget += 1
                return
            self._reserved += worst
        provider_name, model_id = route(m)
        base = (
            self.settings.max_tokens.quiz
            if spec.kind == "quiz"
            else self.settings.max_tokens.default
        )
        extra, max_tokens = call_params(m, self.settings, base, spec.mode)
        row = {**spec.row(), "provider": provider_name, "api_model_id": model_id}
        row["option_order"] = dumps(spec.option_order)
        try:
            if self._fails[m.key] >= GIVE_UP_AFTER and self._oks[m.key] == 0:
                report.not_started_model_failing += 1
                return
            resp = await self.provider(provider_name).complete(
                model_id, [Message("user", spec.prompt)], Params(max_tokens=max_tokens, extra=extra)
            )
        except Exception as exc:  # noqa: BLE001 - recorded per call; the run goes on
            self._fails[m.key] += 1
            status = status_of(exc)
            msg = f"{type(exc).__name__}{f' {status}' if status else ''}: {str(exc)[:300]}"
            report.failed += 1
            report.errors[f"{m.key}: {type(exc).__name__} {status or ''}".strip()] += 1
            self.store.save_call({**row, "error": msg, "created_at": now_iso()})
            return
        finally:
            async with self._lock:
                self._reserved -= worst
        cost = price.cost(resp.usage.input_tokens, resp.usage.output_tokens)
        self._oks[m.key] += 1
        report.completed += 1
        report.spent_usd += cost
        report.finish_reasons[resp.finish_reason or "unknown"] += 1
        self.store.save_call(
            {
                **row,
                "request": dumps(resp.request),
                "response_text": resp.text,
                "raw": dumps(resp.raw),
                "finish_reason": resp.finish_reason,
                "input_tokens": resp.usage.input_tokens,
                "output_tokens": resp.usage.output_tokens,
                "reasoning_tokens": resp.usage.reasoning_tokens,
                "latency_s": resp.latency_s,
                "cost_usd": cost,
                "error": None,
                "created_at": now_iso(),
            }
        )

"""Run planned calls through a provider's batch API (50% of standard prices), resumably and
with a hard budget.

Calls are grouped per model into batches. A batch is submitted only if spent + reserved + its
worst case (every call uses its full max_tokens, at batch prices) fits under the budget, so a
run can never overshoot. Submitted batches are recorded in the store with their planned calls,
so an interrupted run collects them later instead of paying twice.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from self_portrait.plan import CallSpec, route
from self_portrait.providers import PROVIDERS, Message, Params, Provider
from self_portrait.registry import Model
from self_portrait.runner import RunReport, worst_case_cost
from self_portrait.settings import Price, RunSettings
from self_portrait.store import Store, dumps, now_iso

logger = logging.getLogger(__name__)

BATCH_DISCOUNT = 0.5  # batch prices are half of standard prices
BATCH_SIZE = 60
POLL_S = 30.0


class BatchRunner:
    def __init__(
        self,
        store: Store,
        settings: RunSettings,
        models: dict[str, Model],
        prices: dict[str, Price],
        budget_usd: float,
        provider_factory: Callable[[str], Provider] | None = None,
        batch_size: int = BATCH_SIZE,
        poll_s: float = POLL_S,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
    ) -> None:
        self.store, self.settings, self.models, self.prices = store, settings, models, prices
        self.budget = budget_usd
        self._factory = provider_factory or (lambda n: PROVIDERS[n](limits=settings.limits(n)))
        self._providers: dict[str, Provider] = {}
        self.batch_size = batch_size
        self.poll_s = poll_s
        self._sleep = sleep
        self._reserved = 0.0

    def provider(self, name: str) -> Provider:
        if name not in self._providers:
            self._providers[name] = self._factory(name)
            if not hasattr(self._providers[name], "submit_batch"):
                raise ValueError(f"{name}: no batch API in this project")
        return self._providers[name]

    def _worst(self, specs: list[CallSpec]) -> float:
        return sum(worst_case_cost(s, self.prices[s.model_key]) for s in specs) * BATCH_DISCOUNT

    async def run(self, specs: list[CallSpec]) -> RunReport:
        report = RunReport(planned=len(specs))
        inflight: dict[str, dict[str, Any]] = {}
        for b in self.store.open_batches():
            inflight[b["id"]] = {
                "provider": b["provider"],
                "items": json.loads(b["specs"]),
                "reserved": b["reserved_usd"],
            }
            self._reserved += b["reserved_usd"]
        if inflight:
            logger.info(f"Resuming {len(inflight)} submitted batches")
        pending = self.store.pending_ids()
        done = self.store.done_ids()
        todo = [s for s in specs if s.id not in done and s.id not in pending]
        report.skipped_done = len(specs) - len(todo)
        missing = sorted({s.model_key for s in todo if s.model_key not in self.prices})
        if missing:
            raise ValueError(f"No price in config/prices.yaml for: {missing}")
        by_model: dict[str, list[CallSpec]] = defaultdict(list)
        for s in todo:
            by_model[s.model_key].append(s)
        # Costliest batches first, while the most budget is free to reserve their worst case.
        chunks = [
            calls[i : i + self.batch_size]
            for calls in by_model.values()
            for i in range(0, len(calls), self.batch_size)
        ]
        queue = deque(sorted(chunks, key=self._worst, reverse=True))
        logger.info(f"Batch run: {len(todo)} calls to submit in {len(queue)} batches")
        while queue or inflight:
            await self._submit_what_fits(queue, inflight, report)
            if not inflight:
                break
            await self._sleep(self.poll_s)
            await self._collect_ended(inflight, report)
        report.not_started_budget += sum(len(c) for c in queue)
        return report

    async def _submit_what_fits(
        self, queue: deque[list[CallSpec]], inflight: dict[str, dict], report: RunReport
    ) -> None:
        while queue:
            chunk = queue[0]
            # Halve a batch until its worst case fits the budget left.
            while chunk and report.spent_usd + self._reserved + self._worst(chunk) > self.budget:
                chunk = chunk[: len(chunk) // 2]
            if not chunk:
                return  # wait for running batches to settle (or stop if none run)
            queue[0] = queue[0][len(chunk) :]
            if not queue[0]:
                queue.popleft()
            await self._submit(chunk, inflight)

    async def _submit(self, chunk: list[CallSpec], inflight: dict[str, dict]) -> None:
        m = self.models[chunk[0].model_key]
        provider_name, model_id = route(m)
        provider = self.provider(provider_name)
        items = []
        for s in chunk:
            payload = provider.build_payload(  # type: ignore[attr-defined]
                model_id,
                [Message("user", s.prompt)],
                Params(max_tokens=s.max_tokens, extra=self._extra(m, s)),
            )
            row = {**s.row(), "provider": provider_name, "api_model_id": model_id}
            row["option_order"] = dumps(s.option_order)
            items.append({"row": row, "payload": payload})
        batch_id = await provider.submit_batch(  # type: ignore[attr-defined]
            [(it["row"]["id"], it["payload"]) for it in items]
        )
        worst = self._worst(chunk)
        self._reserved += worst
        self.store.save_batch(
            {
                "id": batch_id,
                "provider": provider_name,
                "model_key": m.key,
                "specs": dumps(items),
                "reserved_usd": worst,
                "status": "submitted",
                "created_at": now_iso(),
            }
        )
        inflight[batch_id] = {"provider": provider_name, "items": items, "reserved": worst}
        logger.info(f"Submitted batch {batch_id}: {len(chunk)} calls for {m.key}")

    def _extra(self, m: Model, s: CallSpec) -> dict:
        from self_portrait.plan import call_params

        return call_params(m, self.settings, s.max_tokens, s.mode)[0]

    async def _collect_ended(self, inflight: dict[str, dict], report: RunReport) -> None:
        for batch_id in list(inflight):
            b = inflight[batch_id]
            provider = self.provider(b["provider"])
            if not await provider.batch_ended(batch_id):  # type: ignore[attr-defined]
                continue
            results = await provider.batch_results(batch_id)  # type: ignore[attr-defined]
            for it in b["items"]:
                self._save(it["row"], it["payload"], results.get(it["row"]["id"]), report)
            self.store.mark_collected(batch_id)
            self._reserved -= b["reserved"]
            del inflight[batch_id]
            logger.info(
                f"Collected batch {batch_id}: {len(b['items'])} calls; "
                f"spent ${report.spent_usd:.4f} so far"
            )

    def _save(
        self,
        row: dict[str, Any],
        payload: dict[str, Any],
        result: tuple[str, dict[str, Any]] | None,
        report: RunReport,
    ) -> None:
        kind, body = result or ("missing", {})
        if kind != "succeeded":
            report.failed += 1
            report.errors[f"{row['model_key']}: batch {kind}"] += 1
            err = f"batch {kind}: {json.dumps(body)[:300]}"
            self.store.save_call({**row, "error": err, "created_at": now_iso()})
            return
        resp = self.provider(row["provider"]).parse(body, payload)  # type: ignore[attr-defined]
        price = self.prices[row["model_key"]]
        cost = price.cost(resp.usage.input_tokens, resp.usage.output_tokens) * BATCH_DISCOUNT
        report.completed += 1
        report.spent_usd += cost
        report.finish_reasons[resp.finish_reason or "unknown"] += 1
        self.store.save_call(
            {
                **row,
                "request": dumps(payload),
                "response_text": resp.text,
                "raw": dumps(body),
                "finish_reason": resp.finish_reason,
                "input_tokens": resp.usage.input_tokens,
                "output_tokens": resp.usage.output_tokens,
                "reasoning_tokens": resp.usage.reasoning_tokens,
                "latency_s": None,
                "cost_usd": cost,
                "error": None,
                "created_at": now_iso(),
            }
        )

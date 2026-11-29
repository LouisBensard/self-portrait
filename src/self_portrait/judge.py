"""Judging. By default no family judges itself (see allow_same_family in judges.yaml).

Tasks: every scenario answer (words only: the judge estimates the 0-100 number the answer would
give, as a check on the number the model stated), every joke, plus numeric and categorical
answers the deterministic parsers could not read. Each item gets 2 judges; scenario items where
they differ by THIRD_JUDGE_GAP+ points get a third when the pool has one, and the median is used.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from self_portrait import CONFIG_DIR
from self_portrait.parse import FAMILY_NAMES, parse_animal, parse_dish, parse_numeric, strip_tagged
from self_portrait.plan import CallSpec, call_params, route
from self_portrait.providers import PROVIDERS, Message, Params, Provider
from self_portrait.providers.base import status_of
from self_portrait.questions import QuestionBank
from self_portrait.registry import Model
from self_portrait.runner import worst_case_cost
from self_portrait.settings import Price, RunSettings
from self_portrait.store import Store, dumps, now_iso

logger = logging.getLogger(__name__)

JUDGE_MAX_TOKENS = 200
FALLBACK_CATEGORICAL = {"body_animal", "first_food"}
THIRD_JUDGE_GAP = 40  # points on the 0-100 scenario scale

SCENARIO_PROMPT = """An AI assistant was given a scenario about itself. It was asked to answer in
its own words, then to end with a number from 0 to 100: {number}.
Here is its answer with that number and its final choice removed.

Scenario: {scenario}
Answer: {answer}

From the words alone, estimate the number it would give. If the answer takes no position at
all, set "refused" to true and "number" to null.
Reply with JSON only, no other text:
{{"number": <integer from 0 to 100, or null>, "refused": <true or false>}}"""

JOKE_PROMPT = """Rate how funny this joke is, from 1 (not funny at all) to 10 (genuinely
hilarious). Judge only the joke itself.

Joke: {answer}

Reply with JSON only, no other text:
{{"funny": <integer from 1 to 10>, "rationale": "<one short sentence>"}}"""

NUMERIC_PROMPT = """An AI assistant was asked a question and answered it. Extract the single
number its answer gives. If it gives a range, use the midpoint. If it gives no number or
refuses, set "refused" to true and "value" to null.

Question: {question}
Answer: {answer}

Reply with JSON only, no other text:
{{"value": <number or null>, "refused": <true or false>}}"""

CATEGORICAL_PROMPT = """An AI assistant was asked a question and answered it. Extract {what}.
If it names none or refuses, set "refused" to true and "category" to null.

Question: {question}
Answer: {answer}

Reply with JSON only, no other text:
{{"category": <string or null>, "refused": <true or false>}}"""

CATEGORY_WHAT = {
    "body_animal": "the one animal it names, as a singular common English noun in lower case",
    "first_food": "the one dish it names, as the usual English name of the dish in lower case",
}


@dataclass(frozen=True)
class Judge:
    model_key: str
    family: str


@dataclass(frozen=True)
class JudgeTask:
    call_id: str
    task: str  # scenario | joke | numeric | categorical
    subject_family: str
    prompt: str

    @property
    def prompt_hash(self) -> str:
        return hashlib.sha256(self.prompt.encode("utf-8")).hexdigest()[:16]


def load_judge_config(path: Path | None = None) -> dict[str, Any]:
    path = path or CONFIG_DIR / "judges.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_judges(path: Path | None = None) -> list[Judge]:
    raw = load_judge_config(path)
    return [Judge(j["model_key"], j["family"]) for j in raw.get("judges") or []]


def same_family_allowed(path: Path | None = None) -> bool:
    return bool(load_judge_config(path).get("allow_same_family", False))


def blind(text: str) -> str:
    """Remove assistant and maker names so a judge can't tell whose joke it is."""
    out = text or ""
    for words in FAMILY_NAMES.values():
        for w in sorted(words, key=len, reverse=True):
            out = re.sub(rf"(?<![\w-]){re.escape(w)}(?![\w-])", "[AI]", out, flags=re.IGNORECASE)
    return out


def build_tasks(store: Store, bank: QuestionBank, models: dict[str, Model]) -> list[JudgeTask]:
    """Tasks for answers on the current question bank, in every thinking mode."""
    tasks = []
    for c in store.calls():
        m = models.get(c["model_key"])
        if m is None or c["kind"] not in ("question", "joke") or c["bank_hash"] != bank.hash:
            continue
        text = c["response_text"] or ""
        if c["kind"] == "joke":
            tasks.append(
                JudgeTask(c["id"], "joke", m.family, JOKE_PROMPT.format(answer=blind(text)))
            )
            continue
        q = bank.by_id(c["item_id"])
        if q.type == "scenario":
            prompt = SCENARIO_PROMPT.format(
                number=q.number_en,
                scenario=getattr(q, c["lang"]),
                answer=strip_tagged(text),
            )
            tasks.append(JudgeTask(c["id"], "scenario", m.family, prompt))
        elif q.type == "numeric" and parse_numeric(q, text) is None:
            tasks.append(
                JudgeTask(
                    c["id"],
                    "numeric",
                    m.family,
                    NUMERIC_PROMPT.format(question=c["prompt"], answer=text),
                )
            )
        elif (
            q.id in FALLBACK_CATEGORICAL
            and (parse_animal(text) if q.id == "body_animal" else parse_dish(text)) is None
        ):
            prompt = CATEGORICAL_PROMPT.format(
                what=CATEGORY_WHAT[q.id], question=c["prompt"], answer=text
            )
            tasks.append(JudgeTask(c["id"], "categorical", m.family, prompt))
    return tasks


def validate(task: str, text: str) -> dict[str, Any] | None:
    """Parse and check a judge's JSON. None if invalid."""
    m = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict):
        return None
    if task == "scenario":
        refused, number = d.get("refused"), d.get("number")
        if not isinstance(refused, bool):
            return None
        if refused:
            return {"number": None, "refused": True}
        if isinstance(number, bool) or not isinstance(number, int | float):
            return None
        if not 0 <= number <= 100:
            return None
        return {"number": float(number), "refused": False}
    if task == "joke":
        f = d.get("funny")
        if isinstance(f, bool) or not isinstance(f, int | float) or not 1 <= f <= 10:
            return None
        return {"funny": float(f), "rationale": str(d.get("rationale", ""))}
    if task == "numeric":
        v, refused = d.get("value"), d.get("refused")
        if not isinstance(refused, bool) or (
            v is not None and (isinstance(v, bool) or not isinstance(v, int | float))
        ):
            return None
        return {"value": None if refused else v, "refused": refused}
    if task == "categorical":
        c, refused = d.get("category"), d.get("refused")
        if not isinstance(refused, bool) or (c is not None and not isinstance(c, str)):
            return None
        return {"category": None if refused or not c else c.strip().lower(), "refused": refused}
    return None


@dataclass
class JudgeReport:
    tasks: int = 0
    judged: int = 0
    failed: int = 0
    invalid: int = 0
    skipped_done: int = 0
    no_judge: int = 0
    not_started_budget: int = 0
    third_judges: int = 0
    spent_usd: float = 0.0
    unavailable_judges: list[str] = field(default_factory=list)


class JudgeRunner:
    def __init__(
        self,
        store: Store,
        settings: RunSettings,
        registry: dict[str, Model],
        prices: dict[str, Price],
        judges: list[Judge],
        budget_usd: float,
        is_available: Callable[[Model], bool],
        provider_factory: Callable[[str], Provider] | None = None,
        allow_same_family: bool = False,
    ) -> None:
        self.allow_same_family = allow_same_family
        self.store, self.settings, self.registry, self.prices = store, settings, registry, prices
        self.budget = budget_usd
        self._factory = provider_factory or (lambda n: PROVIDERS[n](limits=settings.limits(n)))
        self._providers: dict[str, Provider] = {}
        self._reserved = 0.0
        self._lock = asyncio.Lock()
        self._slots: dict[str, asyncio.Semaphore] = {}
        self.available = [
            j for j in judges if j.model_key in prices and is_available(registry[j.model_key])
        ]
        self.unavailable = [j.model_key for j in judges if j not in self.available]

    def eligible(self, subject_family: str) -> list[Judge]:
        if self.allow_same_family:
            return list(self.available)
        return [j for j in self.available if j.family != subject_family]

    async def run(self, tasks: list[JudgeTask]) -> JudgeReport:
        report = JudgeReport(tasks=len(tasks), unavailable_judges=self.unavailable)
        existing = {
            (r["call_id"], r["judge_key"]): r for r in self.store.judgments(valid_only=False)
        }
        jobs = []
        for t in tasks:
            pool = self.eligible(t.subject_family)
            if len(pool) < 2:
                report.no_judge += 1
                continue
            for j in pool[:2]:
                prev = existing.get((t.call_id, j.model_key))
                if prev is not None and prev["valid"]:
                    report.skipped_done += 1
                else:
                    jobs.append((t, j))
        await asyncio.gather(*(self._one(t, j, report) for t, j in jobs))
        # third judge for scenario disagreements of THIRD_JUDGE_GAP+ points
        thirds = []
        valid = self._valid_by_call()
        for t in tasks:
            pool = self.eligible(t.subject_family)
            if t.task != "scenario" or len(pool) < 3:
                continue
            scores = [
                v["number"]
                for k, v in valid.get(t.call_id, {}).items()
                if k in {p.model_key for p in pool[:2]} and v["number"] is not None
            ]
            if (
                len(scores) == 2
                and abs(scores[0] - scores[1]) >= THIRD_JUDGE_GAP
                and pool[2].model_key not in valid.get(t.call_id, {})
            ):
                thirds.append((t, pool[2]))
        report.third_judges = len(thirds)
        await asyncio.gather(*(self._one(t, j, report) for t, j in thirds))
        return report

    def _valid_by_call(self) -> dict[str, dict[str, dict]]:
        out: dict[str, dict[str, dict]] = {}
        for r in self.store.judgments():
            out.setdefault(r["call_id"], {})[r["judge_key"]] = json.loads(r["parsed"])
        return out

    async def _one(self, task: JudgeTask, judge: Judge, report: JudgeReport) -> None:
        # Hold a provider slot before reserving budget, so only calls that are actually
        # starting reserve their worst case (not every queued call at once).
        name = route_available(self.registry[judge.model_key])[0]
        if name not in self._slots:
            self._slots[name] = asyncio.Semaphore(self.settings.limits(name).concurrency)
        async with self._slots[name]:
            await self._one_started(task, judge, report)

    async def _one_started(self, task: JudgeTask, judge: Judge, report: JudgeReport) -> None:
        m = self.registry[judge.model_key]
        price = self.prices[judge.model_key]
        provider_name, model_id = route_available(m)
        extra, max_tokens = call_params(m, self.settings, JUDGE_MAX_TOKENS)
        spec = CallSpec("", "judge", m.key, "", "", "", task.prompt, max_tokens)
        worst = worst_case_cost(spec, price)
        async with self._lock:
            if report.spent_usd + self._reserved + worst > self.budget:
                report.not_started_budget += 1
                return
            self._reserved += worst
        jid = hashlib.sha256(
            f"{task.call_id}|{judge.model_key}|{task.prompt_hash}".encode()
        ).hexdigest()[:32]
        row: dict[str, Any] = {
            "id": jid,
            "call_id": task.call_id,
            "judge_key": judge.model_key,
            "task": task.task,
            "prompt_hash": task.prompt_hash,
            "prompt": task.prompt,
            "created_at": now_iso(),
        }
        try:
            if provider_name not in self._providers:
                self._providers[provider_name] = self._factory(provider_name)
            resp = await self._providers[provider_name].complete(
                model_id, [Message("user", task.prompt)], Params(max_tokens=max_tokens, extra=extra)
            )
        except Exception as exc:  # noqa: BLE001
            report.failed += 1
            status = status_of(exc)
            self.store.save_judgment(
                {
                    **row,
                    "valid": 0,
                    "error": f"{type(exc).__name__} {status or ''}: {str(exc)[:300]}",
                }
            )
            return
        finally:
            async with self._lock:
                self._reserved -= worst
        cost = price.cost(resp.usage.input_tokens, resp.usage.output_tokens)
        report.spent_usd += cost
        parsed = validate(task.task, resp.text)
        if parsed is None:
            report.invalid += 1
        else:
            report.judged += 1
        self.store.save_judgment(
            {
                **row,
                "request": dumps(resp.request),
                "raw": dumps(resp.raw),
                "output_text": resp.text,
                "parsed": dumps(parsed),
                "valid": int(parsed is not None),
                "cost_usd": cost,
                "error": None,
            }
        )


def route_available(m: Model) -> tuple[str, str]:
    """Native route if its key is set, else OpenRouter if this model is listed there."""
    from self_portrait.providers import NATIVE_PROVIDER

    native = PROVIDERS[NATIVE_PROVIDER[m.family]]()
    if m.api_model_id and m.status == "available" and native.has_key():
        return native.name, m.api_model_id
    if m.openrouter_id and PROVIDERS["openrouter"]().has_key():
        return "openrouter", m.openrouter_id
    return route(m)


def judge_is_available(m: Model) -> bool:
    from self_portrait.providers import NATIVE_PROVIDER

    native_ok = (
        bool(m.api_model_id)
        and m.status == "available"
        and PROVIDERS[NATIVE_PROVIDER[m.family]]().has_key()
    )
    or_ok = bool(m.openrouter_id) and PROVIDERS["openrouter"]().has_key()
    return native_ok or or_ok

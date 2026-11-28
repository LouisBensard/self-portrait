"""Expected and worst-case cost of a planned run, per model.

Expected output tokens are assumptions, not measurements: replace them with pilot averages
once real answers exist (see `expected_from_store`).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from self_portrait.plan import CallSpec
from self_portrait.registry import Model, thinking_mode
from self_portrait.runner import est_input_tokens, worst_case_cost
from self_portrait.settings import Price
from self_portrait.store import Store

# Assumed visible output tokens per call kind, and extra thinking tokens per thinking mode.
ASSUMED_OUTPUT = {"question": 70, "joke": 50, "prediction": 10, "quiz": 25}
ASSUMED_THINKING = {"none": 0, "off": 0, "low": 300, "always": 1000}


@dataclass
class ModelEstimate:
    model_key: str
    calls: int
    input_tokens: int
    output_tokens: int
    expected_usd: float | None
    worst_usd: float | None
    measured: bool  # True when output tokens come from this model's own past calls


def expected_from_store(store: Store) -> dict[tuple[str, str], float]:
    """Mean output tokens per (model, kind) from successful calls already made."""
    rows = store.db.execute(
        "SELECT model_key, kind, AVG(output_tokens) FROM calls "
        "WHERE error IS NULL AND output_tokens IS NOT NULL GROUP BY model_key, kind"
    )
    return {(r[0], r[1]): float(r[2]) for r in rows}


def estimate(
    specs: list[CallSpec],
    models: dict[str, Model],
    prices: dict[str, Price],
    measured: dict[tuple[str, str], float] | None = None,
) -> list[ModelEstimate]:
    measured = measured or {}
    by_model: dict[str, list[CallSpec]] = defaultdict(list)
    for s in specs:
        by_model[s.model_key].append(s)
    out = []
    for key, calls in by_model.items():
        m = models[key]
        price = prices.get(key)
        think = ASSUMED_THINKING[thinking_mode(m)]
        inp = sum(est_input_tokens(c.prompt) for c in calls)
        outp = 0
        used_measured = False
        for c in calls:
            if (key, c.kind) in measured:
                outp += int(measured[(key, c.kind)])
                used_measured = True
            else:
                outp += ASSUMED_OUTPUT[c.kind] + think
        out.append(
            ModelEstimate(
                key,
                len(calls),
                inp,
                outp,
                price.cost(inp, outp) if price else None,
                sum(worst_case_cost(c, price) for c in calls) if price else None,
                used_measured,
            )
        )
    return out

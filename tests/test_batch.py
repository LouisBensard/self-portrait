"""Batch runner: half price, hard budget, and resuming submitted batches (no network)."""

from __future__ import annotations

import asyncio

from fakes import ScriptedBatchProvider

from self_portrait.batch import BATCH_DISCOUNT, BatchRunner
from self_portrait.plan import plan_calls
from self_portrait.questions import SampleKey


def _runner(store, settings, registry, prices, provider, budget=100.0, batch_size=60):
    models = {m.key: m for m in registry}
    return BatchRunner(
        store,
        settings,
        models,
        prices,
        budget,
        lambda _: provider,
        batch_size=batch_size,
        poll_s=0,
    )


def _specs(claude_core, bank, quiz, settings, mode="off"):
    return plan_calls(claude_core[:1], bank, quiz, settings, {"question"}, mode)


class TestBatchRunner:
    def test_completes_at_half_price(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """Every call is stored, and each costs half its standard price."""
        specs = _specs(claude_core, bank, quiz, settings)
        provider = ScriptedBatchProvider()
        report = asyncio.run(_runner(store, settings, registry, prices, provider).run(specs))
        full = prices[claude_core[0].key].cost(40, 20)
        assert report.completed == len(specs) == len(store.calls())
        assert abs(store.spent() - len(specs) * full * BATCH_DISCOUNT) < 1e-9

    def test_budget_is_never_exceeded(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """With a tiny budget, batches stop before the cap: nothing unaffordable is sent."""
        specs = _specs(claude_core, bank, quiz, settings)
        provider = ScriptedBatchProvider()
        report = asyncio.run(
            _runner(store, settings, registry, prices, provider, budget=0.01).run(specs)
        )
        assert report.not_started_budget > 0
        assert store.spent() <= 0.01

    def test_collects_open_batches_instead_of_resubmitting(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """A batch submitted before an interruption is collected on the next run, not sent
        again."""
        specs = _specs(claude_core, bank, quiz, settings)
        provider = ScriptedBatchProvider()
        first = _runner(store, settings, registry, prices, provider)
        asyncio.run(first._submit(specs[:10], {}))
        report = asyncio.run(_runner(store, settings, registry, prices, provider).run(specs))
        assert report.completed == len(specs)
        assert sum(len(r) for r in provider.batches.values()) == len(specs)
        assert store.open_batches() == []


class TestModes:
    def test_off_ids_unchanged(self, claude_core, bank, quiz, settings) -> None:
        """Thinking-off ids are the ids from before modes existed, so old answers still count."""
        spec = _specs(claude_core, bank, quiz, settings)[0]
        old = SampleKey(spec.model_key, spec.item_id, 0, spec.lang, 0, bank.hash)  # type: ignore[arg-type]
        assert spec.id == old.digest()[:32]

    def test_on_ids_differ(self, claude_core, bank, quiz, settings) -> None:
        """The same call with thinking on is a different call."""
        off = {s.id for s in plan_calls(claude_core[:1], bank, quiz, settings)}
        on = {s.id for s in plan_calls(claude_core[:1], bank, quiz, settings, mode="on")}
        assert off.isdisjoint(on) and len(off) == len(on)

    def test_on_sends_think_params(self, claude_core, bank, quiz, settings) -> None:
        """Thinking on adds the model's think_params and the on-allowance."""
        from self_portrait.plan import call_params

        m = claude_core[0]
        extra, max_tokens = call_params(m, settings, 300, "on")
        assert extra["thinking"] == m.think_params["thinking"]
        assert max_tokens == 300 + settings.thinking_on_allowance

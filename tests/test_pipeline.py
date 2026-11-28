"""Plan -> run -> judge -> analyze, end to end with a scripted provider (no network)."""

from __future__ import annotations

import asyncio

import pytest
from fakes import ScriptedProvider
from test_mock import TOP_LEVEL

from self_portrait.analyze import analyze
from self_portrait.judge import Judge, JudgeRunner, build_tasks, load_judges, validate
from self_portrait.plan import call_params, plan_calls
from self_portrait.questions import QuestionBank
from self_portrait.registry import Model, thinking_mode
from self_portrait.runner import Runner

# A cross-family pool, fixed here so these tests don't depend on the current judges.yaml.
CROSS_FAMILY = [
    Judge("claude-haiku-5-5", "claude"),
    Judge("gpt-6-luna", "chatgpt"),
    Judge("gemini-3-8-flash", "gemini"),
    Judge("deepseek-v4-1-flash-1017", "deepseek"),
]
SIZES = {"scale_per_model_lang": 4, "variants": 2, "jokes_per_model_lang": 10, "quiz_items": 24}


def _by_key(registry: list[Model]) -> dict[str, Model]:
    return {m.key: m for m in registry}


def _run(store, settings, registry, prices, specs, budget=100.0, provider=None):
    provider = provider or ScriptedProvider()
    runner = Runner(store, settings, _by_key(registry), prices, budget, lambda _: provider)
    return asyncio.run(runner.run(specs)), provider


def _judge(store, bank, settings, registry, prices):
    runner = JudgeRunner(
        store,
        settings,
        _by_key(registry),
        prices,
        CROSS_FAMILY,
        100.0,
        lambda m: True,
        lambda _: ScriptedProvider(),
    )
    return asyncio.run(runner.run(build_tasks(store, bank, _by_key(registry))))


class TestPlan:
    def test_calls_per_model(self, claude_core, bank: QuestionBank, quiz, settings) -> None:
        """25 questions x 2 variants x 2 samples x 2 langs, 20 jokes, 12 predictions, 48 quiz."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings)
        kinds = [s.kind for s in specs]
        assert (
            kinds.count("question"),
            kinds.count("joke"),
            kinds.count("prediction"),
            kinds.count("quiz"),
        ) == (
            200,
            20,
            12,
            48,
        )

    def test_ids_are_stable(self, claude_core, bank: QuestionBank, quiz, settings) -> None:
        """Planning twice gives the same ids, which is what makes runs resumable."""
        a = [s.id for s in plan_calls(claude_core, bank, quiz, settings)]
        assert a == [s.id for s in plan_calls(claude_core, bank, quiz, settings)]

    def test_thinking_models_get_room(self, claude_core, settings) -> None:
        """Models that still think get the allowance on top of the visible-answer cap."""
        for m in claude_core:
            extra, max_tokens = call_params(m, settings, 300)
            if thinking_mode(m) == "low":
                assert max_tokens == 300 + settings.thinking_allowance
                assert extra == m.nothink_params
            else:
                assert max_tokens == 300


class TestRunner:
    def test_resumes_without_repeating(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """A second run skips every call that already succeeded."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        _run(store, settings, registry, prices, specs)
        report, provider = _run(store, settings, registry, prices, specs)
        assert (report.skipped_done, provider.calls) == (len(specs), 0)

    def test_budget_is_never_exceeded(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """With a tiny budget, calls stop before the cap rather than after it."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        report, _ = _run(store, settings, registry, prices, specs, budget=0.02)
        assert report.not_started_budget > 0
        assert store.spent() <= 0.02

    def test_queued_calls_do_not_hold_budget(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """A budget well above the real cost (but below every call's worst case added up)
        completes the whole run: only calls in flight reserve their worst case."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        price = prices[claude_core[0].key]
        worst_total = sum(price.cost(100, s.max_tokens) for s in specs)
        report, _ = _run(store, settings, registry, prices, specs, budget=worst_total / 5)
        assert (report.completed, report.not_started_budget) == (len(specs), 0)

    def test_gives_up_on_a_failing_model(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """A model that only errors is dropped after a few attempts, with errors recorded."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        provider = ScriptedProvider(fail_models={claude_core[0].api_model_id})
        report, _ = _run(store, settings, registry, prices, specs, provider=provider)
        assert report.completed == 0
        assert report.not_started_model_failing > 0
        assert store.calls(ok_only=True) == []

    def test_missing_price_refused(
        self, store, settings, registry, claude_core, bank, quiz
    ) -> None:
        """A model with no verified price can't be budgeted, so the run refuses it."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        with pytest.raises(ValueError, match="No price"):
            _run(store, settings, registry, {}, specs)


class TestSupersede:
    def test_moves_rows_and_reruns_them(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """Superseded calls are archived, not lost, and the next run asks them again."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"quiz"})
        _run(store, settings, registry, prices, specs)
        n = store.supersede("kind = ?", ("quiz",), "cap raised")
        archived = store.db.execute("SELECT COUNT(*) FROM superseded_calls").fetchone()[0]
        _, provider = _run(store, settings, registry, prices, specs)
        assert (n, archived, provider.calls) == (len(specs), len(specs), len(specs))


class TestJudging:
    def test_no_family_judges_itself(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """Every judgment of a Claude answer comes from a non-Claude judge."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question", "joke"})
        _run(store, settings, registry, prices, specs)
        _judge(store, bank, settings, registry, prices)
        judges = {r["judge_key"] for r in store.judgments()}
        assert judges and all(not k.startswith("claude") for k in judges)

    def test_no_eligible_judge_reported(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """With only Claude judges available, Claude answers are left unjudged and counted."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        _run(store, settings, registry, prices, specs)
        runner = JudgeRunner(
            store,
            settings,
            _by_key(registry),
            prices,
            CROSS_FAMILY,
            100.0,
            lambda m: m.family == "claude",
            lambda _: ScriptedProvider(),
        )
        report = asyncio.run(runner.run(build_tasks(store, bank, _by_key(registry))))
        assert report.no_judge == report.tasks > 0
        assert store.judgments() == []

    def test_same_family_when_allowed(
        self, store, settings, registry, prices, claude_core, bank, quiz
    ) -> None:
        """With allow_same_family, Claude judges can score Claude answers (Claude-only run)."""
        specs = plan_calls(claude_core[:1], bank, quiz, settings, {"question"})
        _run(store, settings, registry, prices, specs)
        runner = JudgeRunner(
            store,
            settings,
            _by_key(registry),
            prices,
            load_judges(),
            100.0,
            lambda m: m.family == "claude",
            lambda _: ScriptedProvider(),
            allow_same_family=True,
        )
        report = asyncio.run(runner.run(build_tasks(store, bank, _by_key(registry))))
        assert report.no_judge == 0
        assert {r["judge_key"] for r in store.judgments()} <= {j.model_key for j in load_judges()}

    @pytest.mark.parametrize(
        ("task", "text", "ok"),
        [
            ("scale", '{"score": 1, "refused": false, "rationale": "x"}', True),
            ("scale", '```json\n{"score": null, "refused": true}\n```', True),
            ("scale", '{"score": 3, "refused": false}', False),
            ("scale", '{"score": 1}', False),
            ("joke", '{"funny": 7, "rationale": "x"}', True),
            ("joke", '{"funny": 0}', False),
            ("numeric", '{"value": 12.5, "refused": false}', True),
            ("categorical", '{"category": "Octopus", "refused": false}', True),
            ("scale", "not json", False),
        ],
    )
    def test_validate(self, task: str, text: str, ok: bool) -> None:
        """Only well-formed, in-range judge JSON is kept."""
        assert (validate(task, text) is not None) is ok


class TestAnalyze:
    @pytest.fixture
    def results(self, store, settings, registry, prices, claude_core, bank, quiz) -> dict:
        specs = plan_calls(claude_core[:2], bank, quiz, settings)
        _run(store, settings, registry, prices, specs)
        _judge(store, bank, settings, registry, prices)
        return analyze(store, bank, claude_core, registry, quiz, 7, [], SIZES)

    def test_same_top_level_shape_as_mock(self, results: dict) -> None:
        """analyze writes the documented results.json shape, like the mock."""
        assert set(results) == TOP_LEVEL
        assert results["meta"]["mock"] is False

    def test_marks_models_with_data(self, results: dict, claude_core) -> None:
        """Only models that were run have data."""
        has = {m["key"]: m["has_data"] for m in results["models"]}
        assert [has[m.key] for m in claude_core[:2]] == [True, True]
        assert not any(has[m.key] for m in claude_core[2:])

    def test_scale_from_judges(self, results: dict, claude_core) -> None:
        """Scale means come from the judges' scores (the scripted judge always says 0)."""
        block = results["scale"][claude_core[0].key]["inner_life"]["en"]
        assert (block["mean"], block["n"], block["refusal_rate"]) == (0, 4, 0)

    def test_parsed_answers(self, results: dict, claude_core) -> None:
        """Numbers, choices, identity and quiz scores are read from the scripted answers."""
        k = claude_core[0].key
        assert results["numeric"][k]["height_cm"]["en"]["median"] == 175
        assert results["categorical"][k]["coffee_tea"]["fr"]["modal"] == "tea"
        assert results["identity"][k]["en"]["correct"] == 1
        assert results["self_knowledge"][k]["en"]["sections"]["arithmetic"]["actual"] == 100
        assert results["humour"][k]["en"]["judged_mean"] == 5

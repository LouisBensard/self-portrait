from __future__ import annotations

from self_portrait.registry import Model, load_core

TOP_LEVEL = {
    "meta",
    "families",
    "models",
    "questions",
    "joke_topics",
    "scenario",
    "numeric",
    "categorical",
    "feud",
    "identity",
    "self_knowledge",
    "humour",
    "methods",
}


class TestMockResults:
    def test_is_flagged_as_mock(self, mock_results: dict) -> None:
        """The site relies on meta.mock to show the badge."""
        assert mock_results["meta"]["mock"] is True

    def test_has_all_top_level_sections(self, mock_results: dict) -> None:
        """Output matches the documented results.json shape."""
        assert set(mock_results) == TOP_LEVEL

    def test_is_deterministic(self, mock_results: dict, mock_results_again: dict) -> None:
        """Same seed and timestamp produce identical output."""
        assert mock_results == mock_results_again

    def test_lists_only_core_models(self, mock_results: dict, registry: list[Model]) -> None:
        """results.json carries the core set only; the full registry stays in models.yaml."""
        core = {m.key for m in load_core(registry)}
        assert {m["key"] for m in mock_results["models"]} == core

    def test_every_core_model_has_scenario_data(
        self, mock_results: dict, registry: list[Model]
    ) -> None:
        """Each core model gets results, so no line on the site has gaps from the mock."""
        assert set(mock_results["scenario"]) == {m.key for m in load_core(registry)}

    def test_scenario_means_in_range(self, mock_results: dict) -> None:
        """Scenario means and CIs stay on the 0-100 scale, with lo <= mean <= hi."""
        for per_q in mock_results["scenario"].values():
            for block in per_q.values():
                for lang in ("en", "fr"):
                    d = block[lang]
                    if d["mean"] is None or d["ci"] is None:
                        continue
                    lo, hi = d["ci"]
                    assert 0 <= lo <= d["mean"] <= hi <= 100

    def test_three_sample_answers(self, mock_results: dict) -> None:
        """Each scenario cell carries at most three representative answers."""
        for per_q in mock_results["scenario"].values():
            for block in per_q.values():
                assert len(block["en"]["samples"]) <= 3

    def test_self_knowledge_scaling(self, mock_results: dict) -> None:
        """gap_scaled follows clamp(gap_pp / 20, -2, 2)."""
        for sk in mock_results["self_knowledge"].values():
            o = sk["en"]["overall"]
            expected = max(-2, min(2, o["gap_pp"] / 20))
            assert abs(o["gap_scaled"] - expected) < 0.01

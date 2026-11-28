from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from self_portrait import CONFIG_DIR
from self_portrait.registry import (
    FAMILIES,
    Model,
    load_core,
    load_registry,
    thinking_mode,
)


class TestRegistryFile:
    def test_keys_are_unique(self, registry: list[Model]) -> None:
        """Every release has its own stable key."""
        keys = [m.key for m in registry]
        assert len(keys) == len(set(keys))

    def test_every_family_has_a_flagship(self, registry: list[Model]) -> None:
        """Each family line needs at least one flagship to draw."""
        flagship_families = {m.family for m in registry if m.flagship}
        assert flagship_families == {f.key for f in FAMILIES}

    def test_no_model_id_is_guessed_before_discovery(self, registry: list[Model]) -> None:
        """Until M1 verifies IDs, unverified entries carry no api_model_id."""
        guessed = [m.key for m in registry if m.status == "unverified" and m.api_model_id]
        assert guessed == []

    def test_sorted_by_release_date(self, registry: list[Model]) -> None:
        """load_registry returns releases oldest first."""
        dates = [m.release_date for m in registry]
        assert dates == sorted(dates)


class TestRegistryValidation:
    def test_duplicate_keys_raise(self, tmp_path: Path) -> None:
        """A duplicated key is a config error, not something to silently merge."""
        entry = (
            "- {key: a, family: claude, display_name: A, tier: opus, flagship: true, "
            "release_date: 2024-01-01, route: native, status: available}\n"
        )
        path = tmp_path / "models.yaml"
        path.write_text(entry * 2)
        with pytest.raises(ValueError, match="Duplicate"):
            load_registry(path)

    def test_verified_date_needs_source(self, tmp_path: Path) -> None:
        """A date marked verified must say where it was verified."""
        path = tmp_path / "models.yaml"
        path.write_text(
            "- {key: a, family: claude, display_name: A, tier: opus, flagship: true, "
            "release_date: 2024-01-01, release_date_verified: true, route: native, "
            "status: available}\n"
        )
        with pytest.raises(ValueError, match="release_source"):
            load_registry(path)


def _registry_file(tmp_path: Path) -> list[Model]:
    path = tmp_path / "models.yaml"
    path.write_text(
        "- {key: a, family: claude, display_name: A, tier: opus, flagship: true, "
        "release_date: 2024-01-01, route: native, status: available}\n"
        "- {key: b, family: claude, display_name: B, tier: opus, flagship: true, "
        "release_date: 2023-01-01, route: none, status: retired}\n"
    )
    return load_registry(path)


class TestCoreSet:
    def test_is_every_native_claude_model(self, registry: list[Model]) -> None:
        """Claude-only run (2026-11-28): every Claude model Anthropic's API still serves."""
        native = {m.key for m in registry if m.family == "claude" and m.route == "native"}
        assert {m.key for m in load_core(registry)} == native
        assert len(native) == 15

    def test_every_model_has_a_verified_price(self, registry: list[Model]) -> None:
        """A run refuses models it can't budget, so every core model needs a sourced price."""
        from self_portrait.settings import load_prices

        prices = load_prices()
        assert all(m.key in prices and prices[m.key].source for m in load_core(registry))

    def test_sorted_by_release_date(self, registry: list[Model]) -> None:
        """load_core returns models oldest first, like load_registry."""
        dates = [m.release_date for m in load_core(registry)]
        assert dates == sorted(dates)


class TestCoreValidation:
    @pytest.mark.parametrize(
        ("models_yaml", "message"),
        [
            ("{claude: [a, a]}", "duplicate: a"),
            ("{claude: [zzz]}", "not in registry: zzz"),
            ("{gemini: [a]}", "a is claude, listed under gemini"),
            ("{claude: [b]}", "no route: b"),
            ("{nope: [a]}", "unknown family: nope"),
        ],
    )
    def test_bad_list_raises(self, tmp_path: Path, models_yaml: str, message: str) -> None:
        """A mistake in the run list stops the run instead of silently changing the set."""
        run = tmp_path / "run.yaml"
        run.write_text(f"models: {models_yaml}\n")
        with pytest.raises(ValueError, match=message):
            load_core(_registry_file(tmp_path), run)


def _model(**kw: object) -> Model:
    base = {
        "key": "x",
        "family": "chatgpt",
        "display_name": "X",
        "tier": "full",
        "flagship": True,
        "release_date": "2026-01-01",
        "route": "native",
        "status": "available",
    }
    return Model.model_validate(base | kw)


class TestThinkingMode:
    @pytest.mark.parametrize(
        ("reasoning", "nothink", "expected"),
        [
            (False, None, "none"),
            (None, None, "none"),
            (True, None, "always"),
            (True, {"reasoning_effort": "none"}, "off"),
            (True, {"reasoning_effort": "minimal"}, "off"),
            (True, {"extra_body": {"thinking": {"type": "disabled"}}}, "off"),
            (True, {"thinking_config": {"thinking_budget": 0}}, "off"),
            (True, {"thinking": {"type": "between_tools"}}, "off"),
            (True, {"thinking_config": {"thinking_budget": 128}}, "low"),
            (True, {"reasoning_effort": "low"}, "low"),
            (True, {"output_config": {"effort": "low"}}, "low"),
        ],
    )
    def test_classifies_minimum_thinking(
        self, reasoning: bool | None, nothink: dict | None, expected: str
    ) -> None:
        """The minimum-thinking setting maps to one of four honest labels."""
        m = _model(reasoning=reasoning, nothink_params=nothink)
        assert thinking_mode(m) == expected

    def test_core_set_split(self, registry: list[Model]) -> None:
        """The 15 Claude models at minimum thinking: 7 never think, 4 off, 4 low."""
        modes = [thinking_mode(m) for m in load_core(registry)]
        assert (modes.count("none"), modes.count("off"), modes.count("low")) == (7, 4, 4)


class TestJudges:
    @pytest.fixture
    def judges(self) -> list[dict]:
        return yaml.safe_load((CONFIG_DIR / "judges.yaml").read_text())["judges"]

    def test_keys_are_reachable_registry_models(
        self, judges: list[dict], registry: list[Model]
    ) -> None:
        """Every judge is a real, callable registry entry of the family it claims."""
        by_key = {m.key: m for m in registry}
        for j in judges:
            m = by_key[j["model_key"]]
            assert m.family == j["family"]
            assert m.route != "none"

    def test_pool_can_judge_every_family(self, judges: list[dict]) -> None:
        """Cross-family: 2 judges plus a tie-breaker outside every family. Same-family
        (Claude-only run): at least 2 distinct judge models."""
        cfg = yaml.safe_load((CONFIG_DIR / "judges.yaml").read_text())
        if cfg.get("allow_same_family"):
            assert len({j["model_key"] for j in judges}) >= 2
        else:
            for f in FAMILIES:
                assert len([j for j in judges if j["family"] != f.key]) >= 3

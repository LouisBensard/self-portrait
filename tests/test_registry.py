from __future__ import annotations

from pathlib import Path

import pytest

from self_portrait.registry import FAMILIES, Model, load_core, load_registry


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
    def test_has_thirty_models(self, registry: list[Model]) -> None:
        """The run set agreed on 2026-11-28 is 30 models."""
        assert len(load_core(registry)) == 30

    def test_covers_every_family(self, registry: list[Model]) -> None:
        """Each family keeps a line of its own."""
        assert {m.family for m in load_core(registry)} == {f.key for f in FAMILIES}

    def test_only_flagships(self, registry: list[Model]) -> None:
        """The core set is each family's top model at its main releases."""
        assert all(m.flagship for m in load_core(registry))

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

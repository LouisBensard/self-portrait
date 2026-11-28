from __future__ import annotations

from pathlib import Path

import pytest

from self_portrait.registry import FAMILIES, Model, load_registry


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

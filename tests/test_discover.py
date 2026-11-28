from __future__ import annotations

from datetime import UTC, date, datetime

from self_portrait.discover import ProviderListing, assess, render_coverage, unregistered
from self_portrait.registry import Model

NOW = datetime(2026, 11, 28, tzinfo=UTC)


def model(key: str, api_id: str | None, or_id: str | None = None) -> Model:
    return Model(
        key=key,
        family="claude",
        display_name=key,
        tier="opus",
        flagship=True,
        release_date=date(2025, 1, 1),
        route="native",
        api_model_id=api_id,
        openrouter_id=or_id,
        status="available",
    )


def listings(native: set[str] | None, openrouter: set[str]) -> dict[str, ProviderListing]:
    out = {"openrouter": ProviderListing("openrouter", NOW, ids=openrouter)}
    out["anthropic"] = (
        ProviderListing("anthropic", NOW, ids=native)
        if native is not None
        else ProviderListing("anthropic", NOW, error="not checked: no key")
    )
    return out


class TestAssess:
    def test_native_wins(self) -> None:
        """A model listed natively routes natively even if OpenRouter also has it."""
        c = assess([model("a", "a-1", "anthropic/a")], listings({"a-1"}, {"anthropic/a"}))
        assert c[0].route == "native"

    def test_falls_back_to_openrouter(self) -> None:
        """A model gone from the native list but on OpenRouter routes there."""
        c = assess([model("a", "a-1", "anthropic/a")], listings(set(), {"anthropic/a"}))
        assert c[0].route == "openrouter"

    def test_unreachable(self) -> None:
        """Checked everywhere, found nowhere: unreachable."""
        c = assess([model("a", "a-1")], listings(set(), set()))
        assert c[0].route == "unreachable"

    def test_unchecked_without_key(self) -> None:
        """Without a native key, a documented-available model is native-unchecked, not false."""
        c = assess([model("a", "a-1")], listings(None, set()))
        assert (c[0].native, c[0].route) == (None, "native-unchecked")

    def test_retired_ignores_native_listing(self) -> None:
        """A retired ID still listed natively (a silent redirect) does not count as native."""
        m = model("a", "a-1", "anthropic/a").model_copy(update={"status": "retired"})
        c = assess([m], listings({"a-1"}, {"anthropic/a"}))
        assert (c[0].native, c[0].route) == (False, "openrouter")


class TestReport:
    def test_unregistered_ignores_variants(self) -> None:
        """:batch and image variants are not flagged as missing releases."""
        extra = unregistered(
            [], listings(None, {"anthropic/new", "anthropic/new:batch", "openai/gpt-x-image"})
        )
        assert extra["openrouter: Claude"] == ["anthropic/new"]

    def test_report_names_unchecked_providers(self) -> None:
        """The report says which providers could not be checked and why."""
        text = render_coverage([model("a", "a-1")], listings(None, set()), now=NOW)
        assert "not checked: no key" in text and "2026-11-28" in text

"""`selfportrait discover`: list each provider's models and write reports/coverage.md."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from self_portrait import DATA_DIR, ROOT
from self_portrait.providers import NATIVE_PROVIDER, PROVIDERS, Provider
from self_portrait.providers.base import ListedModel, MissingKeyError
from self_portrait.registry import FAMILY_BY_KEY, Model

logger = logging.getLogger(__name__)

SNAPSHOT_DIR = DATA_DIR / "discovery"
COVERAGE_PATH = ROOT / "reports" / "coverage.md"

# OpenRouter id prefixes per family, used to spot releases missing from the registry.
OPENROUTER_PREFIX = {
    "claude": "anthropic/",
    "chatgpt": "openai/",
    "gemini": "google/gemini",
    "grok": "x-ai/",
    "lechat": "mistralai/",
    "deepseek": "deepseek/",
}
# Variants that are not separate releases of a chat model.
NOISE = re.compile(
    r":(batch|free|beta|extended|thinking|online)$|image|audio|tts|embed|realtime"
    r"|transcribe|search|moderation|ocr|voxtral|whisper|dall-e|sora|vision-exp"
)


@dataclass
class ProviderListing:
    provider: str
    checked_at: datetime
    ids: set[str] = field(default_factory=set)
    created: dict[str, str] = field(default_factory=dict)
    error: str | None = None  # "no key", or the error class and status

    @property
    def ok(self) -> bool:
        return self.error is None


async def _list_one(provider: Provider) -> ProviderListing:
    now = datetime.now(UTC)
    try:
        models: list[ListedModel] = await provider.list_models()
    except MissingKeyError:
        return ProviderListing(provider.name, now, error=f"not checked: {provider.env_var} not set")
    except Exception as exc:  # noqa: BLE001 - reported in coverage.md, never fatal
        status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        logger.warning(f"{provider.name}: list-models failed ({type(exc).__name__} {status})")
        return ProviderListing(provider.name, now, error=f"{type(exc).__name__} {status or ''}")
    listing = ProviderListing(provider.name, now)
    for m in models:
        listing.ids.add(m.id)
        if m.created:
            listing.created[m.id] = m.created.date().isoformat()
    logger.info(f"{provider.name}: {len(listing.ids)} models listed")
    return listing


async def list_all(provider_names: list[str] | None = None) -> dict[str, ProviderListing]:
    names = provider_names or list(PROVIDERS)
    results = await asyncio.gather(*(_list_one(PROVIDERS[n]()) for n in names))
    return {r.provider: r for r in results}


def save_snapshots(listings: dict[str, ProviderListing], out_dir: Path = SNAPSHOT_DIR) -> None:
    """Keep the ID lists as evidence of what each provider served on the check date."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, lst in listings.items():
        if not lst.ok:
            continue
        data = {
            "provider": name,
            "checked_at": lst.checked_at.isoformat(timespec="seconds"),
            "models": [{"id": i, "created": lst.created.get(i)} for i in sorted(lst.ids)],
        }
        (out_dir / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n")


@dataclass
class Coverage:
    model: Model
    native: bool | None  # None = native provider not checked
    openrouter: bool | None
    route: str  # native | openrouter | unreachable | unknown


def assess(models: list[Model], listings: dict[str, ProviderListing]) -> list[Coverage]:
    out = []
    orl = listings.get("openrouter")
    for m in models:
        nat = listings.get(NATIVE_PROVIDER[m.family])
        native = None if nat is None or not nat.ok else bool(m.api_model_id in nat.ids)
        if m.status in ("retired", "unreachable"):
            # Some retired IDs stay listed but silently redirect to a newer model.
            native = False if native is not None else None
        openrouter = (
            None
            if orl is None or not orl.ok
            else bool(m.openrouter_id and m.openrouter_id in orl.ids)
        )
        if native:
            route = "native"
        elif native is None and m.status == "available":
            route = "native-unchecked"  # served per the docs; no key to confirm the listing
        elif openrouter:
            route = "openrouter"
        elif openrouter is None:
            route = "unknown"
        else:
            route = "unreachable"
        out.append(Coverage(m, native, openrouter, route))
    return out


def unregistered(models: list[Model], listings: dict[str, ProviderListing]) -> dict[str, list[str]]:
    """Listed model IDs that no registry entry points to: candidates for new releases."""
    known_native = {m.api_model_id for m in models if m.api_model_id}
    known_or = {m.openrouter_id for m in models if m.openrouter_id}
    out: dict[str, list[str]] = {}
    for fam, provider in NATIVE_PROVIDER.items():
        lst = listings.get(provider)
        if lst and lst.ok:
            out[f"{provider} (native)"] = sorted(
                i for i in lst.ids if i not in known_native and not NOISE.search(i)
            )
        orl = listings.get("openrouter")
        if orl and orl.ok:
            out[f"openrouter: {FAMILY_BY_KEY[fam].name}"] = sorted(
                i
                for i in orl.ids
                if i.startswith(OPENROUTER_PREFIX[fam])
                and i not in known_or
                and not NOISE.search(i)
            )
    return out


def _mark(v: bool | None) -> str:
    return "—" if v is None else ("✅" if v else "❌")


def render_coverage(
    models: list[Model], listings: dict[str, ProviderListing], now: datetime | None = None
) -> str:
    now = now or datetime.now(UTC)
    cov = assess(models, listings)
    lines = [
        "# Coverage report",
        "",
        f"Generated by `selfportrait discover` on {now.date().isoformat()}.",
        "",
        "## Provider list-models checks",
        "",
        "| Provider | Result | Models listed |",
        "|---|---|---|",
    ]
    for name in PROVIDERS:
        lst = listings.get(name)
        if lst is None:
            lines.append(f"| {name} | not run | — |")
        elif lst.ok:
            lines.append(
                f"| {name} | ✅ {lst.checked_at.isoformat(timespec='minutes')} | {len(lst.ids)} |"
            )
        else:
            lines.append(f"| {name} | ⚠️ {lst.error} | — |")

    counts: dict[str, int] = {}
    for c in cov:
        counts[c.route] = counts.get(c.route, 0) + 1
    lines += [
        "",
        "## Summary",
        "",
        f"{len(cov)} registry releases: "
        + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        + ".",
        "",
        "`native` = listed by the provider's own API. `native-unchecked` = served according to "
        "the provider's docs, but the listing was not checked (no API key). `openrouter` = "
        "retired natively, listed on OpenRouter (a listing is not proof it still answers). "
        "`unreachable` = not served anywhere we can call.",
        "",
        "## Releases",
    ]
    for fam in FAMILY_BY_KEY.values():
        rows = [c for c in cov if c.model.family == fam.key]
        if not rows:
            continue
        lines += [
            "",
            f"### {fam.name} ({fam.maker})",
            "",
            "| Release | Released | Native ID | Native | OpenRouter ID | OpenRouter "
            "| Route | Status |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for c in rows:
            m = c.model
            date = m.release_date.isoformat() + ("" if m.release_date_verified else " (unverified)")
            if m.release_source:
                date = f"[{date}]({m.release_source})"
            lines.append(
                f"| {m.display_name}{' ★' if m.flagship else ''} | {date} | "
                f"`{m.api_model_id or '—'}` | {_mark(c.native)} | `{m.openrouter_id or '—'}` | "
                f"{_mark(c.openrouter)} | {c.route} | {m.status}"
                f"{f' (retired {m.retired_on})' if m.retired_on else ''} |"
            )
    extra = unregistered(models, listings)
    if any(extra.values()):
        lines += [
            "",
            "## Listed but not in the registry",
            "",
            "Chat-model IDs a provider lists that no registry entry uses. Review for missing "
            "releases; aliases and dated snapshots of known releases also show up here.",
            "",
        ]
        for where, ids in extra.items():
            if ids:
                lines.append(f"- **{where}** ({len(ids)}): " + ", ".join(f"`{i}`" for i in ids))
    return "\n".join(lines) + "\n"


def write_coverage(text: str, path: Path = COVERAGE_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path

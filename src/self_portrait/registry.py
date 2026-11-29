"""Model registry: load and validate config/models.yaml."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from self_portrait import CONFIG_DIR

logger = logging.getLogger(__name__)

FamilyKey = Literal["claude", "chatgpt", "gemini", "grok", "lechat", "deepseek"]
# "unverified" and "unknown" are M0-only values, replaced during `selfportrait discover` (M1).
Status = Literal["available", "retired", "unreachable", "unverified"]
# none = no route we can call (never had a public API, or retired everywhere we checked).
Route = Literal["native", "openrouter", "open_weights", "none", "unknown"]


class Family(BaseModel):
    key: FamilyKey
    name: str
    maker: str
    color_light: str
    color_dark: str
    shape: Literal["circle", "triangle", "square", "diamond", "rounded_square", "x"]


FAMILIES: list[Family] = [
    Family(
        key="claude",
        name="Claude",
        maker="Anthropic",
        color_light="#2a78d6",
        color_dark="#3987e5",
        shape="circle",
    ),
    Family(
        key="chatgpt",
        name="ChatGPT",
        maker="OpenAI",
        color_light="#eb6834",
        color_dark="#d95926",
        shape="triangle",
    ),
    Family(
        key="gemini",
        name="Gemini",
        maker="Google",
        color_light="#1baf7a",
        color_dark="#199e70",
        shape="square",
    ),
    Family(
        key="grok",
        name="Grok",
        maker="xAI",
        color_light="#eda100",
        color_dark="#c98500",
        shape="diamond",
    ),
    Family(
        key="lechat",
        name="Le Chat",
        maker="Mistral AI",
        color_light="#e87ba4",
        color_dark="#d55181",
        shape="rounded_square",
    ),
    Family(
        key="deepseek",
        name="DeepSeek",
        maker="DeepSeek",
        color_light="#008300",
        color_dark="#0ca30c",
        shape="x",
    ),
]
FAMILY_BY_KEY: dict[str, Family] = {f.key: f for f in FAMILIES}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    family: FamilyKey
    display_name: str
    tier: str
    flagship: bool
    release_date: date
    release_date_verified: bool = False
    release_source: str | None = None
    route: Route
    api_model_id: str | None = None  # native API ID, verified against provider docs
    openrouter_id: str | None = None  # fallback route ID on OpenRouter, if any
    reasoning: bool | None = None
    params: dict = {}  # sent with every call (provider-specific)
    nothink_params: dict | None = None  # for the -nothink variant: thinking off, or its minimum
    think_params: dict | None = None  # thinking on, at the model's default level
    status: Status
    retired_on: date | None = None
    status_source: str | None = None
    checked: date | None = None  # when release date, ID and status were last checked
    notes: str = ""

    @model_validator(mode="after")
    def _check_verified_has_source(self) -> Model:
        if self.release_date_verified and not self.release_source:
            raise ValueError(f"{self.key}: release_date_verified requires release_source")
        return self


ThinkingMode = Literal["none", "off", "low", "always"]
# between_tools (Claude Sonnet 5.5): thinks only between tool calls, so never here (no tools)
_OFF_VALUES = {"none", "minimal", "disabled", "between_tools"}


def _leaves(obj: object) -> list[object]:
    if isinstance(obj, dict):
        return [leaf for v in obj.values() for leaf in _leaves(v)]
    return [obj]


def thinking_mode(m: Model) -> ThinkingMode:
    """How much a model thinks when run at minimum thinking (the run setting).

    none = never thinks; off = thinking switched off (or "minimal");
    low = cannot switch off, runs at its lowest documented level; always = cannot reduce.
    """
    if not m.reasoning:
        return "none"
    if m.nothink_params is None:
        return "always"
    leaves = _leaves(m.nothink_params)
    budget = m.nothink_params.get("thinking_config", {}).get("thinking_budget")
    if budget == 0 or any(v in _OFF_VALUES for v in leaves if isinstance(v, str)):
        return "off"
    return "low"


def load_registry(path: Path | None = None) -> list[Model]:
    """Load the registry, sorted by release date then key. Raises on duplicate keys."""
    path = path or CONFIG_DIR / "models.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    models = [Model.model_validate(entry) for entry in raw]
    keys = [m.key for m in models]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        raise ValueError(f"Duplicate registry keys: {dupes}")
    logger.debug(f"Loaded {len(models)} models from {path}")
    return sorted(models, key=lambda m: (m.release_date, m.key))


def load_core(models: list[Model], path: Path | None = None) -> list[Model]:
    """The models we run: `models` in config/run.yaml, grouped by family, checked against the
    registry. Raises on unknown keys, duplicates, a key under the wrong family, or no route."""
    path = path or CONFIG_DIR / "run.yaml"
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("models") or {}
    by_key = {m.key: m for m in models}
    keys = [k for fam_keys in raw.values() for k in fam_keys]
    problems = sorted({k for k in keys if keys.count(k) > 1})
    problems = [f"duplicate: {k}" for k in problems]
    for fam, fam_keys in raw.items():
        if fam not in FAMILY_BY_KEY:
            problems.append(f"unknown family: {fam}")
        for k in fam_keys:
            m = by_key.get(k)
            if m is None:
                problems.append(f"not in registry: {k}")
            elif m.family != fam:
                problems.append(f"{k} is {m.family}, listed under {fam}")
            elif m.route == "none":
                problems.append(f"no route: {k}")
    if problems:
        raise ValueError(f"Bad core model list in {path}: {problems}")
    core = sorted((by_key[k] for k in set(keys)), key=lambda m: (m.release_date, m.key))
    logger.info(f"Core set: {len(core)} of {len(models)} registry models")
    return core

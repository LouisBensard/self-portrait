"""Run settings (config/run.yaml) and prices (config/prices.yaml)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from self_portrait import CONFIG_DIR
from self_portrait.providers.base import Limits


class MaxTokens(BaseModel):
    default: int = 300
    quiz: int = 150


class QuizSettings(BaseModel):
    items_per_section: int = 12
    prediction_samples: int = 3


class Retries(BaseModel):
    max_attempts: int = 6
    initial_wait_s: float = 1
    max_wait_s: float = 60


class ProviderLimits(BaseModel):
    concurrency: int = 2
    requests_per_minute: int = 30


class RunSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int
    samples_per_variant: int
    variants: int
    languages: list[str]
    max_tokens: MaxTokens
    thinking: str = "minimum"
    thinking_allowance: int = 4000
    thinking_on_allowance: int = 6000
    quiz: QuizSettings = QuizSettings()
    timeout_s: float = 120
    retries: Retries = Retries()
    providers: dict[str, ProviderLimits] = {}
    models: dict[str, list[str]] = {}

    def limits(self, provider: str) -> Limits:
        p = self.providers.get(provider, ProviderLimits())
        return Limits(
            concurrency=p.concurrency,
            requests_per_minute=p.requests_per_minute,
            timeout_s=self.timeout_s,
            max_attempts=self.retries.max_attempts,
            initial_wait_s=self.retries.initial_wait_s,
            max_wait_s=self.retries.max_wait_s,
        )


def load_settings(path: Path | None = None) -> RunSettings:
    path = path or CONFIG_DIR / "run.yaml"
    return RunSettings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class Price(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: float  # USD per 1M input tokens
    output: float  # USD per 1M output tokens (thinking included)
    source: str
    checked: date
    notes: str = ""

    def cost(self, input_tokens: int | None, output_tokens: int | None) -> float:
        return ((input_tokens or 0) * self.input + (output_tokens or 0) * self.output) / 1e6


def load_prices(path: Path | None = None) -> dict[str, Price]:
    path = path or CONFIG_DIR / "prices.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {k: Price.model_validate(v) for k, v in (raw.get("prices") or {}).items()}

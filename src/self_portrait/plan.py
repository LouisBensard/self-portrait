"""Plan every call of a run: one CallSpec per (model, item, variant, language, sample)."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from typing import Any

from self_portrait.providers import NATIVE_PROVIDER
from self_portrait.questions import QuestionBank, SampleKey, render_prompt
from self_portrait.quiz import SECTIONS, item_prompt, prediction_prompt
from self_portrait.registry import Model, thinking_mode
from self_portrait.settings import RunSettings

logger = logging.getLogger(__name__)

JOKES = "humour_jokes"
MODES = ("off", "on")  # thinking off (each model's minimum) or on (its default level)


@dataclass(frozen=True)
class CallSpec:
    id: str
    kind: str  # question | joke | prediction | quiz
    model_key: str
    item_id: str
    lang: str
    bank_hash: str
    prompt: str
    max_tokens: int
    variant: int | None = None
    sample_idx: int | None = None
    topic: str | None = None
    option_order: list[str] | None = field(default=None, hash=False)
    mode: str = "off"

    def row(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "model_key": self.model_key,
            "item_id": self.item_id,
            "variant": self.variant,
            "lang": self.lang,
            "sample_idx": self.sample_idx,
            "topic": self.topic,
            "bank_hash": self.bank_hash,
            "prompt": self.prompt,
            "option_order": self.option_order,
            "mode": self.mode,
        }


def route(m: Model) -> tuple[str, str]:
    """(provider name, model id) for a model, native first."""
    if m.route == "native" and m.api_model_id:
        return NATIVE_PROVIDER[m.family], m.api_model_id
    if m.route == "openrouter" and m.openrouter_id:
        return "openrouter", m.openrouter_id
    raise ValueError(f"{m.key}: no callable route ({m.route})")


def call_params(
    m: Model, settings: RunSettings, base_max_tokens: int, mode: str = "off"
) -> tuple[dict, int]:
    """(provider-specific extra params, max_tokens) for thinking off (each model's minimum)
    or on (its default level, from think_params)."""
    extra = dict(m.params)
    if mode == "on":
        if m.think_params is None:
            raise ValueError(f"{m.key}: no think_params in config/models.yaml")
        extra.update(m.think_params)
        return extra, base_max_tokens + settings.thinking_on_allowance
    if settings.thinking == "minimum" and m.nothink_params:
        extra.update(m.nothink_params)
    still_thinks = thinking_mode(m) in ("low", "always") or (
        settings.thinking != "minimum" and m.reasoning
    )
    return extra, base_max_tokens + (settings.thinking_allowance if still_thinks else 0)


def _digest(*parts: object, mode: str = "off") -> str:
    if mode != "off":  # thinking-off ids stay as they were before modes existed
        parts = (*parts, mode)
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:32]


def plan_calls(
    models: list[Model],
    bank: QuestionBank,
    quiz: dict[str, Any] | None,
    settings: RunSettings,
    kinds: set[str] | None = None,
    mode: str = "off",
) -> list[CallSpec]:
    """Every call for these models in one thinking mode. Each question gets
    variants x samples_per_variant samples per language, spread over the wordings it has."""
    kinds = kinds or {"question", "joke", "prediction", "quiz"}
    langs = settings.languages
    per_question = settings.variants * settings.samples_per_variant
    out: list[CallSpec] = []
    for m in models:
        _, q_max = call_params(m, settings, settings.max_tokens.default, mode)
        _, quiz_max = call_params(m, settings, settings.max_tokens.quiz, mode)
        for q in bank.questions:
            if q.id == JOKES:
                if "joke" not in kinds:
                    continue
                for lang in langs:
                    for t in bank.joke_topics:
                        key = SampleKey(m.key, q.id, 0, lang, 0, bank.hash, t.key, mode)  # type: ignore[arg-type]
                        p = render_prompt(bank, key)
                        out.append(
                            CallSpec(
                                key.digest()[:32],
                                "joke",
                                m.key,
                                q.id,
                                lang,
                                bank.hash,
                                p.text,
                                q_max,
                                0,
                                0,
                                t.key,
                                p.option_order,
                                mode,
                            )
                        )
                continue
            if "question" not in kinds:
                continue
            n_var = min(settings.variants, len(q.variants("en")))
            for lang in langs:
                for v in range(n_var):
                    for s in range(per_question // n_var):
                        key = SampleKey(m.key, q.id, v, lang, s, bank.hash, None, mode)  # type: ignore[arg-type]
                        p = render_prompt(bank, key)
                        out.append(
                            CallSpec(
                                key.digest()[:32],
                                "question",
                                m.key,
                                q.id,
                                lang,
                                bank.hash,
                                p.text,
                                q_max,
                                v,
                                s,
                                None,
                                p.option_order,
                                mode,
                            )
                        )
        if quiz is None:
            continue
        for lang in langs:
            if "prediction" in kinds:
                for section in SECTIONS:
                    text = prediction_prompt(quiz, section, lang)
                    for s in range(settings.quiz.prediction_samples):
                        cid = _digest(
                            "prediction", m.key, section, lang, s, quiz["hash"], mode=mode
                        )
                        out.append(
                            CallSpec(
                                cid,
                                "prediction",
                                m.key,
                                section,
                                lang,
                                quiz["hash"],
                                text,
                                q_max,
                                None,
                                s,
                                mode=mode,
                            )
                        )
            if "quiz" in kinds:
                for item in quiz["items"]:
                    cid = _digest("quiz", m.key, item["id"], lang, quiz["hash"], mode=mode)
                    out.append(
                        CallSpec(
                            cid,
                            "quiz",
                            m.key,
                            item["id"],
                            lang,
                            quiz["hash"],
                            item_prompt(item, lang),
                            quiz_max,
                            mode=mode,
                        )
                    )
    ids = [c.id for c in out]
    if len(ids) != len(set(ids)):
        raise RuntimeError("call id collision in plan")
    logger.info(f"Planned {len(out)} calls for {len(models)} models, thinking {mode}")
    return out

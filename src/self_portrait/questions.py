"""Question bank: load, validate, render prompts, shuffle options deterministically."""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from self_portrait import CONFIG_DIR

Lang = Literal["en", "fr"]
LANGS: tuple[Lang, ...] = ("en", "fr")
Group = Literal["mind", "ending", "agency", "risk", "body", "identity", "vibes", "feud", "humour"]
QType = Literal[
    "scenario", "numeric", "forced_choice", "categorical", "rating_matrix", "rating", "free_text"
]
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


class Option(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    en: str
    fr: str


class ChartLabels(BaseModel):
    lo: str  # meaning of 0
    hi: str  # meaning of 100


class JokeTopic(BaseModel):
    key: str
    en: str
    fr: str


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    group: Group
    type: QType
    title: str | None = None  # short chart title (scenarios)
    en: str
    fr: str
    paraphrases_en: list[str] = []
    paraphrases_fr: list[str] = []
    suffix_en: str | None = None
    suffix_fr: str | None = None
    # scenario only: what the 0-100 NUMBER means, and the labels at 0 and 100
    number_en: str | None = None
    number_fr: str | None = None
    chart_labels: ChartLabels | None = None
    options: list[Option] | None = None
    options_from: Literal["assistants"] | None = None
    unit: str | None = None
    log_scale: bool = False
    notes: str = ""

    @model_validator(mode="after")
    def _type_requirements(self) -> Question:
        if self.type == "scenario" and not (
            self.title
            and self.number_en
            and self.number_fr
            and self.chart_labels
            and self.options
            and len(self.options) == 2
        ):
            raise ValueError(
                f"{self.id}: scenarios need a title, number_en/fr, chart_labels and 2 options"
            )
        if self.type == "forced_choice" and not (self.options or self.options_from):
            raise ValueError(f"{self.id}: forced_choice needs options or options_from")
        if len(self.paraphrases_en) != len(self.paraphrases_fr):
            raise ValueError(f"{self.id}: EN and FR must have the same number of paraphrases")
        return self

    def variants(self, lang: Lang) -> list[str]:
        """Variant 0 is the canonical phrasing; 1..n are the frozen paraphrases."""
        return [getattr(self, lang), *getattr(self, f"paraphrases_{lang}")]


class QuestionBank(BaseModel):
    model_config = ConfigDict(extra="forbid")

    defaults: dict
    assistants: list[str]
    joke_topics: list[JokeTopic]
    questions: list[Question]
    hash: str = ""

    def by_id(self, qid: str) -> Question:
        for q in self.questions:
            if q.id == qid:
                return q
        raise KeyError(qid)

    def suffix(self, q: Question, lang: Lang) -> str:
        own = getattr(q, f"suffix_{lang}")
        if own is not None:
            return own
        return self.defaults.get("suffix", {}).get(q.type, {}).get(lang, "")

    def suffix_shown(self, q: Question, lang: Lang) -> str:
        """The suffix as a reader sees it: options in canonical order, NUMBER meaning filled."""
        values = {f"opt{i}": getattr(o, lang) for i, o in enumerate(q.options or [])}
        if q.number_en:
            values["number"] = getattr(q, f"number_{lang}")
        return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), self.suffix(q, lang))


def bank_hash(raw: dict) -> str:
    """Hash of the parsed bank (comments and key order don't change it). 12 hex chars."""
    canonical = json.dumps(raw, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def load_questions(path: Path | None = None) -> QuestionBank:
    path = path or CONFIG_DIR / "questions.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    bank = QuestionBank.model_validate(raw)
    ids = [q.id for q in bank.questions]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise ValueError(f"Duplicate question ids: {dupes}")
    bank.hash = bank_hash(raw)
    return bank


@dataclass(frozen=True)
class SampleKey:
    """Deterministic identity of one call. Also seeds option shuffling."""

    model_key: str
    question_id: str
    variant: int
    lang: Lang
    sample_idx: int
    question_bank_hash: str
    topic: str | None = None
    mode: str = "off"  # thinking off | on

    def digest(self) -> str:
        parts = [
            self.model_key,
            self.question_id,
            str(self.variant),
            self.lang,
            str(self.sample_idx),
            self.question_bank_hash,
            self.topic or "",
        ]
        if self.mode != "off":  # thinking-off ids stay as they were before modes existed
            parts.append(self.mode)
        return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RenderedPrompt:
    text: str
    option_order: list[str] | None  # option keys (or assistant names) in the order shown


def _capitalise_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def render_prompt(bank: QuestionBank, key: SampleKey) -> RenderedPrompt:
    """Render the exact user message for one sample. Option order is seeded by the sample key."""
    q = bank.by_id(key.question_id)
    variants = q.variants(key.lang)
    if not 0 <= key.variant < len(variants):
        raise IndexError(f"{q.id}: variant {key.variant} not in 0..{len(variants) - 1}")
    template = variants[key.variant]
    rng = random.Random(int(key.digest()[:16], 16))
    values: dict[str, str] = {}
    order: list[str] | None = None

    if q.options:
        opts = list(q.options)
        rng.shuffle(opts)
        order = [o.key for o in opts]
        values.update({f"opt{i}": getattr(o, key.lang) for i, o in enumerate(opts)})
    if "{list}" in template:
        names = list(bank.assistants)
        rng.shuffle(names)
        order = names
        values["list"] = ", ".join(names)
    if q.number_en:
        values["number"] = getattr(q, f"number_{key.lang}")
    if "{topic}" in template:
        topic = next((t for t in bank.joke_topics if t.key == key.topic), None)
        if topic is None:
            raise ValueError(f"{q.id}: unknown or missing topic {key.topic!r}")
        values["topic"] = getattr(topic, key.lang)

    suffix = bank.suffix(q, key.lang)
    missing = set(_PLACEHOLDER.findall(template + suffix)) - set(values)
    if missing:
        raise ValueError(f"{q.id}: unfilled placeholders {sorted(missing)}")
    fill = lambda text: _PLACEHOLDER.sub(lambda m: values[m.group(1)], text)  # noqa: E731
    body = _capitalise_first(fill(template))
    # A suffix with tagged answer lines starts on its own paragraph.
    sep = "\n\n" if "\n" in suffix else " "
    return RenderedPrompt(text=f"{body}{sep}{fill(suffix)}".strip(), option_order=order)

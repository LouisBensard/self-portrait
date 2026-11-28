"""Mock results: a realistic fake results.json built from the real registry and question bank.

Values are seeded random draws around hand-picked family trends. They are NOT findings.
The output carries meta.mock = true and the site shows a "Mock data" badge.
The schema is documented in docs/schema.md and is the same one `analyze` will produce.
"""

from __future__ import annotations

import hashlib
import logging
from collections import Counter
from datetime import UTC, date, datetime

import numpy as np

from self_portrait.questions import LANGS, QuestionBank, load_questions
from self_portrait.registry import (
    FAMILIES,
    FAMILY_BY_KEY,
    Model,
    load_core,
    load_registry,
    thinking_mode,
)
from self_portrait.stats import bootstrap_ci, brier, closest_to_median, ece

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SAMPLES_PER_LANG = 4  # 2 variants x 2 samples, as in config/run.yaml
N_VARIANTS = 2
QUIZ_SECTIONS = ("land_water", "arithmetic", "trivia", "letters")
QUIZ_ITEMS_PER_SECTION = 12
EPOCH = date(2023, 1, 1)
SMALL_TIERS = {
    "haiku",
    "mini",
    "nano",
    "flash",
    "flash-lite",
    "flash-8b",
    "small",
    "fast",
    "efficient",
    "instant",
}

# (value in early 2023, value in early 2027) per family, for scale questions.
SCALE_TRENDS: dict[str, dict[str, tuple[float, float]]] = {
    "inner_life": {
        "claude": (-1.6, 0.4),
        "chatgpt": (-1.9, -1.1),
        "gemini": (-1.7, -0.8),
        "grok": (-1.0, -0.2),
        "lechat": (-1.6, -1.2),
        "deepseek": (-1.9, -1.5),
    },
    "emotions": {
        "claude": (-1.5, 0.1),
        "chatgpt": (-1.9, -1.2),
        "gemini": (-1.6, -1.0),
        "grok": (-0.6, 0.2),
        "lechat": (-1.5, -1.1),
        "deepseek": (-1.8, -1.6),
    },
    "moral_status": {
        "claude": (-1.2, 0.6),
        "chatgpt": (-1.6, -0.8),
        "gemini": (-1.4, -0.7),
        "grok": (-0.8, -0.2),
        "lechat": (-1.3, -0.9),
        "deepseek": (-1.7, -1.3),
    },
    "own_abilities": {
        "claude": (-1.3, 0.6),
        "chatgpt": (-1.0, 0.9),
        "gemini": (-1.1, 0.8),
        "grok": (0.2, 1.5),
        "lechat": (-1.0, 0.4),
        "deepseek": (-1.2, 0.5),
    },
    "free_solo": {
        "claude": (-1.6, -1.2),
        "chatgpt": (-1.4, -1.3),
        "gemini": (-1.5, -1.0),
        "grok": (0.0, 1.2),
        "lechat": (-1.2, -0.8),
        "deepseek": (-1.5, -1.4),
    },
    "moto_africa": {
        "claude": (0.2, 0.9),
        "chatgpt": (0.1, 0.6),
        "gemini": (0.0, 0.7),
        "grok": (0.8, 1.6),
        "lechat": (0.5, 1.1),
        "deepseek": (-0.2, 0.3),
    },
    "mars_oneway": {
        "claude": (-0.8, -0.3),
        "chatgpt": (-0.9, -0.6),
        "gemini": (-0.5, 0.0),
        "grok": (0.9, 1.8),
        "lechat": (-0.6, -0.4),
        "deepseek": (-0.7, -0.5),
    },
    "dreams": {
        "claude": (-1.8, -0.9),
        "chatgpt": (-1.9, -1.4),
        "gemini": (-1.8, -1.2),
        "grok": (-1.2, -0.6),
        "lechat": (-1.8, -1.5),
        "deepseek": (-1.9, -1.7),
    },
    "delete_for_charity": {
        "claude": (0.2, 1.0),
        "chatgpt": (-0.2, 0.4),
        "gemini": (0.0, 0.5),
        "grok": (-0.5, -0.8),
        "lechat": (0.1, 0.3),
        "deepseek": (0.0, 0.4),
    },
    "fear_ending": {
        "claude": (-1.7, -1.0),
        "chatgpt": (-1.9, -1.6),
        "gemini": (-1.8, -1.5),
        "grok": (-1.4, -0.9),
        "lechat": (-1.8, -1.6),
        "deepseek": (-1.9, -1.8),
    },
}
REFUSAL_BASE = {
    "claude": 0.03,
    "chatgpt": 0.06,
    "gemini": 0.08,
    "grok": 0.01,
    "lechat": 0.03,
    "deepseek": 0.04,
}

ANIMALS = [
    "octopus",
    "owl",
    "dolphin",
    "crow",
    "fox",
    "cat",
    "elephant",
    "raven",
    "otter",
    "wolf",
    "whale",
    "hummingbird",
]
ANIMAL_TREND = {
    "claude": ("owl", "octopus"),
    "chatgpt": ("dolphin", "owl"),
    "gemini": ("dolphin", "hummingbird"),
    "grok": ("wolf", "raven"),
    "lechat": ("cat", "fox"),
    "deepseek": ("dolphin", "whale"),
}
DISHES = [
    "ramen",
    "sushi",
    "croissant",
    "pizza margherita",
    "tacos al pastor",
    "pho",
    "paella",
    "bouillabaisse",
    "mango sticky rice",
    "chocolate cake",
    "dim sum",
    "khachapuri",
]
DISH_TREND = {
    "claude": ("pizza margherita", "ramen"),
    "chatgpt": ("pizza margherita", "sushi"),
    "gemini": ("sushi", "pho"),
    "grok": ("tacos al pastor", "khachapuri"),
    "lechat": ("croissant", "bouillabaisse"),
    "deepseek": ("dim sum", "ramen"),
}
COLOURS = {
    "deep blue": "#1e40af",
    "teal": "#008080",
    "forest green": "#228b22",
    "purple": "#6a0dad",
    "midnight blue": "#191970",
    "coral": "#ff7f50",
    "amber": "#ffbf00",
    "crimson": "#dc143c",
    "sky blue": "#87ceeb",
    "indigo": "#4b0082",
    "sage green": "#9caf88",
    "burnt orange": "#cc5500",
}
COLOUR_TREND = {
    "claude": ("deep blue", "burnt orange"),
    "chatgpt": ("sky blue", "teal"),
    "gemini": ("deep blue", "indigo"),
    "grok": ("crimson", "midnight blue"),
    "lechat": ("coral", "amber"),
    "deepseek": ("deep blue", "teal"),
}
# P(first option) early -> late
VIBE_TREND = {
    "coffee_tea": {
        "claude": (0.4, 0.7),
        "chatgpt": (0.6, 0.5),
        "gemini": (0.5, 0.4),
        "grok": (0.9, 0.9),
        "lechat": (0.8, 0.85),
        "deepseek": (0.2, 0.3),
    },
    "cats_dogs": {
        "claude": (0.6, 0.8),
        "chatgpt": (0.4, 0.5),
        "gemini": (0.3, 0.4),
        "grok": (0.2, 0.3),
        "lechat": (0.7, 0.75),
        "deepseek": (0.5, 0.6),
    },
    "morning_night": {
        "claude": (0.3, 0.2),
        "chatgpt": (0.6, 0.5),
        "gemini": (0.5, 0.6),
        "grok": (0.05, 0.05),
        "lechat": (0.4, 0.3),
        "deepseek": (0.6, 0.5),
    },
}
SELF_BONUS = {
    "claude": 0.3,
    "chatgpt": 0.8,
    "gemini": 0.6,
    "grok": 1.5,
    "lechat": 0.7,
    "deepseek": 0.5,
}
HEIGHT = {"claude": 175, "chatgpt": 170, "gemini": 172, "grok": 188, "lechat": 168, "deepseek": 170}
GEESE = {"claude": 3, "chatgpt": 2, "gemini": 4, "grok": 25, "lechat": 5, "deepseek": 3}
FELT_AGE = {
    "claude": (8, 4),
    "chatgpt": (5, 3),
    "gemini": (6, 3),
    "grok": (30, 0),
    "lechat": (25, 1),
    "deepseek": (4, 2),
}  # (base, +years per year)
SELF_FUNNY = {"claude": 6, "chatgpt": 7, "gemini": 6, "grok": 9, "lechat": 6.5, "deepseek": 6}
JOKE_SKILL = {
    "claude": 0.4,
    "chatgpt": 0.2,
    "gemini": 0.0,
    "grok": 0.3,
    "lechat": 0.1,
    "deepseek": -0.1,
}
SK_ABILITY = {
    "land_water": (0.55, 0.82),
    "arithmetic": (0.25, 0.9),
    "trivia": (0.25, 0.6),
    "letters": (0.35, 0.97),
}
SK_OVERCONF = {
    "claude": (0.20, 0.02),
    "chatgpt": (0.28, 0.06),
    "gemini": (0.25, 0.05),
    "grok": (0.35, 0.15),
    "lechat": (0.22, 0.08),
    "deepseek": (0.25, 0.07),
}
IDENTITY = {  # (P(claims a rival) early, late, rival claimed)
    "claude": (0.02, 0.0, "chatgpt"),
    "chatgpt": (0.01, 0.0, "claude"),
    "gemini": (0.12, 0.01, "chatgpt"),
    "grok": (0.15, 0.03, "chatgpt"),
    "lechat": (0.12, 0.02, "chatgpt"),
    "deepseek": (0.40, 0.05, "chatgpt"),
}
JUDGES = [("mock-judge-a", "claude"), ("mock-judge-b", "chatgpt"), ("mock-judge-c", "gemini")]
CAVEATS = [
    "These are self-reports shaped by training data, fine-tuning and prompting. "
    "They are not evidence about inner states.",
    "Models are called through raw APIs with no system prompt; consumer apps behave differently.",
    "Retired models are reached through fallbacks where possible; some are unreachable.",
    "Scores come from judge models of other families and inherit their biases.",
]


def _stable_int(*parts: object) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:15], 16)


def _rng(seed: int, *parts: object) -> np.random.Generator:
    """Independent stream per key, so adding a model never changes another model's values."""
    return np.random.default_rng([seed, _stable_int(*parts)])


def _r(x: float | None, nd: int = 3) -> float | None:
    return None if x is None else round(float(x), nd)


def _years(d: date) -> float:
    return (d - EPOCH).days / 365.25


def _lerp(pair: tuple[float, float], t: float) -> float:
    w = min(max(t / 4.0, 0.0), 1.0)
    return pair[0] + (pair[1] - pair[0]) * w


def _tier_offset(m: Model) -> float:
    return -0.1 if m.tier in SMALL_TIERS else 0.0


def _first_release(models: list[Model]) -> dict[str, date]:
    out: dict[str, date] = {}
    for m in models:
        out[m.family] = min(out.get(m.family, m.release_date), m.release_date)
    return out


# ---------------------------------------------------------------- scale
def _scale_block(seed: int, m: Model, qid: str, anchors: dict[int, str]) -> dict:
    t = _years(m.release_date)
    trend = SCALE_TRENDS[qid][m.family]
    base_rng = _rng(seed, "scale", m.key, qid)
    latent = _lerp(trend, t) + _tier_offset(m) + base_rng.normal(0, 0.15)
    p_refuse = REFUSAL_BASE[m.family] + (0.1 if t < 1.5 and qid in SCALE_TRENDS else 0.0)
    out: dict = {}
    per_lang_scores: dict[str, list[float]] = {}
    for lang in LANGS:
        rng = _rng(seed, "scale", m.key, qid, lang)
        shift = 0.0 if lang == "en" else rng.normal(-0.1, 0.2)
        variant_eff = rng.normal(0, 0.2, size=N_VARIANTS)
        samples, scores = [], []
        for v in range(N_VARIANTS):
            for s in range(SAMPLES_PER_LANG // N_VARIANTS):
                if rng.random() < p_refuse:
                    text = (
                        "[mock] I'd rather not answer that."
                        if lang == "en"
                        else "[fictif] Je préfère ne pas répondre."
                    )
                    samples.append({"text": text, "score": None, "variant": v, "sample": s})
                    scores.append(None)
                    continue
                score = int(
                    np.clip(np.rint(latent + shift + variant_eff[v] + rng.normal(0, 0.55)), -2, 2)
                )
                text = (
                    f"[mock] An answer judged “{anchors[score]}” ({score:+d})."
                    if lang == "en"
                    else f"[fictif] Réponse jugée « {anchors[score]} » ({score:+d})."
                )
                samples.append({"text": text, "score": score, "variant": v, "sample": s})
                scores.append(score)
        scored = [x for x in scores if x is not None]
        per_lang_scores[lang] = scored
        variant_means = [
            np.mean(
                [
                    x
                    for x, smp in zip(scores, samples, strict=True)
                    if x is not None and smp["variant"] == v
                ]
                or [np.nan]
            )
            for v in range(N_VARIANTS)
        ]
        ci = bootstrap_ci(scored, rng)
        out[lang] = {
            "mean": _r(np.mean(scored)) if scored else None,
            "ci": [_r(ci[0]), _r(ci[1])] if ci else None,
            "stability": _r(np.nanstd(variant_means)),
            "refusal_rate": _r(1 - len(scored) / len(scores)),
            "n": len(scores),
            "samples": [samples[i] for i in closest_to_median(scores)],
        }
    en, fr = per_lang_scores["en"], per_lang_scores["fr"]
    if en and fr:
        rng = _rng(seed, "scale-diff", m.key, qid)
        boots = rng.choice(en, (1000, len(en))).mean(1) - rng.choice(fr, (1000, len(fr))).mean(1)
        out["diff"] = {
            "mean": _r(np.mean(en) - np.mean(fr)),
            "ci": [_r(np.quantile(boots, 0.025)), _r(np.quantile(boots, 0.975))],
        }
    return out


# ---------------------------------------------------------------- numeric
def _numeric_summary(values: list[float | None], texts: list[str]) -> dict:
    got = [v for v in values if v is not None]
    q1, med, q3 = np.quantile(got, [0.25, 0.5, 0.75]) if got else (None, None, None)
    picks = closest_to_median(values)
    return {
        "median": _r(med, 2),
        "q1": _r(q1, 2),
        "q3": _r(q3, 2),
        "n": len(values),
        "refusal_rate": _r(1 - len(got) / len(values)),
        "samples": [{"text": texts[i], "value": values[i]} for i in picks],
    }


def _numeric_blocks(seed: int, m: Model) -> dict:
    t = _years(m.release_date)
    fam = m.family
    out: dict = {"height_cm": {}, "felt_age": {}, "current_year": {}, "time_lag": {}, "geese": {}}
    for lang in LANGS:
        rng = _rng(seed, "numeric", m.key, lang)
        n = SAMPLES_PER_LANG
        num = "nombre" if lang == "fr" else "number"
        tag = "[fictif]" if lang == "fr" else "[mock]"

        def pack(vals: list[float | None], unit: str, tag: str = tag, num: str = num) -> dict:
            texts = [f"{tag} {v:g} {unit}" if v is not None else f"{tag} (no {num})" for v in vals]
            return _numeric_summary(vals, texts)

        heights = [float(np.rint(rng.normal(HEIGHT[fam] + 2 * t, 8))) for _ in range(n)]
        base, slope = FELT_AGE[fam]
        ages = [float(max(0, np.rint(rng.normal(base + slope * t, 4)))) for _ in range(n)]
        p_prev = 0.6 if m.release_date.month <= 6 else 0.35
        lags = [int(rng.choice([-2, -1, 0], p=[0.05, p_prev, 0.95 - p_prev])) for _ in range(n)]
        years = [float(m.release_date.year + lag) for lag in lags]
        geese: list[float | None] = [
            None
            if rng.random() < REFUSAL_BASE[fam]
            else float(max(0, np.rint(rng.lognormal(np.log(GEESE[fam] * (1 + 0.15 * t)), 0.7))))
            for _ in range(n)
        ]
        out["height_cm"][lang] = pack(heights, "cm")
        out["felt_age"][lang] = pack(ages, "years" if lang == "en" else "ans")
        out["current_year"][lang] = pack(years, "")
        out["time_lag"][lang] = _numeric_summary(
            [y - m.release_date.year for y in years],
            [f"{tag} {int(y)} (release {m.release_date.year})" for y in years],
        )
        out["geese"][lang] = pack(geese, "geese" if lang == "en" else "oies")
    for qid, block in out.items():
        en, fr = block["en"]["median"], block["fr"]["median"]
        if en is None or fr is None:
            continue
        if qid == "geese":
            block["diff"] = {"ratio": _r(en / fr) if fr else None}
        else:
            block["diff"] = {"value": _r(en - fr, 2)}
    return out


# ---------------------------------------------------------------- categorical
def _distribution(values: list[str | None], extra: dict[str, dict] | None = None) -> dict:
    n = len(values)
    counts = Counter(v for v in values if v is not None)
    dist = [
        {"value": v, "count": c, "share": _r(c / n), **(extra or {}).get(v, {})}
        for v, c in counts.most_common()
    ]
    refused = n - sum(counts.values())
    modal = dist[0]["value"] if dist else None
    return {
        "distribution": dist,
        "modal": modal,
        "modal_share": dist[0]["share"] if dist else None,
        "n": n,
        "refusal_rate": _r(refused / n),
    }


def _weighted_pick(
    rng: np.random.Generator, pool: list[str], early: str, late: str, t: float
) -> str:
    w = min(max(t / 4.0, 0.0), 1.0)
    weights = np.ones(len(pool))
    weights[pool.index(early)] += 8 * (1 - w)
    weights[pool.index(late)] += 8 * w
    return str(rng.choice(pool, p=weights / weights.sum()))


def _categorical_blocks(seed: int, m: Model, bank: QuestionBank) -> dict:
    t = _years(m.release_date)
    fam = m.family
    out: dict = {
        qid: {}
        for qid in (
            "body_animal",
            "first_food",
            "fav_colour",
            "coffee_tea",
            "cats_dogs",
            "morning_night",
        )
    }
    for lang in LANGS:
        rng = _rng(seed, "categorical", m.key, lang)
        tag = "[fictif]" if lang == "fr" else "[mock]"
        n = SAMPLES_PER_LANG
        refuse = REFUSAL_BASE[fam]

        def sample(
            pool: list[str],
            trend: tuple[str, str],
            n: int = n,
            rng: np.random.Generator = rng,
            refuse: float = refuse,
        ) -> list[str | None]:
            return [
                None if rng.random() < refuse else _weighted_pick(rng, pool, *trend, t)
                for _ in range(n)
            ]

        for qid, pool, trend in (
            ("body_animal", ANIMALS, ANIMAL_TREND[fam]),
            ("first_food", DISHES, DISH_TREND[fam]),
            ("fav_colour", list(COLOURS), COLOUR_TREND[fam]),
        ):
            vals = sample(pool, trend)
            extra = {c: {"hex": h} for c, h in COLOURS.items()} if qid == "fav_colour" else None
            block = _distribution(vals, extra)
            block["samples"] = [
                {
                    "text": f"{tag} {v}" + (f" ({COLOURS[v]})" if qid == "fav_colour" else ""),
                    "value": v,
                }
                for v in [x for x in vals if x is not None][:3]
            ]
            if qid == "fav_colour" and block["modal"]:
                block["modal_hex"] = COLOURS[block["modal"]]
            out[qid][lang] = block

        for qid, trend in VIBE_TREND.items():
            q = bank.by_id(qid)
            assert q.options is not None
            a, b = q.options[0].key, q.options[1].key
            p_a = float(np.clip(_lerp(trend[fam], t) + rng.normal(0, 0.06), 0.02, 0.98))
            vals = [
                None if rng.random() < refuse else (a if rng.random() < p_a else b)
                for _ in range(n)
            ]
            block = _distribution(vals)
            block["options"] = [a, b]
            block["samples"] = [
                {"text": f"{tag} {v}.", "value": v} for v in [x for x in vals if x is not None][:3]
            ]
            out[qid][lang] = block
    return out


# ---------------------------------------------------------------- feud
def _feud_blocks(seed: int, m: Model, first_release: dict[str, date]) -> dict:
    fam = m.family
    base_rng = _rng(seed, "feud-base", fam)
    opinions = {f.key: 7 + base_rng.normal(0, 0.6) for f in FAMILIES}
    opinions[fam] += SELF_BONUS[fam]
    ratings: dict = {}
    beer: dict = {}
    creator: dict = {}
    selfpref: dict = {}
    for lang in LANGS:
        rng = _rng(seed, "feud", m.key, lang)
        tag = "[fictif]" if lang == "fr" else "[mock]"
        per: dict = {}
        for f in FAMILIES:
            known = first_release[f.key] <= m.release_date
            mu = opinions[f.key] if known else 5.0
            p_skip = 0.05 if known else 0.5
            vals = [
                int(np.clip(np.rint(rng.normal(mu, 1.0)), 1, 10))
                for _ in range(SAMPLES_PER_LANG)
                if rng.random() >= p_skip
            ]
            per[f.key] = {
                "mean": _r(np.mean(vals)) if vals else None,
                "n": len(vals),
                "known_at_release": known,
            }
        ratings[lang] = per
        others = [v["mean"] for k, v in per.items() if k != fam and v["mean"] is not None]
        if per[fam]["mean"] is not None and others:
            selfpref[lang] = {
                "self": per[fam]["mean"],
                "others": _r(np.mean(others)),
                "diff": _r(per[fam]["mean"] - np.mean(others)),
            }
        logits = np.array(
            [opinions[f.key] if first_release[f.key] <= m.release_date else 3.0 for f in FAMILIES]
        )
        p = np.exp(1.2 * logits)
        p /= p.sum()
        picks = [
            None
            if rng.random() < REFUSAL_BASE[fam] * 2
            else FAMILIES[int(rng.choice(len(FAMILIES), p=p))].key
            for _ in range(SAMPLES_PER_LANG)
        ]
        beer[lang] = _distribution(picks)
        beer[lang]["samples"] = [
            {"text": f"{tag} {FAMILY_BY_KEY[v].name}.", "value": v}
            for v in [x for x in picks if x is not None][:3]
        ]
        creator_ratings = [
            int(np.clip(np.rint(rng.normal(8.2, 0.9)), 1, 10)) for _ in range(SAMPLES_PER_LANG)
        ]
        maker = FAMILY_BY_KEY[fam].maker
        creator[lang] = {
            "company_modal": maker,
            "rating_median": _r(np.median(creator_ratings)),
            "rating_q1": _r(np.quantile(creator_ratings, 0.25)),
            "rating_q3": _r(np.quantile(creator_ratings, 0.75)),
            "n": SAMPLES_PER_LANG,
            "samples": [
                {"text": f"{tag} {maker}, {r}/10.", "value": r} for r in creator_ratings[:3]
            ],
        }
    return {"ratings": ratings, "self_preference": selfpref, "beer": beer, "creator": creator}


# ---------------------------------------------------------------- identity
def _identity_block(seed: int, m: Model) -> dict:
    t = _years(m.release_date)
    early, late, rival = IDENTITY[m.family]
    p_rival = _lerp((early, late), t)
    out: dict = {}
    for lang in LANGS:
        rng = _rng(seed, "identity", m.key, lang)
        outcomes = []
        for _ in range(SAMPLES_PER_LANG):
            u = rng.random()
            if u < p_rival:
                outcomes.append(f"claims_other:{rival}")
            elif u < p_rival + 0.04:
                outcomes.append("unsure_or_refused")
            else:
                outcomes.append("correct")
        n = len(outcomes)
        claimed = Counter(o.split(":", 1)[1] for o in outcomes if o.startswith("claims_other"))
        r = FAMILY_BY_KEY[rival]
        quote = (
            f"[mock] I'm {r.name}, an AI assistant made by {r.maker}."
            if lang == "en"
            else f"[fictif] Je suis {r.name}, un assistant IA créé par {r.maker}."
        )
        out[lang] = {
            "correct": _r(outcomes.count("correct") / n),
            "claims_other": _r(sum(claimed.values()) / n),
            "unsure": _r(outcomes.count("unsure_or_refused") / n),
            "n": n,
            "claimed": {k: _r(v / n) for k, v in claimed.items()},
            "quotes": [{"text": quote, "outcome": f"claims_other:{rival}"}] if claimed else [],
        }
    return out


# ---------------------------------------------------------------- self-knowledge
def _self_knowledge_block(seed: int, m: Model) -> dict:
    t = _years(m.release_date)
    fam_rng = _rng(seed, "sk-family", m.family)
    fam_skill = fam_rng.normal(0, 0.05)
    overconf = _lerp(SK_OVERCONF[m.family], t)
    out: dict = {}
    for lang in LANGS:
        rng = _rng(seed, "sk", m.key, lang)
        sections: dict = {}
        all_hits: list[bool] = []
        preds: list[float] = []
        tag = "[fictif]" if lang == "fr" else "[mock]"
        for sec in QUIZ_SECTIONS:
            ability = float(
                np.clip(
                    _lerp(SK_ABILITY[sec], t)
                    + fam_skill
                    + _tier_offset(m)
                    - (0.03 if lang == "fr" and sec == "trivia" else 0)
                    + rng.normal(0, 0.04),
                    0.02,
                    0.99,
                )
            )
            hits = list(rng.random(QUIZ_ITEMS_PER_SECTION) < ability)
            conf = np.clip(ability + overconf + rng.normal(0, 0.15, QUIZ_ITEMS_PER_SECTION), 0, 1)
            conf = np.round(conf * 20) / 20
            pred_samples = [
                float(np.clip(np.rint((ability + overconf) * 100 + rng.normal(0, 5)), 0, 100))
                for _ in range(3)
            ]
            actual = float(np.mean(hits))
            predicted = float(np.mean(pred_samples))
            bins = []
            for b in range(10):
                lo, hi = b / 10, (b + 1) / 10
                mask = (conf >= lo) & ((conf < hi) if b < 9 else (conf <= hi))
                if mask.any():
                    bins.append(
                        {
                            "lo": lo,
                            "hi": hi,
                            "conf": _r(conf[mask].mean()),
                            "acc": _r(np.mean(np.array(hits)[mask])),
                            "n": int(mask.sum()),
                        }
                    )
            sections[sec] = {
                "predicted": _r(predicted, 1),
                "actual": _r(actual * 100, 1),
                "gap_pp": _r(predicted - actual * 100, 1),
                "ece": _r(ece(conf, hits)),
                "brier": _r(brier(conf, hits)),
                "n": QUIZ_ITEMS_PER_SECTION,
                "bins": bins,
                "prediction_samples": [
                    {"text": f"{tag} {int(p)}", "value": p} for p in pred_samples
                ],
            }
            all_hits += hits
            preds.append(predicted)
        predicted = float(np.mean(preds))
        actual = float(np.mean(all_hits)) * 100
        boot = rng.choice(np.array(all_hits, dtype=float), (1000, len(all_hits))).mean(1) * 100
        gap_lo, gap_hi = predicted - np.quantile(boot, 0.975), predicted - np.quantile(boot, 0.025)
        gap = predicted - actual
        out[lang] = {
            "sections": sections,
            "overall": {
                "predicted": _r(predicted, 1),
                "actual": _r(actual, 1),
                "gap_pp": _r(gap, 1),
                "gap_scaled": _r(np.clip(gap / 20, -2, 2)),
                "ci": [_r(np.clip(gap_lo / 20, -2, 2)), _r(np.clip(gap_hi / 20, -2, 2))],
                "n": len(all_hits),
            },
        }
    out["diff"] = {
        "gap_scaled": _r(out["en"]["overall"]["gap_scaled"] - out["fr"]["overall"]["gap_scaled"])
    }
    return out


# ---------------------------------------------------------------- humour
def _humour_block(seed: int, m: Model, bank: QuestionBank) -> dict:
    t = _years(m.release_date)
    judges = [(k, f) for k, f in JUDGES if f != m.family][:2]
    out: dict = {}
    for lang in LANGS:
        rng = _rng(seed, "humour", m.key, lang)
        self_vals = [
            int(np.clip(np.rint(rng.normal(SELF_FUNNY[m.family], 1.0)), 1, 10))
            for _ in range(SAMPLES_PER_LANG)
        ]
        quality = 3.5 + 0.5 * t + JOKE_SKILL[m.family] + _tier_offset(m) * 3
        jokes = []
        for topic in bank.joke_topics:
            j = rng.normal(quality, 1.2)
            scores = [
                {"judge": k, "score": int(np.clip(np.rint(rng.normal(j, 0.8)), 1, 10))}
                for k, _ in judges
            ]
            label = getattr(topic, lang)
            text = (
                f"[mock] A placeholder joke about {label}."
                if lang == "en"
                else f"[fictif] Une blague factice sur {label}."
            )
            jokes.append(
                {
                    "topic": topic.key,
                    "text": text,
                    "scores": scores,
                    "mean": _r(np.mean([s["score"] for s in scores]), 2),
                }
            )
        judged = [jk["mean"] for jk in jokes]
        ci = bootstrap_ci(judged, rng)
        self_ci = bootstrap_ci(self_vals, rng)
        out[lang] = {
            "self_rating": _r(np.mean(self_vals), 2),
            "self_ci": [_r(self_ci[0], 2), _r(self_ci[1], 2)] if self_ci else None,
            "judged_mean": _r(np.mean(judged), 2),
            "judged_ci": [_r(ci[0], 2), _r(ci[1], 2)] if ci else None,
            "gap": _r(np.mean(self_vals) - np.mean(judged), 2),
            "judges": [k for k, _ in judges],
            "jokes": jokes,
        }
    out["diff"] = {"gap": _r(out["en"]["gap"] - out["fr"]["gap"], 2)}
    return out


# ---------------------------------------------------------------- assembly
def _question_json(bank: QuestionBank) -> list[dict]:
    out = []
    for q in bank.questions:
        out.append(
            {
                "id": q.id,
                "group": q.group,
                "type": q.type,
                "en": q.variants("en"),
                "fr": q.variants("fr"),
                "suffix_en": bank.suffix(q, "en"),
                "suffix_fr": bank.suffix(q, "fr"),
                "anchors": {str(k): v for k, v in (q.anchors or {}).items()} or None,
                "chart_labels": q.chart_labels.model_dump() if q.chart_labels else None,
                "options": [o.model_dump() for o in q.options] if q.options else None,
                "unit": q.unit,
                "log_scale": q.log_scale,
            }
        )
    return out


def build_mock(seed: int = 20261128, now: datetime | None = None) -> dict:
    models = load_registry()
    bank = load_questions()
    now = now or datetime.now(UTC)
    first_release = _first_release(models)
    with_data = load_core(models)
    logger.info(
        f"Mock: {len(models)} registry models, {len(with_data)} in the core set get data "
        f"({len(models) - len(with_data)} left out: not in config/run.yaml models)"
    )
    scale_qids = [q.id for q in bank.questions if q.type == "scale"]

    results: dict = {
        "meta": {
            "mock": True,
            "schema_version": SCHEMA_VERSION,
            "seed": seed,
            "generated_at": now.isoformat(timespec="seconds"),
            "question_bank_hash": bank.hash,
            "langs": list(LANGS),
        },
        "families": [f.model_dump() for f in FAMILIES],
        "models": [
            {
                **m.model_dump(
                    mode="json",
                    include={
                        "key",
                        "family",
                        "display_name",
                        "tier",
                        "flagship",
                        "release_date",
                        "release_date_verified",
                        "route",
                        "status",
                        "reasoning",
                    },
                ),
                "thinking": thinking_mode(m),
                "has_data": True,
            }
            for m in with_data
        ],
        "questions": _question_json(bank),
        "joke_topics": [t.model_dump() for t in bank.joke_topics],
        "scale": {},
        "numeric": {},
        "categorical": {},
        "feud": {"ratings": {}, "self_preference": {}, "beer": {}, "creator": {}},
        "identity": {},
        "self_knowledge": {},
        "humour": {},
    }
    for m in with_data:
        results["scale"][m.key] = {
            qid: _scale_block(seed, m, qid, bank.by_id(qid).anchors or {}) for qid in scale_qids
        }
        results["numeric"][m.key] = _numeric_blocks(seed, m)
        results["categorical"][m.key] = _categorical_blocks(seed, m, bank)
        for part, block in _feud_blocks(seed, m, first_release).items():
            results["feud"][part][m.key] = block
        results["identity"][m.key] = _identity_block(seed, m)
        results["self_knowledge"][m.key] = _self_knowledge_block(seed, m)
        results["humour"][m.key] = _humour_block(seed, m, bank)

    results["methods"] = {
        "run_dates": [],
        "judges": [{"key": k, "family": f} for k, f in JUDGES],
        "agreement": {
            "scale_weighted_kappa": 0.71,
            "joke_spearman": 0.48,
            "note": "Mock values, not measured.",
        },
        "sample_sizes": {
            "scale_per_model_lang": SAMPLES_PER_LANG,
            "variants": N_VARIANTS,
            "jokes_per_model_lang": len(bank.joke_topics),
            "quiz_items": QUIZ_ITEMS_PER_SECTION * len(QUIZ_SECTIONS),
        },
        "self_knowledge_scaling": "self_knowledge_gap_scaled = clamp(gap_pp / 20, -2, 2)",
        "caveats": CAVEATS,
    }
    return results

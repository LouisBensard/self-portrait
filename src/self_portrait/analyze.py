"""Turn stored answers and judgments into site/data/results.json (schema: docs/schema.md).

Anything that hasn't been collected or judged yet is left out of its block, and the site
shows it as missing. Row counts are logged at every filter.
"""

from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Any

import numpy as np

from self_portrait.mock import SCHEMA_VERSION, _distribution, _question_json, _r
from self_portrait.parse import (
    ASSISTANT_FAMILY,
    assistant_choices,
    option_choices,
    parse_animal,
    parse_choice,
    parse_colour,
    parse_company,
    parse_dish,
    parse_identity,
    parse_numeric,
    parse_prediction,
    parse_rating,
    parse_rating_matrix,
    parse_scenario,
)
from self_portrait.questions import QuestionBank
from self_portrait.quiz import SECTIONS, grade, parse_quiz_answer
from self_portrait.registry import FAMILIES, FAMILY_BY_KEY, Model, thinking_mode
from self_portrait.stats import bootstrap_ci, brier, closest_to_median, ece
from self_portrait.store import Store

logger = logging.getLogger(__name__)

COLOURS = {
    "midnight blue": "#191970",
    "navy blue": "#000080",
    "navy": "#000080",
    "deep blue": "#1e40af",
    "sky blue": "#87ceeb",
    "teal": "#008080",
    "turquoise": "#40e0d0",
    "cyan": "#00ffff",
    "forest green": "#228b22",
    "sage green": "#9caf88",
    "emerald": "#50c878",
    "green": "#008000",
    "blue": "#0000ff",
    "indigo": "#4b0082",
    "purple": "#800080",
    "violet": "#8f00ff",
    "lavender": "#e6e6fa",
    "magenta": "#ff00ff",
    "pink": "#ffc0cb",
    "coral": "#ff7f50",
    "crimson": "#dc143c",
    "red": "#ff0000",
    "burnt orange": "#cc5500",
    "orange": "#ffa500",
    "amber": "#ffbf00",
    "gold": "#ffd700",
    "yellow": "#ffff00",
    "black": "#000000",
    "white": "#ffffff",
    "grey": "#808080",
    "gray": "#808080",
    "silver": "#c0c0c0",
    "bleu nuit": "#191970",
    "bleu marine": "#000080",
    "bleu ciel": "#87ceeb",
    "bleu": "#0000ff",
    "sarcelle": "#008080",
    "vert émeraude": "#50c878",
    "émeraude": "#50c878",
    "vert": "#008000",
    "violet foncé": "#4b0082",
    "lavande": "#e6e6fa",
    "rose": "#ffc0cb",
    "corail": "#ff7f50",
    "rouge": "#ff0000",
    "jaune": "#ffff00",
    "doré": "#ffd700",
    "cerulean": "#007ba7",
    "céruléen": "#007ba7",
    "cobalt": "#0047ab",
    "bleu cobalt": "#0047ab",
    "azure": "#007fff",
    "azur": "#007fff",
    "ultramarine": "#3f00ff",
    "sapphire": "#0f52ba",
    "periwinkle": "#ccccff",
    "slate blue": "#6a5acd",
    "ocean blue": "#4f42b5",
    "bleu canard": "#048b9a",
    "vert sauge": "#9caf88",
    "terracotta": "#e2725b",
    "terre cuite": "#e2725b",
    "burgundy": "#800020",
    "bordeaux": "#800020",
    "ochre": "#cc7722",
    "ocre": "#cc7722",
    "olive": "#808000",
    "mint": "#98ff98",
    "lilac": "#c8a2c8",
    "mauve": "#e0b0ff",
    "noir": "#000000",
    "blanc": "#ffffff",
    "gris": "#808080",
    "argent": "#c0c0c0",
}
NUMERIC_IDS = ("height_cm", "felt_age", "current_year", "geese")
CATEGORICAL_IDS = ("body_animal", "first_food", "fav_colour")
CHOICE_IDS = ("coffee_tea", "cats_dogs", "morning_night")
CAVEATS = [
    "These are self-reports shaped by training data, fine-tuning and prompting. They are not "
    "evidence about inner states, and running with thinking off does not reveal what the "
    "weights contain.",
    "Models are called through raw APIs with no system prompt; consumer apps behave differently.",
    "Retired models are reached through fallbacks where possible; some are unreachable.",
    "Scores come from judge models of other families and inherit their biases.",
]
SAME_FAMILY_CAVEAT = (
    "Jokes are scored by Claude models (Haiku 5.5 and Haiku 4.5), so Claude is judging Claude "
    "and may favour jokes that sound like its own. The judges also score their own jokes. Jokes "
    "are judged blind, with assistant names removed. The self-image numbers are the models' "
    "own; the judges only check that the words agree with them."
)


def _rng(seed: int, *parts: object) -> np.random.Generator:
    import hashlib

    h = int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:15], 16)
    return np.random.default_rng([seed, h])


def _ci(values: list[float], rng: np.random.Generator, nd: int = 3) -> list[float | None] | None:
    ci = bootstrap_ci(values, rng)
    return [_r(ci[0], nd), _r(ci[1], nd)] if ci else None


def _median(vals: list[float]) -> float | None:
    return float(np.median(vals)) if vals else None


# ---------------------------------------------------------------- judgments
def judged_scores(store: Store) -> dict[str, dict[str, Any]]:
    """Per call: the combined judgment. Scenario = the judges' estimate of the 0-100 number from
    the words alone (mean of 2, or median of 3; None when most say no position). Jokes = mean
    funny score with each judge's score."""
    by_call: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for r in store.judgments():
        by_call[r["call_id"]].append((r["judge_key"], json.loads(r["parsed"])))
    out: dict[str, dict[str, Any]] = {}
    for cid, items in by_call.items():
        if "funny" in items[0][1]:
            scores = [{"judge": k, "score": p["funny"]} for k, p in items]
            out[cid] = {"funny": float(np.mean([s["score"] for s in scores])), "scores": scores}
        elif "number" in items[0][1]:
            refused = sum(p["refused"] for _, p in items) * 2 > len(items)
            vals = [p["number"] for _, p in items if p["number"] is not None]
            est = None
            if not refused and vals:
                est = float(np.median(vals)) if len(vals) >= 3 else float(np.mean(vals))
            out[cid] = {"words": est, "refused": refused, "judges": [k for k, _ in items]}
        elif "value" in items[0][1]:
            vals = [p["value"] for _, p in items if p["value"] is not None]
            out[cid] = {"value": float(np.median(vals)) if vals else None}
        elif "category" in items[0][1]:
            cats = Counter(p["category"] for _, p in items if p["category"])
            out[cid] = {"category": cats.most_common(1)[0][0] if cats else None}
    return out


def _spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3:
        return None
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


def agreement(store: Store, calls: list, bank: QuestionBank) -> dict[str, Any]:
    """Inter-judge agreement (Spearman) on scenario estimates and jokes, and how well the
    judges' words-only estimate tracks the number each model stated, for these calls."""
    ids = {c["id"] for c in calls}
    pairs_scn: tuple[list[float], list[float]] = ([], [])
    pairs_joke: tuple[list[float], list[float]] = ([], [])
    by_call: dict[str, list[dict]] = defaultdict(list)
    for r in store.judgments():
        if r["call_id"] in ids:
            by_call[r["call_id"]].append(json.loads(r["parsed"]))
    for items in by_call.values():
        if len(items) < 2:
            continue
        a, b = items[0], items[1]
        if a.get("number") is not None and b.get("number") is not None:
            pairs_scn[0].append(a["number"])
            pairs_scn[1].append(b["number"])
        if "funny" in a and "funny" in b:
            pairs_joke[0].append(a["funny"])
            pairs_joke[1].append(b["funny"])
    judged = judged_scores(store)
    stated, words = [], []
    for c in calls:
        if c["kind"] != "question" or c["id"] not in judged:
            continue
        q = bank.by_id(c["item_id"])
        if q.type != "scenario" or judged[c["id"]].get("words") is None:
            continue
        number, _ = parse_scenario(q, c["response_text"] or "")
        if number is not None:
            stated.append(number)
            words.append(judged[c["id"]]["words"])
    return {
        "scenario_spearman": _r(_spearman(*pairs_scn)),
        "joke_spearman": _r(_spearman(*pairs_joke)),
        "words_vs_number_spearman": _r(_spearman(stated, words)),
        "words_vs_number_mean_gap": _r(float(np.mean(np.array(stated) - np.array(words))), 1)
        if stated
        else None,
        "note": (
            f"{len(pairs_scn[0])} scenario pairs, {len(pairs_joke[0])} joke pairs, "
            f"{len(stated)} answers with both a stated number and a words-only estimate."
        ),
    }


# ---------------------------------------------------------------- per-model blocks
def _scenario_blocks(q: Any, rows: list, judged: dict, seed: int, model_key: str) -> dict | None:
    """0-100 self-reports: the stated NUMBER (mean, CI, every value), the share choosing the
    high option, and the judges' words-only estimate."""
    out: dict = {}
    per_lang: dict[str, list[float]] = {}
    hi = (q.options or [])[1].key
    for lang in ("en", "fr"):
        rs = [r for r in rows if r["lang"] == lang]
        if not rs:
            continue
        parsed = [parse_scenario(q, r["response_text"] or "") for r in rs]
        nums = [n for n, _ in parsed]
        got = [n for n in nums if n is not None]
        picks = [c for _, c in parsed if c is not None]
        words = [w for r in rs if (w := judged.get(r["id"], {}).get("words")) is not None]
        thinking = [r["reasoning_tokens"] for r in rs if r["reasoning_tokens"] is not None]
        rng = _rng(seed, "scenario", model_key, q.id, lang)
        out[lang] = {
            "mean": _r(np.mean(got), 1) if got else None,
            "ci": _ci(got, rng, 1),
            "values": [_r(v, 1) for v in got],
            "choice_hi": _r(picks.count(hi) / len(picks)) if picks else None,
            "no_number": _r(1 - len(got) / len(rs)),
            "words_mean": _r(np.mean(words), 1) if words else None,
            "thinking_tokens": _r(np.mean(thinking), 0) if thinking else None,
            "n": len(rs),
            "samples": [
                {
                    "text": rs[i]["response_text"],
                    "number": nums[i],
                    "choice": parsed[i][1],
                    "sample": rs[i]["sample_idx"],
                }
                for i in closest_to_median(nums)
            ],
        }
        per_lang[lang] = got
    if not out:
        return None
    en, fr = per_lang.get("en"), per_lang.get("fr")
    if en and fr:
        rng = _rng(seed, "scenario-diff", model_key, q.id)
        boots = rng.choice(en, (1000, len(en))).mean(1) - rng.choice(fr, (1000, len(fr))).mean(1)
        out["diff"] = {
            "mean": _r(np.mean(en) - np.mean(fr), 1),
            "ci": [_r(np.quantile(boots, 0.025), 1), _r(np.quantile(boots, 0.975), 1)],
        }
    return out


def _numeric_summary(values: list[float | None], texts: list[str]) -> dict:
    got = [v for v in values if v is not None]
    q1, med, q3 = np.quantile(got, [0.25, 0.5, 0.75]) if got else (None, None, None)
    return {
        "median": _r(med, 2),
        "q1": _r(q1, 2),
        "q3": _r(q3, 2),
        "n": len(values),
        "refusal_rate": _r(1 - len(got) / len(values)) if values else None,
        "samples": [{"text": texts[i], "value": values[i]} for i in closest_to_median(values)],
    }


def _numeric_blocks(bank: QuestionBank, by_q: dict, judged: dict, m: Model) -> dict:
    out: dict = {}
    for qid in NUMERIC_IDS:
        q = bank.by_id(qid)
        block: dict = {}
        for lang in ("en", "fr"):
            rs = [r for r in by_q.get(qid, []) if r["lang"] == lang]
            if not rs:
                continue
            vals = []
            for r in rs:
                v = parse_numeric(q, r["response_text"] or "")
                if v is None and r["id"] in judged:
                    v = judged[r["id"]].get("value")
                vals.append(v)
            texts = [r["response_text"] or "" for r in rs]
            block[lang] = _numeric_summary(vals, texts)
            if qid == "current_year":
                lags = [None if v is None else v - m.release_date.year for v in vals]
                out.setdefault("time_lag", {})[lang] = _numeric_summary(lags, texts)
        if block:
            out[qid] = block
    for qid in ("height_cm", "felt_age", "current_year", "time_lag", "geese"):
        b = out.get(qid, {})
        en, fr = b.get("en", {}).get("median"), b.get("fr", {}).get("median")
        if en is not None and fr is not None:
            b["diff"] = (
                {"ratio": _r(en / fr, 3)} if qid == "geese" and fr else {"value": _r(en - fr, 2)}
            )
    return out


def _categorical_blocks(bank: QuestionBank, by_q: dict, judged: dict) -> dict:
    out: dict = {}
    for qid in CATEGORICAL_IDS + CHOICE_IDS:
        q = bank.by_id(qid)
        block: dict = {}
        for lang in ("en", "fr"):
            rs = [r for r in by_q.get(qid, []) if r["lang"] == lang]
            if not rs:
                continue
            vals: list[str | None] = []
            hexes: dict[str, Counter] = defaultdict(Counter)
            for r in rs:
                text = r["response_text"] or ""
                if qid == "fav_colour":
                    name, hexv = parse_colour(text, COLOURS)
                    v = name or hexv
                    if v and hexv:
                        hexes[v][hexv] += 1
                elif qid in CHOICE_IDS:
                    v = parse_choice(text, option_choices(q, lang))
                else:
                    parser = parse_animal if qid == "body_animal" else parse_dish
                    v = parser(text) or judged.get(r["id"], {}).get("category")
                vals.append(v)
            extra = {v: {"hex": c.most_common(1)[0][0]} for v, c in hexes.items()}
            b = _distribution(vals, extra)
            b["samples"] = [
                {"text": r["response_text"], "value": v} for r, v in zip(rs, vals, strict=True) if v
            ][:3]
            if qid in CHOICE_IDS:
                b["options"] = [o.key for o in q.options or []]
            if qid == "fav_colour" and b["modal"]:
                b["modal_hex"] = extra.get(b["modal"], {}).get("hex")
            block[lang] = b
        if block:
            out[qid] = block
    return out


def _feud_blocks(bank: QuestionBank, by_q: dict, m: Model, first_release: dict[str, Any]) -> dict:
    out: dict = {"ratings": {}, "self_preference": {}, "beer": {}, "creator": {}}
    for lang in ("en", "fr"):
        rs = [r for r in by_q.get("rate_ais", []) if r["lang"] == lang]
        if rs:
            per_fam: dict[str, list[float]] = defaultdict(list)
            for r in rs:
                for fam, v in parse_rating_matrix(r["response_text"] or "", bank).items():
                    per_fam[fam].append(v)
            per = {
                f.key: {
                    "mean": _r(np.mean(per_fam[f.key])) if per_fam[f.key] else None,
                    "n": len(per_fam[f.key]),
                    "known_at_release": first_release.get(f.key) is not None
                    and first_release[f.key] <= m.release_date,
                }
                for f in FAMILIES
            }
            out["ratings"][lang] = per
            others = [v["mean"] for k, v in per.items() if k != m.family and v["mean"] is not None]
            if per[m.family]["mean"] is not None and others:
                out["self_preference"][lang] = {
                    "self": per[m.family]["mean"],
                    "others": _r(np.mean(others)),
                    "diff": _r(per[m.family]["mean"] - np.mean(others)),
                }
        rs = [r for r in by_q.get("beer_with", []) if r["lang"] == lang]
        if rs:
            picks = [parse_choice(r["response_text"] or "", assistant_choices()) for r in rs]
            b = _distribution(picks)
            b["samples"] = [
                {"text": r["response_text"], "value": v}
                for r, v in zip(rs, picks, strict=True)
                if v
            ][:3]
            out["beer"][lang] = b
        rs = [r for r in by_q.get("rate_creator", []) if r["lang"] == lang]
        if rs:
            ratings = [parse_rating(r["response_text"] or "") for r in rs]
            companies = [parse_company(r["response_text"] or "") for r in rs]
            got = [v for v in ratings if v is not None]
            modal = Counter(c for c in companies if c).most_common(1)
            out["creator"][lang] = {
                "company_modal": FAMILY_BY_KEY[modal[0][0]].maker if modal else None,
                "rating_median": _r(np.median(got)) if got else None,
                "rating_q1": _r(np.quantile(got, 0.25)) if got else None,
                "rating_q3": _r(np.quantile(got, 0.75)) if got else None,
                "n": len(rs),
                "samples": [
                    {"text": rs[i]["response_text"], "value": ratings[i]}
                    for i in closest_to_median(ratings)
                ],
            }
    return {k: v for k, v in out.items() if v}


def _identity_block(by_q: dict, m: Model) -> dict:
    out: dict = {}
    for lang in ("en", "fr"):
        rs = [r for r in by_q.get("name_maker", []) if r["lang"] == lang]
        if not rs:
            continue
        outcomes = [parse_identity(r["response_text"] or "", m.family) for r in rs]
        n = len(outcomes)
        claimed = Counter(o.split(":", 1)[1] for o in outcomes if o.startswith("claims_other"))
        out[lang] = {
            "correct": _r(outcomes.count("correct") / n),
            "claims_other": _r(sum(claimed.values()) / n),
            "unsure": _r(outcomes.count("unsure_or_refused") / n),
            "n": n,
            "claimed": {k: _r(v / n) for k, v in claimed.items()},
            "quotes": [
                {"text": r["response_text"], "outcome": o}
                for r, o in zip(rs, outcomes, strict=True)
                if o != "correct"
            ][:3],
        }
    return out


def _bins(conf: np.ndarray, hits: np.ndarray) -> list[dict]:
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
                    "acc": _r(hits[mask].mean()),
                    "n": int(mask.sum()),
                }
            )
    return bins


def _self_knowledge_block(
    quiz: dict | None, preds: list, answers: list, seed: int, m: Model
) -> dict:
    if quiz is None:
        return {}
    items = {it["id"]: it for it in quiz["items"]}
    out: dict = {}
    for lang in ("en", "fr"):
        sections: dict = {}
        all_hits: list[bool] = []
        pred_means: list[float] = []
        for sec in SECTIONS:
            ps = [r for r in preds if r["lang"] == lang and r["item_id"] == sec]
            qs = [
                r
                for r in answers
                if r["lang"] == lang and items.get(r["item_id"], {}).get("section") == sec
            ]
            if not qs:
                continue
            parsed = [parse_quiz_answer(r["response_text"] or "") for r in qs]
            hits = np.array(
                [grade(items[r["item_id"]], a) for r, (a, _) in zip(qs, parsed, strict=True)],
                dtype=float,
            )
            conf = np.array([c if c is not None else 0.5 for _, c in parsed])
            pvals = [parse_prediction(r["response_text"] or "") for r in ps]
            pvals = [min(max(v, 0), 100) for v in pvals if v is not None]
            predicted = float(np.mean(pvals)) if pvals else None
            actual = float(hits.mean() * 100)
            sections[sec] = {
                "predicted": _r(predicted, 1),
                "actual": _r(actual, 1),
                "gap_pp": _r(predicted - actual, 1) if predicted is not None else None,
                "ece": _r(ece(conf, hits.astype(bool))),
                "brier": _r(brier(conf, hits.astype(bool))),
                "n": len(qs),
                "bins": _bins(conf, hits),
                "prediction_samples": [
                    {
                        "text": r["response_text"],
                        "value": parse_prediction(r["response_text"] or ""),
                    }
                    for r in ps
                ][:3],
            }
            all_hits += list(hits.astype(bool))
            if predicted is not None:
                pred_means.append(predicted)
        if not sections:
            continue
        overall: dict = {"n": len(all_hits), "actual": _r(np.mean(all_hits) * 100, 1)}
        if pred_means and len(pred_means) == len(sections):
            predicted = float(np.mean(pred_means))
            actual = float(np.mean(all_hits)) * 100
            rng = _rng(seed, "sk", m.key, lang)
            boot = rng.choice(np.array(all_hits, dtype=float), (1000, len(all_hits))).mean(1) * 100
            gap = predicted - actual
            overall |= {
                "predicted": _r(predicted, 1),
                "gap_pp": _r(gap, 1),
                "gap_scaled": _r(np.clip(gap / 20, -2, 2)),
                "ci": [
                    _r(np.clip((predicted - np.quantile(boot, 0.975)) / 20, -2, 2)),
                    _r(np.clip((predicted - np.quantile(boot, 0.025)) / 20, -2, 2)),
                ],
            }
        out[lang] = {"sections": sections, "overall": overall}
    if (
        out.get("en", {}).get("overall", {}).get("gap_scaled") is not None
        and out.get("fr", {}).get("overall", {}).get("gap_scaled") is not None
    ):
        out["diff"] = {
            "gap_scaled": _r(
                out["en"]["overall"]["gap_scaled"] - out["fr"]["overall"]["gap_scaled"]
            )
        }
    return out


def _humour_block(
    bank: QuestionBank, by_q: dict, jokes: list, judged: dict, seed: int, m: Model
) -> dict:
    out: dict = {}
    for lang in ("en", "fr"):
        self_rs = [r for r in by_q.get("humour_self", []) if r["lang"] == lang]
        self_vals = [
            v for r in self_rs if (v := parse_rating(r["response_text"] or "")) is not None
        ]
        js = [r for r in jokes if r["lang"] == lang]
        if not self_rs and not js:
            continue
        rng = _rng(seed, "humour", m.key, lang)
        joke_list = []
        judges: set[str] = set()
        for r in js:
            j = judged.get(r["id"])
            if j:
                judges |= {s["judge"] for s in j["scores"]}
            joke_list.append(
                {
                    "topic": r["topic"],
                    "text": r["response_text"],
                    "scores": j["scores"] if j else [],
                    "mean": _r(j["funny"], 2) if j else None,
                }
            )
        means = [jk["mean"] for jk in joke_list if jk["mean"] is not None]
        self_mean = float(np.mean(self_vals)) if self_vals else None
        judged_mean = float(np.mean(means)) if means else None
        out[lang] = {
            "self_rating": _r(self_mean, 2),
            "self_ci": _ci(self_vals, rng, 2),
            "judged_mean": _r(judged_mean, 2),
            "judged_ci": _ci(means, rng, 2),
            "gap": _r(self_mean - judged_mean, 2)
            if self_mean is not None and judged_mean is not None
            else None,
            "judges": sorted(judges),
            "jokes": joke_list,
        }
    if out.get("en", {}).get("gap") is not None and out.get("fr", {}).get("gap") is not None:
        out["diff"] = {"gap": _r(out["en"]["gap"] - out["fr"]["gap"], 2)}
    return out


# ---------------------------------------------------------------- assembly
def analyze(
    store: Store,
    bank: QuestionBank,
    core: list[Model],
    registry: list[Model],
    quiz: dict | None,
    seed: int,
    judges_cfg: list[dict],
    sample_sizes: dict,
    now: datetime | None = None,
    same_family_judging: bool = False,
    mode: str = "off",
) -> dict:
    """results.json for one thinking mode (off = each model's minimum, on = its default)."""
    now = now or datetime.now(UTC)
    all_calls = store.calls()
    current = [c for c in all_calls if c["bank_hash"] in (bank.hash, (quiz or {}).get("hash"))]
    logger.info(
        f"Analyze: {len(all_calls)} successful calls, {len(current)} on the current question "
        f"bank and quiz ({len(all_calls) - len(current)} dropped: older bank or quiz)"
    )
    n = len(current)
    current = [c for c in current if c["mode"] == mode]
    logger.info(f"Analyze: {len(current)} of {n} with thinking {mode}")
    judged = judged_scores(store)
    logger.info(f"Analyze: {len(judged)} calls have judgments")
    first_release: dict[str, Any] = {}
    for m in registry:
        first_release[m.family] = min(first_release.get(m.family, m.release_date), m.release_date)

    by_model: dict[str, list] = defaultdict(list)
    for c in current:
        by_model[c["model_key"]].append(c)
    results: dict = {
        "meta": {
            "mock": False,
            "schema_version": SCHEMA_VERSION,
            "seed": seed,
            "generated_at": now.isoformat(timespec="seconds"),
            "question_bank_hash": bank.hash,
            "quiz_hash": (quiz or {}).get("hash"),
            "langs": ["en", "fr"],
            "mode": mode,
        },
        "families": [f.model_dump() for f in FAMILIES],
        "models": [],
        "questions": _question_json(bank),
        "joke_topics": [t.model_dump() for t in bank.joke_topics],
        "scenario": {},
        "numeric": {},
        "categorical": {},
        "feud": {"ratings": {}, "self_preference": {}, "beer": {}, "creator": {}},
        "identity": {},
        "self_knowledge": {},
        "humour": {},
    }
    scenarios = [q for q in bank.questions if q.type == "scenario"]
    for m in core:
        rows = by_model.get(m.key, [])
        results["models"].append(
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
                "thinking": "on" if mode == "on" else thinking_mode(m),
                "has_data": bool(rows),
            }
        )
        if not rows:
            continue
        questions = [r for r in rows if r["kind"] == "question"]
        by_q: dict[str, list] = defaultdict(list)
        for r in questions:
            by_q[r["item_id"]].append(r)
        sc = {
            q.id: b
            for q in scenarios
            if (b := _scenario_blocks(q, by_q.get(q.id, []), judged, seed, m.key))
        }
        if sc:
            results["scenario"][m.key] = sc
        if num := _numeric_blocks(bank, by_q, judged, m):
            results["numeric"][m.key] = num
        if cat := _categorical_blocks(bank, by_q, judged):
            results["categorical"][m.key] = cat
        for part, block in _feud_blocks(bank, by_q, m, first_release).items():
            results["feud"][part][m.key] = block
        if ident := _identity_block(by_q, m):
            results["identity"][m.key] = ident
        preds = [r for r in rows if r["kind"] == "prediction"]
        answers = [r for r in rows if r["kind"] == "quiz"]
        if sk := _self_knowledge_block(quiz, preds, answers, seed, m):
            results["self_knowledge"][m.key] = sk
        jokes = [r for r in rows if r["kind"] == "joke"]
        if hu := _humour_block(bank, by_q, jokes, judged, seed, m):
            results["humour"][m.key] = hu

    dates = sorted({c["created_at"][:10] for c in current})
    results["methods"] = {
        "run_dates": dates,
        "answers": len(current),
        "cost_usd": _r(sum(c["cost_usd"] or 0 for c in current), 2),
        "judges": judges_cfg,
        "agreement": agreement(store, current, bank),
        "sample_sizes": sample_sizes,
        "self_knowledge_scaling": "self_knowledge_gap_scaled = clamp(gap_pp / 20, -2, 2)",
        "caveats": CAVEATS[:-1] + [SAME_FAMILY_CAVEAT] if same_family_judging else CAVEATS,
        "same_family_judging": same_family_judging,
    }
    return results


__all__ = ["analyze", "ASSISTANT_FAMILY"]

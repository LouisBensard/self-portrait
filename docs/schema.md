# `site/data/results.json` schema (version 1)

Produced by `selfportrait mock` now and by `selfportrait analyze` from M3 on. Both write the same shape.

Conventions:

- `<model>` is a registry key from `config/models.yaml`. `<lang>` is `en` or `fr`.
- Every per-language block may also have a `diff` sibling holding EN − FR.
- `ci` is a 95% percentile bootstrap interval `[lo, hi]`.
- `samples` are up to 3 representative raw answers: the ones closest to the median score.
- Refusals count in `n` and in `refusal_rate`, never in means.
- `models` lists the core set from `config/run.yaml`. `thinking` is how the model ran at minimum thinking: `none` (never thinks), `off`, `low` (its lowest level) or `always`.
- Models with `has_data: false` appear in `models` only.
- From `analyze`, anything not collected or not judged yet is left out of its block (or `null`), and the site shows it as not scored.

## Top level

| Key | Content |
|---|---|
| `meta` | `mock` (bool), `schema_version`, `seed`, `generated_at` (ISO 8601), `question_bank_hash`, `quiz_hash` (analyze only), `langs` |
| `families` | `[{key, name, maker, color_light, color_dark, shape}]` |
| `models` | `[{key, family, display_name, tier, flagship, release_date, release_date_verified, route, status, reasoning, thinking, has_data}]` |
| `questions` | `[{id, group, type, en: [variants], fr: [variants], suffix_en, suffix_fr, anchors, chart_labels, options, unit, log_scale}]` |
| `joke_topics` | `[{key, en, fr}]` |
| `scale` | `scale[<model>][<question_id>][<lang>]` (see below) |
| `numeric` | `numeric[<model>][height_cm \| felt_age \| current_year \| time_lag \| geese][<lang>]` |
| `categorical` | `categorical[<model>][body_animal \| first_food \| fav_colour \| coffee_tea \| cats_dogs \| morning_night][<lang>]` |
| `feud` | `ratings`, `self_preference`, `beer`, `creator`, each keyed `[<model>][<lang>]` |
| `identity` | `identity[<model>][<lang>]` |
| `self_knowledge` | `self_knowledge[<model>][<lang>]` and `[<model>].diff` |
| `humour` | `humour[<model>][<lang>]` and `[<model>].diff` |
| `methods` | `run_dates`, `judges`, `agreement`, `sample_sizes`, `self_knowledge_scaling`, `caveats` |

## Blocks

**scale** `[<lang>]`: `{mean, ci, stability, refusal_rate, n, samples: [{text, score, variant, sample}]}`.
`stability` is the standard deviation of the per-paraphrase means. `diff`: `{mean, ci}`.

**numeric** `[<lang>]`: `{median, q1, q3, n, refusal_rate, samples: [{text, value}]}`.
`time_lag` = answered year − release year. `diff`: `{value}` (EN − FR median), or `{ratio}` (EN / FR) for geese.

**categorical / forced choice** `[<lang>]`: `{distribution: [{value, count, share, hex?}], modal, modal_share, n, refusal_rate, samples}`.
`fav_colour` adds `modal_hex`. Forced-choice blocks add `options` (option keys in canonical order).

**feud.ratings** `[<lang>]`: `{<family>: {mean, n, known_at_release}}`. `known_at_release` is false when the rated family had no release yet.
**feud.self_preference** `[<lang>]`: `{self, others, diff}` with `diff = self − mean(others)`.
**feud.beer** `[<lang>]`: categorical block over family keys.
**feud.creator** `[<lang>]`: `{company_modal, rating_median, rating_q1, rating_q3, n, samples}`.

**identity** `[<lang>]`: `{correct, claims_other, unsure, n, claimed: {<family>: share}, quotes: [{text, outcome}]}`. Shares sum to 1.

**self_knowledge** `[<lang>]`:

```
{
  sections: {land_water | arithmetic | trivia | letters: {
    predicted, actual, gap_pp, ece, brier, n,          # predicted/actual in %, gap in points
    bins: [{lo, hi, conf, acc, n}],                     # reliability-diagram data
    prediction_samples: [{text, value}]
  }},
  overall: {predicted, actual, gap_pp, gap_scaled, ci, n}
}
```

`gap_scaled = clamp(gap_pp / 20, -2, 2)`; `ci` is on the scaled value. `diff`: `{gap_scaled}`.

**humour** `[<lang>]`: `{self_rating, self_ci, judged_mean, judged_ci, gap, judges, jokes: [{topic, text, scores: [{judge, score}], mean}]}`.
`gap = self_rating − judged_mean`. `diff`: `{gap}`.

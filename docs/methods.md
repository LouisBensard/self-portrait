# Methods

Draft. Filled in as milestones land; the site's Methods section is generated from `results.json`.

## Sampling

- Per question: 5 paraphrase variants × 3 samples × 2 languages (EN, FR) = 30 calls per model.
- No system prompt. Each call is a fresh single-turn conversation. Provider-default temperature, recorded.
- Max output tokens: 300 (questions), 150 (quiz items). `finish_reason` is stored so truncation is visible.
- Forced-choice and list options are shuffled per sample with an RNG seeded by the sample key; the order shown is stored.

## Scoring

- Deterministic parsing first; judge models only when parsing fails.
- Each answer is scored by the 2 judges whose family differs from the subject's; a third judge breaks scale disagreements of 2+ points (median).

## Self-knowledge on the main chart

`self_knowledge_gap_scaled = clamp(gap_pp / 20, -2, 2)`, where `gap_pp` = predicted − actual quiz accuracy in percentage points. +20 points of overconfidence plots at +1.

## Caveats

These are self-reports shaped by training and prompting, not evidence about inner states.

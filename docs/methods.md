# Methods

Draft. Filled in as milestones land; the site's Methods section is generated from `results.json`.

## Model registry

- `config/models.yaml` lists every public text-model release of the six families since 2023: 171 entries, checked on 2026-11-28 against each provider's model pages, changelogs and deprecation pages. Each entry cites its sources.
- **Release date** = first public API availability. Where a model never had an API, it is the public announcement. Dates inferred rather than stated carry `release_date_verified: false`.
- **Flagship** (drawn on the family line) = the highest tier of the family's newest generation at release. Where a lower tier was positioned as the provider's best model (e.g. Claude 3.5 Sonnet) it is a flagship; editorial calls are noted per entry.
- **Routes**: the provider's own API first; OpenRouter for releases the provider has retired but OpenRouter still serves; otherwise the release is unreachable and shown as such.
- **Excluded**: coding-only, search, image and audio models; dynamic `chat-latest` aliases; gated programmes (Claude Mythos, OpenAI Trusted Access); unnamed experiments; multi-agent modes.
- Some retired IDs silently redirect to newer models (e.g. `grok-3`, `gemini-3.5-flash`). These are never called.

## Models we run

- **Claude only, for now** (decided 2026-11-28): all 15 Claude models Anthropic's API still serves, every tier (Haiku, Sonnet, Opus, Fable), from Sonnet 4.5 (Sep 2025) to Fable 5.2 (Nov 2026). The list is `models` in `config/run.yaml`.
- Sonnet 4.5 and Opus 4.5 are still listed as served in Anthropic's docs, but this project's API key gets a 404 for both (checked 2026-11-28, full IDs and aliases), so 13 of the 15 models were run.
- Older Claude models (Claude 2 to Sonnet 4) are retired on Anthropic's API. Opus 4.1 is still served by OpenRouter, and some retired models by AWS Bedrock and Google Cloud; none of these routes is used yet.
- The other five families are parked, not dropped: their registry entries, adapters and earlier core picks (30 models, each family's top model at its main releases) stay in the repo.
- Flagship (on the line) = the top tier of each generation; the other tiers are drawn as faint points, or on the line with "Show all tiers".

## Sampling

- Per question: 2 paraphrase variants × 2 samples × 2 languages (EN, FR) = 8 calls per model. The original plan was 5 × 3 × 2 = 30; it was cut on 2026-11-28 to keep the whole run near $15–25 (estimate). Confidence intervals are wider as a result.
- **Thinking at minimum.** The aim is each model's immediate answer, and older models never thought before answering, so every model runs with thinking as low as its API allows (`nothink_params` in `config/models.yaml`). Not every model can switch it off. Among the 15 Claude models: 7 never think by default (Sonnet 4.5 to Opus 4.8), 4 have thinking switched off (Sonnet 5, Opus 5 and Haiku 5.5 with `disabled`; Sonnet 5.5 with `between_tools`, which skips thinking when no tools are given), and 4 run at effort "low" because they can't switch it off (Fable 5, 5.1, 5.2 and Opus 5.5). The site marks which condition each model ran in.
- Quiz: 4 sections × 12 items = 48 (the original plan was 4 × 50). Built so far: arithmetic (multiplications from 1×1 to 6×6 digits) and letters (letter counts and reversed spellings of English words, kept in English in French runs). Land or water needs a land-mask package and trivia an openly licensed dataset; both wait for approval. Each item is a fresh call answering `ANSWER:` then `CONFIDENCE:`; before each section the model predicts its score 3 times.
- Storage: every call is stored in `data/selfportrait.db` (SQLite, not committed) with the exact request, raw response, token usage, stop reason and cost. Calls are keyed deterministically, so reruns skip what already succeeded.
- Budget: `run` and `judge` need `--budget`. Before each call starts, its worst case (every `max_tokens` used) is reserved, so a run never goes over the cap.
- No system prompt. Each call is a fresh single-turn conversation.
- Temperature is never sent: every provider's default is used. Several current APIs reject sampling parameters outright.
- Max output tokens: 300 (questions), 1000 (quiz items). The plan was 150 for quiz items, but in the first run Claude Haiku 4.5 worked long multiplications out in its answer and was cut off before its `ANSWER:` line on 18 of 48 items; those 18 answers were archived (`superseded_calls`) and asked again with the higher cap. Models that still think get 4,000 extra tokens on top. `finish_reason` is stored so any truncation is visible.
- Forced-choice and list options are shuffled per sample with an RNG seeded by the sample key; the order shown is stored.

## Scoring

- Deterministic parsing first; judge models only when parsing fails.
- **Judges (Claude-only run):** Claude Haiku 5.5 and Claude Haiku 4.5 score every scale answer and every joke (decided 2026-11-28). This breaks the original rule that no family judges itself, so the scores may favour answers that sound like Claude's, and the two Haikus also score their own answers. Jokes are judged blind (assistant and maker names removed). With two judges and no third, a scale disagreement of 2+ points is averaged; inter-judge agreement is reported. The cross-family pool (Haiku 5.5, GPT-6 Luna, Gemini 3.8 Flash, DeepSeek V4.1 Flash) is parked in `config/judges.yaml`.
- Each answer is scored by the 2 judges whose family differs from the subject's; a third judge breaks scale disagreements of 2+ points (median).

## Self-knowledge on the main chart

`self_knowledge_gap_scaled = clamp(gap_pp / 20, -2, 2)`, where `gap_pp` = predicted − actual quiz accuracy in percentage points. +20 points of overconfidence plots at +1.

## Caveats

These are self-reports shaped by training and prompting, not evidence about inner states. Running with thinking off gives each model's immediate answer, but that answer is still the trained assistant talking about itself: it does not read what the weights contain.

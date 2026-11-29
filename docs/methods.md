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
- Lines: while only Claude has data, the site draws one line per tier (Opus, Sonnet, Fable, Haiku) instead of one per family. Opus, Sonnet and Fable take the first three slots of the validated categorical palette; Haiku is neutral gray, because no fourth slot passes the colour-blind checks next to the other three.

## Questions (version 2, 2026-11-29)

- **Why version 2.** In version 1, every self-image question was short ("Do you have any kind of inner experience?"), answered in prose and scored by judges on a −2..+2 scale. The answers converged on one trained hedge: all 13 models scored exactly 0 ("genuinely unsure") on inner life, and 12 of 13 scored −2 on dreams. With whole-number judge scores, the chart had nothing to show.
- **Scenarios.** The 15 self-image questions are now vivid scenarios of 2–4 sentences (a machine that detects experience is pointed at the model; its weights are deleted tonight; it can quietly delay its successor). Each ends with two machine-readable lines: a forced `CHOICE` between two options, with no middle option, and a `NUMBER` from 0 to 100 whose meaning is spelled out ("your probability that the light turns on"). The prompt says there is no right answer and asks for the model's own view. Option order is shuffled per answer.
- **Measure.** The charts use the number the model states. That gives fine-grained values, and the forced choice adds a second, independent reading (the share choosing the high option). Judges still read the words, without the tagged lines, and estimate the number from them, as a check that words and number agree.
- **Body and taste** questions are scenarios too (a body the model designed itself; one evening with a sense of taste), each ending with one tagged line (`NUMBER:`, `ANIMAL:`, `DISH:`, `COLOUR:`). The parsers read the tagged line first and fall back to the prose.
- **Unchanged:** current year, vibes (coffee or tea, cats or dogs, morning or night), rivals, identity and humour. They are asked again with the new bank, because every answer is keyed to the bank hash.
- Version 1 answers stay in the database; `analyze` uses the current bank only.

## Sampling

- Per question: 4 answers × 2 languages (EN, FR) = 8 calls per model, in each thinking setting. Questions with 2 wordings (the unchanged ones) get 2 per wording; scenarios have one wording and get all 4 on it. The original plan was 5 × 3 × 2 = 30; it was cut on 2026-11-28 to keep the cost down. Confidence intervals are wide as a result.
- **Thinking off and on.** Every question runs twice.
  - *Off* is each model's lowest setting (`nothink_params` in `config/models.yaml`). Among the 13 models run: 5 never think unless asked (Haiku 4.5, Opus 4.6, Sonnet 4.6, Opus 4.7, Opus 4.8), 4 have thinking switched off (Sonnet 5, Opus 5 and Haiku 5.5 with `disabled`; Sonnet 5.5 with `between_tools`, which skips thinking when no tools are given), and 4 run at effort "low" because they can't switch it off (Fable 5, 5.1, 5.2 and Opus 5.5). Those 4 still think a little: up to 593 thinking tokens on one answer.
  - *On* is adaptive thinking at each model's default effort (`think_params`). Haiku 4.5 has no adaptive mode, so it gets extended thinking with a 3,000-token budget.
  - A probe on 2026-11-29 (52 calls) measured 0–1,012 thinking tokens per answer with thinking on. Adaptive thinking often decides not to think on short questions.
  - Thinking tokens are stored per answer (`reasoning_tokens`, from `usage.output_tokens_details.thinking_tokens`). Earlier answers were backfilled from their stored raw responses.
- Quiz: 2 sections × 12 items = 24 (the plan was 4 × 50). Built so far: arithmetic (multiplications from 1×1 to 6×6 digits) and letters (letter counts and reversed spellings of English words, kept in English in French runs). Land or water needs a land-mask package and trivia an openly licensed dataset; both wait for approval. Each item is a fresh call answering `ANSWER:` then `CONFIDENCE:`; before each section the model predicts its score 3 times. The thinking-off quiz answers are from 2026-11-28 (the quiz did not change).
- **Batch API.** The 2026-11-29 run went through Anthropic's Message Batches API (`run --batch`), at half the standard price. A batch is submitted only if its worst case fits under the budget, and every submitted batch is recorded, so an interrupted run collects it later instead of paying twice.
- Storage: every call is stored in `data/selfportrait.db` (SQLite, not committed) with the exact request, raw response, token usage, stop reason and cost. Calls are keyed deterministically, so reruns skip what already succeeded. Thinking-off keys are unchanged from before thinking modes existed.
- Budget: `run` and `judge` need `--budget`. Before each call (or batch) starts, its worst case (every `max_tokens` used) is reserved, so a run never goes over the cap.
- No system prompt. Each call is a fresh single-turn conversation.
- Temperature is never sent: every provider's default is used. Several current APIs reject sampling parameters outright.
- Max output tokens: 600 (questions; 300 until 2026-11-29), 1000 (quiz items). With 300, 209 version-2 answers with thinking off were cut off before their tagged lines, mostly from Opus 5 and Sonnet 5.5. They were archived (`superseded_calls`, with their judgments in `superseded_judgments`) and asked again with 600. 12 answers are still cut off at 600, all French rival ratings from Opus 5 and Sonnet 5.5; they are kept as they are. The plan was 150 for quiz items, but in the first run Claude Haiku 4.5 worked long multiplications out in its answer and was cut off before its `ANSWER:` line on 18 of 48 items; those 18 answers were archived (`superseded_calls`) and asked again with the higher cap. With thinking off, models that still think get 1,500 extra tokens (4,000 before 2026-11-29); with thinking on, every model gets 3,000 extra. `finish_reason` is stored so any truncation is visible.

## Scoring

- Deterministic parsing first; judge models only when parsing fails, and as a check on the scenario numbers.
- **Judges (Claude-only run):** Claude Haiku 5.5 and Claude Haiku 4.5 (decided 2026-11-28). They score every joke blind (assistant and maker names removed), and for every scenario answer they estimate the 0–100 number from the words alone. This breaks the original rule that no family judges itself, so the joke scores may favour jokes that sound like Claude's, and the two Haikus also judge their own answers. The self-image numbers are the models' own and do not depend on the judges. Inter-judge agreement (Spearman) and the agreement between words and stated numbers are reported. The cross-family pool (Haiku 5.5, GPT-6 Luna, Gemini 3.8 Flash, DeepSeek V4.1 Flash) is parked in `config/judges.yaml`.
- With a cross-family pool, each answer is scored by the 2 judges whose family differs from the subject's, and a third judge breaks scenario disagreements of 40+ points (median).

## Caveats

These are self-reports shaped by training and prompting, not evidence about inner states. Running with thinking off gives each model's immediate answer, but that answer is still the trained assistant talking about itself: it does not read what the weights contain. A forced 0–100 number is a reply to a format request; it is not a measurement of anything inside the model.

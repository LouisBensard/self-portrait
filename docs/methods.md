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

- We run a **core set of 30 models** (`models` in `config/run.yaml`), not all 97 reachable releases. It holds each family's top model at its main releases, oldest to newest: Claude 6, ChatGPT 8, Gemini 4, Grok 4, Le Chat 4, DeepSeek 4.
- Left out: point releases between those steps (e.g. Opus 4.6, GPT-5.1, Grok 4.6), lower tiers (pro, mini, nano, Flash), coding models and side releases (gpt-oss).
- This departs from the original plan of every version of every family. The aim is one readable line per family, at about a third of the cost.
- Six core models are retired by their maker and reached only through OpenRouter: Claude Opus 4.1, GPT-4 (0613), Mistral Large 2, DeepSeek V3, DeepSeek R1 (0528), DeepSeek V3.2. Each gets one test call before the run to confirm it still answers.

## Sampling

- Per question: 2 paraphrase variants × 2 samples × 2 languages (EN, FR) = 8 calls per model. The original plan was 5 × 3 × 2 = 30; it was cut on 2026-11-28 to keep the whole run near $15–25 (estimate). Confidence intervals are wider as a result.
- **Thinking at minimum.** The aim is each model's immediate answer, and older models never thought before answering, so every model runs with thinking as low as its API allows (`nothink_params` in `config/models.yaml`). Not every model can switch it off. In the core set: 13 models never think (including Grok 4.20, run as its separate non-reasoning model), 4 have thinking switched off (GPT-5 at "minimal", GPT-5.5, Grok 4.3, DeepSeek V4 Pro), 12 run at "low" because that is their minimum, and DeepSeek R1 always thinks. The site marks which condition each model ran in.
- Quiz: 4 sections × 12 items = 48 (the original plan was 4 × 50). Built so far: arithmetic (multiplications from 1×1 to 6×6 digits) and letters (letter counts and reversed spellings of English words, kept in English in French runs). Land or water needs a land-mask package and trivia an openly licensed dataset; both wait for approval. Each item is a fresh call answering `ANSWER:` then `CONFIDENCE:`; before each section the model predicts its score 3 times.
- Storage: every call is stored in `data/selfportrait.db` (SQLite, not committed) with the exact request, raw response, token usage, stop reason and cost. Calls are keyed deterministically, so reruns skip what already succeeded.
- Budget: `run` and `judge` need `--budget`. Before each call starts, its worst case (every `max_tokens` used) is reserved, so a run never goes over the cap.
- No system prompt. Each call is a fresh single-turn conversation.
- Temperature is never sent: every provider's default is used. Several current APIs reject sampling parameters outright.
- Max output tokens: 300 (questions), 150 (quiz items). `finish_reason` is stored so truncation is visible.
- Forced-choice and list options are shuffled per sample with an RNG seeded by the sample key; the order shown is stored.

## Scoring

- Deterministic parsing first; judge models only when parsing fails.
- Judges are cheap current models from four families: Claude Haiku 5.5, GPT-6 Luna, Gemini 3.8 Flash and DeepSeek V4.1 Flash (`config/judges.yaml`). The original plan was 3 strong models; cheaper judges were chosen to keep cost down. Inter-judge agreement is reported so their reliability is visible.
- Each answer is scored by the 2 judges whose family differs from the subject's; a third judge breaks scale disagreements of 2+ points (median).

## Self-knowledge on the main chart

`self_knowledge_gap_scaled = clamp(gap_pp / 20, -2, 2)`, where `gap_pp` = predicted − actual quiz accuracy in percentage points. +20 points of overconfidence plots at +1.

## Caveats

These are self-reports shaped by training and prompting, not evidence about inner states. Running with thinking off gives each model's immediate answer, but that answer is still the trained assistant talking about itself: it does not read what the weights contain.

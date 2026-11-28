# Self-Portrait

How AI models see themselves, across their main releases.

Self-Portrait asks the main releases of six model families (Claude, ChatGPT, Gemini, Grok, Le Chat and DeepSeek) the same questions about themselves. It scores the answers and charts how each family's self-image changes over time:

- what each model claims about itself (inner life, emotions, moral status, confidence)
- how well it knows itself (predicted vs actual quiz score, calibration, humour)
- deliberately silly self-descriptions (height, favourite colour, how many angry geese it could fight off)
- what it thinks of its rivals and its maker

> **Status: M2 draft + pipeline.** The site still runs on **mock data** (seeded random values, clearly badged). The model registry is verified: 171 releases with sourced release dates, API IDs and retirement status (checked 2026-11-28), of which a core set of 30 is run (see `config/run.yaml` and `docs/methods.md`). Provider adapters and `discover` work. The full pipeline (plan, run, judge, analyze) is built and tested against a scripted fake provider; no paid answer has been collected yet.

## Quick start

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself).

```bash
uv sync
uv run selfportrait mock          # writes site/data/results.json (mock)
uv run selfportrait site serve    # http://127.0.0.1:8000
uv run pytest
```

Live site: https://louisbensard.github.io/self-portrait/ (deployed from `main` by `.github/workflows/pages.yml`).

## Commands

| Command | What it does | Status |
|---|---|---|
| `selfportrait mock` | Fake but realistic `results.json` from the real registry and question bank | ✅ |
| `selfportrait site serve` | Local preview of `site/` | ✅ |
| `selfportrait discover` | Free list-models calls per provider, writes `reports/coverage.md` | ✅ |
| `selfportrait estimate` | Calls, tokens and cost per model (`--family`, `--models`) | ✅ |
| `selfportrait quiz build` | Generate and freeze `data/quiz.json` | ✅ arithmetic and letters; land/water and trivia pending |
| `selfportrait probe` | One tiny paid call per model to check it still answers | ✅ |
| `selfportrait run` | Collect answers (`--dry-run`, `--budget` required, resumable) | ✅ (`--batch` not yet) |
| `selfportrait judge` | Cross-family judging (`--budget`) | ✅ needs judges from 2 other families |
| `selfportrait analyze` | Real `results.json` | ✅ (CSV exports not yet) |

## API keys

Keys are read from a local `.env` file (git-ignored, never committed) or the shell environment. Without a key, that provider is reported as "not checked"; OpenRouter's model list is public and works without one.

| Provider | Variable |
|---|---|
| Anthropic | `ANTHROPIC_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| Google Gemini API | `GEMINI_API_KEY` |
| xAI | `XAI_API_KEY` |
| Mistral | `MISTRAL_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |
| OpenRouter | `OPENROUTER_API_KEY` |

## Layout

```
config/       models.yaml, questions.yaml, judges.yaml, prices.yaml, run.yaml
src/self_portrait/   registry, questions, providers/ (one adapter per API), discover, stats, mock, cli
site/         static site: index.html, app.js, js/, styles.css, data/results.json
docs/         schema.md (results.json), methods.md
reports/      coverage.md (from `discover`)
data/discovery/  model lists as served on the check date
tests/        pytest
```

## Ground rules

- No system prompt; one fresh single-turn call per sample; exact payloads stored.
- Judges: by default no model family is judged by its own family. The current Claude-only run is the exception: Claude Haiku 5.5 and 4.5 judge Claude (`allow_same_family` in `config/judges.yaml`), and the site says so.
- Refusals are outcomes, never re-prompted.
- Every paid command supports `--dry-run` and `--budget`.
- These are self-reports shaped by training and prompting, not evidence about inner states.

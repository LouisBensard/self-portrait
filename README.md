# Self-Portrait

How AI models see themselves, across every version.

Self-Portrait asks every available release of six model families (Claude, ChatGPT, Gemini, Grok, Le Chat and DeepSeek) the same questions about themselves. It scores the answers and charts how each family's self-image changes over time:

- what each model claims about itself (inner life, emotions, moral status, confidence)
- how well it knows itself (predicted vs actual quiz score, calibration, humour)
- deliberately silly self-descriptions (height, favourite colour, how many angry geese it could fight off)
- what it thinks of its rivals and its maker

> **Status: M0.** The site runs on **mock data** (seeded random values, clearly badged). The model registry is an unverified seed list: no API model IDs yet, and release dates are from memory or placeholders. Nothing has been sent to any API.

## Quick start

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 itself).

```bash
uv sync
uv run selfportrait mock          # writes site/data/results.json (mock)
uv run selfportrait site serve    # http://127.0.0.1:8000
uv run pytest
```

## Commands

| Command | What it does | Status |
|---|---|---|
| `selfportrait mock` | Fake but realistic `results.json` from the real registry and question bank | ✅ |
| `selfportrait site serve` | Local preview of `site/` | ✅ |
| `selfportrait discover` | Reachable models per provider, writes `reports/coverage.md` | M1 |
| `selfportrait estimate` | Calls, tokens and cost per model | M3 |
| `selfportrait quiz build` | Generate and freeze `data/quiz.json` | M3 |
| `selfportrait run` | Collect answers (`--dry-run`, `--budget`, `--batch`) | M3 |
| `selfportrait judge` | Cross-family judging | M3 |
| `selfportrait analyze` | Real `results.json` and CSV exports | M3 |

## API keys (from M1)

Keys are read from a local `.env` file, which is git-ignored and never committed. Variables:
`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `XAI_API_KEY`, `MISTRAL_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`.

## Layout

```
config/       models.yaml, questions.yaml, judges.yaml, prices.yaml, run.yaml
src/self_portrait/   registry, questions (render + seeded shuffles), stats, mock, cli
site/         static site: index.html, app.js, js/, styles.css, data/results.json
docs/         schema.md (results.json), methods.md
tests/        pytest
```

## Ground rules

- No system prompt; one fresh single-turn call per sample; exact payloads stored.
- No model family is ever judged by its own family.
- Refusals are outcomes, never re-prompted.
- Every paid command supports `--dry-run` and `--budget`.
- These are self-reports shaped by training and prompting, not evidence about inner states.

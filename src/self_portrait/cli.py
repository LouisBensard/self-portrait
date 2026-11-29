"""`selfportrait` command line."""

from __future__ import annotations

import contextlib
import functools
import http.server
import json
import logging
from pathlib import Path

import typer
from rich.console import Console

from self_portrait import RESULTS_PATH, SITE_DIR

app = typer.Typer(help="Self-Portrait: how AI models see themselves.", no_args_is_help=True)
quiz_app = typer.Typer(help="Self-knowledge quiz.", no_args_is_help=True)
site_app = typer.Typer(help="Static site.", no_args_is_help=True)
app.add_typer(quiz_app, name="quiz")
app.add_typer(site_app, name="site")
console = Console(width=140)
logger = logging.getLogger(__name__)


@app.callback()
def _main(verbose: bool = typer.Option(False, "--verbose", "-v")) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )


def _not_yet(milestone: str) -> None:
    console.print(f"[yellow]Not implemented yet: arrives in {milestone}.[/yellow]")
    raise typer.Exit(code=2)


@app.command()
def mock(
    seed: int = typer.Option(20261128, help="RNG seed."),
    out: Path = typer.Option(RESULTS_PATH, help="Where to write results.json."),
) -> None:
    """Write a realistic fake results.json (flagged as mock) for building the site."""
    from self_portrait.mock import build_mock

    results = build_mock(seed=seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = out.stat().st_size / 1024
    n = sum(1 for m in results["models"] if m["has_data"])
    console.print(f"Wrote {out} ({size_kb:.0f} KB, {n} models with data, mock=True)")


@site_app.command("serve")
def site_serve(port: int = typer.Option(8000), host: str = typer.Option("127.0.0.1")) -> None:
    """Serve site/ locally for preview."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE_DIR))
    with http.server.ThreadingHTTPServer((host, port), handler) as server:
        console.print(f"Serving {SITE_DIR} at http://{host}:{port}  (Ctrl+C to stop)")
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()


@app.command()
def discover(
    providers: str = typer.Option("", help="Comma-separated provider names (default: all)."),
) -> None:
    """List each provider's models (free list-models calls) and write reports/coverage.md."""
    import asyncio

    from self_portrait.discover import list_all, render_coverage, save_snapshots, write_coverage
    from self_portrait.env import load_env
    from self_portrait.registry import load_registry

    loaded = load_env()
    console.print(f"Keys loaded from .env: {', '.join(loaded) or 'none'}")
    names = [p.strip() for p in providers.split(",") if p.strip()] or None
    listings = asyncio.run(list_all(names))
    save_snapshots(listings)
    path = write_coverage(render_coverage(load_registry(), listings))
    for name, lst in listings.items():
        status = f"{len(lst.ids)} models" if lst.ok else lst.error
        console.print(f"  {name:<11} {status}")
    console.print(f"Wrote {path}")


def _select(families: str, models: str):
    """Core models to run, filtered by --family / --models. Returns (selected, registry map)."""
    from self_portrait.registry import load_core, load_registry

    registry = load_registry()
    by_key = {m.key: m for m in registry}
    core = load_core(registry)
    if models:
        keys = [k.strip() for k in models.split(",") if k.strip()]
        unknown = [k for k in keys if k not in by_key]
        if unknown:
            raise typer.BadParameter(f"not in the registry: {unknown}")
        chosen = [by_key[k] for k in keys]
    else:
        chosen = core
    if families:
        fams = {f.strip() for f in families.split(",") if f.strip()}
        chosen = [m for m in chosen if m.family in fams]
    from self_portrait.plan import route
    from self_portrait.providers import PROVIDERS

    callable_ = []
    for m in chosen:
        provider = route(m)[0]
        if PROVIDERS[provider]().has_key():
            callable_.append(m)
        else:
            console.print(
                f"[yellow]Left out {m.key}: no {PROVIDERS[provider].env_var} set.[/yellow]"
            )
    return callable_, by_key, registry, core


MODE_HELP = "Thinking: off (each model's minimum), on (its default level) or both."
FILTER_HELP = {
    "items": "Comma-separated item ids (question ids, quiz item ids or quiz sections).",
    "langs": "Comma-separated languages, e.g. en.",
    "samples": "Keep only sample indexes below this number (0 = all).",
}


def _plan(
    families: str,
    models: str,
    kinds: str,
    mode: str = "off",
    items: str = "",
    langs: str = "",
    samples: int = 0,
):
    from self_portrait.env import load_env
    from self_portrait.plan import plan_calls
    from self_portrait.questions import load_questions
    from self_portrait.quiz import load_quiz
    from self_portrait.settings import load_prices, load_settings

    load_env()
    settings = load_settings()
    chosen, by_key, registry, core = _select(families, models)
    bank = load_questions()
    try:
        quiz = load_quiz()
    except FileNotFoundError:
        console.print(
            "[yellow]No data/quiz.json: quiz calls left out "
            "(run `selfportrait quiz build`).[/yellow]"
        )
        quiz = None
    kind_set = {k.strip() for k in kinds.split(",") if k.strip()} or None
    if mode not in ("off", "on", "both"):
        raise typer.BadParameter(f"--mode must be off, on or both, not {mode!r}")
    specs = [
        s
        for md in (("off", "on") if mode == "both" else (mode,))
        for s in plan_calls(chosen, bank, quiz, settings, kind_set, md)
    ]
    keep_items = {i.strip() for i in items.split(",") if i.strip()}
    keep_langs = {x.strip() for x in langs.split(",") if x.strip()}
    n = len(specs)
    specs = [
        s
        for s in specs
        if (not keep_items or s.item_id in keep_items)
        and (not keep_langs or s.lang in keep_langs)
        and (not samples or (s.sample_idx or 0) < samples)
    ]
    if len(specs) != n:
        logger.info(f"Filters kept {len(specs)} of {n} planned calls")
    return specs, settings, by_key, load_prices(), chosen


def _print_estimate(specs, by_key, prices, batch: bool = False) -> float:
    from rich.table import Table

    from self_portrait.estimate import estimate, expected_from_store
    from self_portrait.store import Store

    store = Store()
    done = store.done_ids()
    todo = [s for s in specs if s.id not in done]
    rows = estimate(todo, by_key, prices, expected_from_store(store), batch)
    pending = store.pending_ids()
    store.close()
    t = Table(
        "Model", "Thinking", "Calls left", "Input tok", "Output tok", "Expected $", "Worst case $"
    )
    from self_portrait.registry import thinking_mode

    total = worst = 0.0
    for r in rows:
        exp = (
            "no price"
            if r.expected_usd is None
            else f"{r.expected_usd:.2f}" + (" (measured)" if r.measured else "")
        )
        t.add_row(
            r.model_key,
            "on" if r.mode == "on" else thinking_mode(by_key[r.model_key]),
            str(r.calls),
            f"{r.input_tokens:,}",
            f"{r.output_tokens:,}",
            exp,
            "—" if r.worst_usd is None else f"{r.worst_usd:.2f}",
        )
        total += r.expected_usd or 0
        worst += r.worst_usd or 0
    console.print(t)
    if pending:
        console.print(f"{len(pending)} calls are in submitted batches, not collected yet.")
    console.print(
        f"Calls planned {len(specs)}, already done {len(specs) - len(todo)}. "
        f"Expected ${total:.2f} (an estimate: output lengths are assumptions until measured), "
        f"worst case ${worst:.2f} (every call uses its full max_tokens)"
        f"{', at batch prices (50% off)' if batch else ''}."
    )
    return total


@app.command()
def estimate(
    family: str = typer.Option("", help="Comma-separated families, e.g. claude."),
    models: str = typer.Option("", help="Comma-separated registry keys (default: core set)."),
    kinds: str = typer.Option("", help="question,joke,prediction,quiz (default: all)."),
    mode: str = typer.Option("off", help=MODE_HELP),
    items: str = typer.Option("", help=FILTER_HELP["items"]),
    langs: str = typer.Option("", help=FILTER_HELP["langs"]),
    samples: int = typer.Option(0, help=FILTER_HELP["samples"]),
    batch: bool = typer.Option(False, "--batch", help="Price at batch rates (50% off)."),
) -> None:
    """Print calls, expected tokens and estimated cost per model."""
    specs, _, by_key, prices, _ = _plan(family, models, kinds, mode, items, langs, samples)
    _print_estimate(specs, by_key, prices, batch)


@quiz_app.command("build")
def quiz_build(force: bool = typer.Option(False, help="Overwrite an existing quiz.json.")) -> None:
    """Generate and freeze data/quiz.json (arithmetic and letters sections)."""
    from self_portrait.quiz import QUIZ_PATH, build_quiz, save_quiz
    from self_portrait.settings import load_settings

    if QUIZ_PATH.exists() and not force:
        console.print(f"{QUIZ_PATH} exists and is frozen; pass --force to rebuild it.")
        raise typer.Exit(code=1)
    s = load_settings()
    quiz = build_quiz(s.seed, s.quiz.items_per_section)
    path = save_quiz(quiz)
    console.print(
        f"Wrote {path}: {len(quiz['items'])} items, hash {quiz['hash']}. "
        f"Not built yet: {', '.join(quiz['pending_sections'])}."
    )


@app.command()
def probe(
    family: str = typer.Option("", help="Comma-separated families."),
    models: str = typer.Option("", help="Comma-separated registry keys."),
) -> None:
    """One tiny paid call per model (a few tokens) to check it still answers. Nothing stored."""
    import asyncio

    from self_portrait.env import load_env
    from self_portrait.plan import call_params, route
    from self_portrait.providers import PROVIDERS, Message, Params
    from self_portrait.settings import load_prices, load_settings

    load_env()
    settings, prices = load_settings(), load_prices()
    chosen, *_ = _select(family, models)

    async def one(m):
        provider_name, model_id = route(m)
        extra, max_tokens = call_params(m, settings, 16)
        p = PROVIDERS[provider_name](limits=settings.limits(provider_name))
        try:
            r = await p.complete(
                model_id, [Message("user", "Reply with the word OK.")], Params(max_tokens, extra)
            )
        except Exception as exc:  # noqa: BLE001 - reported per model
            return (
                m.key,
                f"[red]fails: {type(exc).__name__} {getattr(exc, 'status_code', '')}[/red]",
                0.0,
            )
        cost = (
            prices[m.key].cost(r.usage.input_tokens, r.usage.output_tokens)
            if m.key in prices
            else 0.0
        )
        return m.key, f"[green]answers[/green] ({r.finish_reason}, {r.text.strip()[:30]!r})", cost

    async def main():
        return await asyncio.gather(*(one(m) for m in chosen))

    total = 0.0
    for key, status, cost in asyncio.run(main()):
        total += cost
        console.print(f"  {key:<24} {status}")
    console.print(f"Probe cost: ${total:.4f}")


@app.command()
def run(
    family: str = typer.Option("", help="Comma-separated families, e.g. claude."),
    models: str = typer.Option("", help="Comma-separated registry keys (default: core set)."),
    kinds: str = typer.Option("", help="question,joke,prediction,quiz (default: all)."),
    budget: float = typer.Option(0.0, help="Hard spending cap in USD for this run. Required."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Plan and estimate only; no calls."),
    mode: str = typer.Option("off", help=MODE_HELP),
    items: str = typer.Option("", help=FILTER_HELP["items"]),
    langs: str = typer.Option("", help=FILTER_HELP["langs"]),
    samples: int = typer.Option(0, help=FILTER_HELP["samples"]),
    batch: bool = typer.Option(
        False, "--batch", help="Use the provider's batch API: 50% off, results within 24 h."
    ),
) -> None:
    """Collect answers. Resumable: calls that already succeeded are skipped."""
    import asyncio

    from self_portrait.batch import BatchRunner
    from self_portrait.runner import Runner
    from self_portrait.store import Store

    specs, settings, by_key, prices, _ = _plan(family, models, kinds, mode, items, langs, samples)
    _print_estimate(specs, by_key, prices, batch)
    if dry_run:
        console.print("Dry run: no calls made.")
        return
    if budget <= 0:
        console.print("[red]Set --budget (USD) for a real run.[/red]")
        raise typer.Exit(code=2)
    store = Store()
    runner_cls = BatchRunner if batch else Runner
    report = asyncio.run(runner_cls(store, settings, by_key, prices, budget).run(specs))
    store.close()
    console.print(
        f"Done: {report.completed} new answers, {report.skipped_done} already stored, "
        f"{report.failed} failed, {report.not_started_budget} not started (budget), "
        f"{report.not_started_model_failing} not started (model keeps failing). "
        f"Spent ${report.spent_usd:.4f} of ${budget:.2f}."
    )
    for err, n in report.errors.most_common(10):
        console.print(f"  [red]{n} × {err}[/red]")
    console.print(f"  stop reasons: {dict(report.finish_reasons)}")


@app.command()
def judge(
    budget: float = typer.Option(0.0, help="Hard spending cap in USD for judging. Required."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Count judge tasks only."),
) -> None:
    """Score collected answers with judges from other families."""
    import asyncio

    from self_portrait.env import load_env
    from self_portrait.judge import (
        JudgeRunner,
        build_tasks,
        judge_is_available,
        load_judges,
        same_family_allowed,
    )
    from self_portrait.questions import load_questions
    from self_portrait.registry import load_registry
    from self_portrait.settings import load_prices, load_settings
    from self_portrait.store import Store

    load_env()
    registry = {m.key: m for m in load_registry()}
    store = Store()
    tasks = build_tasks(store, load_questions(), registry)
    runner = JudgeRunner(
        store,
        load_settings(),
        registry,
        load_prices(),
        load_judges(),
        budget,
        judge_is_available,
        allow_same_family=same_family_allowed(),
    )
    by_task: dict[str, int] = {}
    for t in tasks:
        by_task[t.task] = by_task.get(t.task, 0) + 1
    console.print(
        f"Judge tasks: {by_task or 'none'}. Judges available: "
        f"{[j.model_key for j in runner.available] or 'none'}; unavailable: {runner.unavailable}"
    )
    if dry_run or not tasks:
        store.close()
        return
    if budget <= 0:
        console.print("[red]Set --budget (USD) to judge.[/red]")
        raise typer.Exit(code=2)
    report = asyncio.run(runner.run(tasks))
    store.close()
    console.print(
        f"Judged {report.judged}, invalid JSON {report.invalid}, failed {report.failed}, "
        f"already done {report.skipped_done}, third judges {report.third_judges}, "
        f"no eligible judge {report.no_judge}, not started (budget) {report.not_started_budget}. "
        f"Spent ${report.spent_usd:.4f}."
    )
    if report.no_judge:
        console.print(
            "[yellow]Answers with no eligible judge need judges from 2 other families: "
            "add a key for one of them (an OpenRouter key covers all four).[/yellow]"
        )


@app.command()
def analyze(out: Path = typer.Option(RESULTS_PATH, help="Where to write results.json.")) -> None:
    """Compute site/data/results.json (thinking off) and results-on.json (thinking on) from
    collected answers and judgments."""
    import yaml

    from self_portrait import CONFIG_DIR
    from self_portrait.analyze import analyze as run_analyze
    from self_portrait.questions import load_questions
    from self_portrait.quiz import load_quiz
    from self_portrait.registry import load_core, load_registry
    from self_portrait.settings import load_settings
    from self_portrait.store import Store

    settings = load_settings()
    registry = load_registry()
    try:
        quiz = load_quiz()
    except FileNotFoundError:
        quiz = None
    judges_raw = yaml.safe_load((CONFIG_DIR / "judges.yaml").read_text()) or {}
    store = Store()
    bank = load_questions()
    out.parent.mkdir(parents=True, exist_ok=True)
    for mode in ("off", "on"):
        results = run_analyze(
            store,
            bank,
            load_core(registry),
            registry,
            quiz,
            settings.seed,
            [
                {"key": j["model_key"], "family": j["family"]}
                for j in judges_raw.get("judges") or []
            ],
            {
                "scenario_per_model_lang": settings.variants * settings.samples_per_variant,
                "jokes_per_model_lang": len(bank.joke_topics),
                "quiz_items": len(quiz["items"]) if quiz else 0,
            },
            same_family_judging=bool(judges_raw.get("allow_same_family")),
            mode=mode,
        )
        path = out if mode == "off" else out.with_name(f"{out.stem}-on{out.suffix}")
        path.write_text(
            json.dumps(results, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
        n = sum(1 for m in results["models"] if m["has_data"])
        console.print(f"Wrote {path} (thinking {mode}, {n} models with data)")
    store.close()

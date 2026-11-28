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
console = Console()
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


@app.command()
def estimate() -> None:
    """Print calls, expected tokens and estimated cost per model."""
    _not_yet("M3")


@quiz_app.command("build")
def quiz_build() -> None:
    """Generate and freeze data/quiz.json."""
    _not_yet("M3")


@app.command()
def run() -> None:
    """Collect answers (supports --dry-run and --budget once implemented)."""
    _not_yet("M3")


@app.command()
def judge() -> None:
    """Score collected answers with cross-family judges."""
    _not_yet("M3")


@app.command()
def analyze() -> None:
    """Compute site/data/results.json and CSV exports from collected data."""
    _not_yet("M3")

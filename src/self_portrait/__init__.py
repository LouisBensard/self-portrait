"""Self-Portrait: how AI models see themselves, across every version."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
SITE_DIR = ROOT / "site"
RESULTS_PATH = SITE_DIR / "data" / "results.json"

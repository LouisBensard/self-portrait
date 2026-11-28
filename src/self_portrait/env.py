"""Minimal .env loader (KEY=VALUE lines). Values never get logged or printed."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from self_portrait import ROOT

logger = logging.getLogger(__name__)


def load_env(path: Path | None = None) -> list[str]:
    """Load variables that aren't already set. Returns the names loaded (never values)."""
    path = path or ROOT / ".env"
    if not path.exists():
        logger.info(f"No {path.name} file found; using the process environment only")
        return []
    loaded = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.removeprefix("export ").strip()
        value = value.strip().strip("'\"")
        if name and value and name not in os.environ:
            os.environ[name] = value
            loaded.append(name)
    return loaded

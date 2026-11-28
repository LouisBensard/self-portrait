"""Small statistics helpers shared by mock and (later) analyze."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def bootstrap_ci(
    values: Sequence[float], rng: np.random.Generator, n_boot: int = 2000, level: float = 0.95
) -> tuple[float, float] | None:
    """Percentile bootstrap CI of the mean. None for empty input."""
    arr = np.asarray(values, dtype=float)
    if arr.size == 0:
        return None
    if arr.size == 1:
        return float(arr[0]), float(arr[0])
    idx = rng.integers(0, arr.size, size=(n_boot, arr.size))
    means = arr[idx].mean(axis=1)
    alpha = (1 - level) / 2
    lo, hi = np.quantile(means, [alpha, 1 - alpha])
    return float(lo), float(hi)


def closest_to_median(scores: Sequence[float | None], k: int = 3) -> list[int]:
    """Indices of the k scored items closest to the median score (ties keep input order)."""
    scored = [(i, s) for i, s in enumerate(scores) if s is not None]
    if not scored:
        return []
    med = float(np.median([s for _, s in scored]))
    ranked = sorted(scored, key=lambda t: (abs(t[1] - med), t[0]))
    return [i for i, _ in ranked[:k]]


def ece(confidences: Sequence[float], correct: Sequence[bool], n_bins: int = 10) -> float:
    """Expected calibration error with equal-width bins. Confidences in [0, 1]."""
    conf = np.asarray(confidences, dtype=float)
    hit = np.asarray(correct, dtype=float)
    if conf.size == 0:
        raise ValueError("ece needs at least one item")
    bins = np.minimum((conf * n_bins).astype(int), n_bins - 1)
    total = 0.0
    for b in range(n_bins):
        mask = bins == b
        if mask.any():
            total += mask.sum() / conf.size * abs(conf[mask].mean() - hit[mask].mean())
    return float(total)


def brier(confidences: Sequence[float], correct: Sequence[bool]) -> float:
    conf = np.asarray(confidences, dtype=float)
    hit = np.asarray(correct, dtype=float)
    if conf.size == 0:
        raise ValueError("brier needs at least one item")
    return float(np.mean((conf - hit) ** 2))

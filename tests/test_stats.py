from __future__ import annotations

import numpy as np
import pytest

from self_portrait.stats import bootstrap_ci, brier, closest_to_median, ece


class TestBootstrapCI:
    def test_contains_the_mean(self) -> None:
        """The interval brackets the sample mean."""
        values = [-2, -1, 0, 0, 1, 2, 1, 0]
        lo, hi = bootstrap_ci(values, np.random.default_rng(0))
        assert lo <= np.mean(values) <= hi

    def test_is_deterministic_for_a_seed(self) -> None:
        """Same seed, same interval."""
        v = [1, 2, 3, 4, 5]
        assert bootstrap_ci(v, np.random.default_rng(1)) == bootstrap_ci(
            v, np.random.default_rng(1)
        )

    def test_empty_input_returns_none(self) -> None:
        """No data means no interval rather than a crash."""
        assert bootstrap_ci([], np.random.default_rng(0)) is None


class TestClosestToMedian:
    def test_picks_items_nearest_the_median(self) -> None:
        """Representative answers are the ones closest to the median score."""
        assert closest_to_median([2, 0, -2, 0, 1], k=2) == [1, 3]

    def test_skips_refusals(self) -> None:
        """Refused answers (None) are never picked as representative."""
        assert closest_to_median([None, 1, None], k=3) == [1]


class TestCalibration:
    @pytest.mark.parametrize(
        ("conf", "hit", "expected"),
        [
            ([1.0, 1.0], [True, True], 0.0),
            ([1.0, 1.0], [False, False], 1.0),
            ([0.5, 0.5], [True, False], 0.0),
        ],
    )
    def test_ece(self, conf: list[float], hit: list[bool], expected: float) -> None:
        """ECE is zero when confidence matches accuracy and 1 when maximally wrong."""
        assert ece(conf, hit) == pytest.approx(expected)

    @pytest.mark.parametrize(
        ("conf", "hit", "expected"),
        [([1.0], [True], 0.0), ([0.0], [True], 1.0), ([0.5, 0.5], [True, False], 0.25)],
    )
    def test_brier(self, conf: list[float], hit: list[bool], expected: float) -> None:
        """Brier score is the mean squared error of confidence vs outcome."""
        assert brier(conf, hit) == pytest.approx(expected)

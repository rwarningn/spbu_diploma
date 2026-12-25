from datetime import date

import pytest

from iv_research.spread import compare, interpolate


def test_interpolation_uses_distances_and_requires_neighbors():
    points = [(0.9, 0.30, 0.01), (1.05, 0.15, 0.01)]
    assert interpolate(points, 1.0) == pytest.approx(0.20)
    assert interpolate(points, 0.85) is None
    assert interpolate(points, 1.1) is None


def test_filter_changes_coverage_but_errors_share_the_same_targets():
    day, expiry = date(2009, 1, 2), date(2009, 2, 1)
    points = [(0.90, 0.30, 0.01), (0.95, 0.21, 0.15), (1.0, 0.20, 0.30), (1.05, 0.15, 0.01)]
    result = compare(
        {
            ("SPY", day, expiry, "call"): points,
            ("SPY", day, expiry, "put"): points[:-1] + [(1.05, 0.15, 0.09)],
        }
    )
    assert result["hidden"] == 2
    assert result["common"] == 1
    assert [row["covered"] for row in result["results"]] == [2, 2, 2, 1]
    assert [row["mae_pp"] for row in result["results"]] == pytest.approx([2, 2, 0, 0])


def test_no_common_support_has_no_score():
    assert all(row["mae_pp"] is None for row in compare({})["results"])

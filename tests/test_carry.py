import json

import pandas as pd
import pytest

from shotledger import figures
from shotledger.stats import CARRY_BAND_MIN_SHOTS, carry_summary, club_stats


def carry_frame(values, *, club="7 Iron", extra_rows=0):
    rows = [{"club": club, "session_date": "2026-12-01", "carry_yd": value,
             "carry_side_yd": None} for value in values]
    rows += [{"club": club, "session_date": "2026-12-01", "carry_yd": None,
              "carry_side_yd": None} for _ in range(extra_rows)]
    return pd.DataFrame(rows)


@pytest.mark.parametrize("n,typical,band", [
    (0, False, False),
    (1, False, False),
    (4, False, False),
    (5, True, False),
    (19, True, False),
    (20, True, True),
])
def test_carry_summary_sample_thresholds(n, typical, band):
    row = carry_summary(carry_frame(range(1, n + 1))).iloc[0] if n else None
    if n == 0:
        assert carry_summary(carry_frame([])).empty
        return
    assert row.carry_shots == n
    assert bool(row.show_typical) is typical
    assert bool(row.show_band) is band
    assert row.show_band == (n >= CARRY_BAND_MIN_SHOTS)


def test_carry_summary_uses_finite_values_and_pinned_quantiles():
    row = carry_summary(carry_frame(range(1, 21), extra_rows=2)).iloc[0]
    assert row.carry_shots == 20
    assert row.shortest == 1
    assert row.longest == 20
    assert row.typical_carry == pytest.approx(10.5)
    assert row.carry_p20 == pytest.approx(4.8)
    assert row.carry_p80 == pytest.approx(16.2)
    assert row.carries == [float(value) for value in range(1, 21)]

    stats = club_stats(carry_frame([1.0, float("inf"), float("nan")])).iloc[0]
    assert stats.shots == 3
    assert stats.carry_shots == 1
    assert stats.shortest == stats.longest == stats.middle_60 == 1
    assert pd.isna(stats.carry_p20) and pd.isna(stats.carry_p80)


def test_carry_summary_preserves_ties_and_bag_order():
    shots = pd.concat([
        carry_frame([100, 100, 100, 100, 100], club="PW"),
        carry_frame([150, 150, 150, 150, 150], club="7 Iron"),
    ], ignore_index=True)
    rows = carry_summary(shots)
    assert rows.club.tolist() == ["7 Iron", "PW"]
    assert rows.iloc[0].carries == [150.0] * 5
    assert rows.iloc[0].shortest == rows.iloc[0].longest == 150


def test_distance_lanes_show_every_dot_and_small_sample_summary():
    fig = figures.distance_box(carry_frame([100, 102, 104, 106], extra_rows=1))
    dots = next(trace for trace in fig["data"] if trace.get("mode") == "markers")
    assert dots["x"] == [100, 102, 104, 106]
    assert len(dots["x"]) == len(dots["y"]) == 4
    assert not any(trace["name"].endswith("p20–p80") for trace in fig["data"])
    assert not any(trace["name"].endswith("Typical carry") for trace in fig["data"])
    assert fig["layout"]["yaxis"]["ticktext"] == ["7 Iron (4)"]
    assert any(annotation["text"] == "short 100.0" for annotation in fig["layout"]["annotations"])
    assert any(annotation["text"] == "long 106.0" for annotation in fig["layout"]["annotations"])
    assert all(annotation["font"]["size"] >= 13 for annotation in fig["layout"]["annotations"]
               if annotation["text"].startswith(("short ", "long ")))
    range_line = next(trace for trace in fig["data"] if trace["name"].endswith("observed range"))
    assert range_line["line"]["width"] >= 5
    assert range_line["y"][0] == range_line["y"][1]
    json.dumps(fig, allow_nan=False)


def test_distance_lanes_show_typical_and_band_at_twenty():
    fig = figures.distance_box(carry_frame(range(1, 21)))
    names = [trace["name"] for trace in fig["data"]]
    assert "7 Iron Typical carry" in names
    assert "7 Iron p20–p80" in names
    band = next(trace for trace in fig["data"] if trace["name"] == "7 Iron p20–p80")
    assert band["x"][:2] == [4.8, 16.2]
    typical = next(trace for trace in fig["data"] if trace["name"] == "7 Iron Typical carry")
    assert typical["x"] == [10.5, 10.5]
    assert typical["line"]["width"] >= 6
    assert typical["marker"]["size"] >= 18
    assert "Typical 10.5" in [a["text"] for a in fig["layout"]["annotations"]]
    assert next(a for a in fig["layout"]["annotations"]
                if a["text"] == "Typical 10.5")["font"]["size"] >= 13
    json.dumps(fig, allow_nan=False)


def test_chart_and_table_use_the_same_rounded_summary():
    shots = carry_frame(range(1, 21))
    summary = carry_summary(shots).iloc[0]
    table = club_stats(shots).iloc[0]
    fig = figures.distance_box(shots)
    dots = next(trace for trace in fig["data"] if trace.get("mode") == "markers")
    band = next(trace for trace in fig["data"] if trace["name"].endswith("p20–p80"))
    assert dots["x"] == summary.carries
    assert band["x"][:2] == [summary.carry_p20, summary.carry_p80]
    assert table.carry_p20 == summary.carry_p20
    assert table.carry_p80 == summary.carry_p80
    assert table.middle_60 == summary.typical_carry


def test_distance_lanes_ignore_nonfinite_carries_but_keep_row_count_in_stats():
    shots = carry_frame([100, None, float("inf"), 110], extra_rows=1)
    fig = figures.distance_box(shots)
    dots = next(trace for trace in fig["data"] if trace.get("mode") == "markers")
    assert dots["x"] == [100, 110]
    assert fig["layout"]["yaxis"]["ticktext"] == ["7 Iron (2)"]
    assert club_stats(shots).iloc[0].shots == 5


def test_distance_dots_keep_exact_shot_identity_for_side_panel():
    shots = carry_frame([100, None, 110])
    shots["shot_id"] = ["first", "missing-carry", "third"]
    shots["report_id"] = ["report-a", "report-a", "report-b"]
    fig = figures.distance_box(shots)
    dots = next(trace for trace in fig["data"] if trace.get("mode") == "markers")
    assert dots["customdata"] == [
        ["first", "report-a", "7 Iron", 100],
        ["third", "report-b", "7 Iron", 110],
    ]
    json.dumps(fig, allow_nan=False)

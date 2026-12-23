import json

import pandas as pd
import pytest

from shotledger.gapping import (
    CENTRE_RADIUS_MM, build_gapping_view, canonical_club, impact_distance_mm,
    is_centre_strike,
)
from shotledger.parser import parse_report


def shot(**changes):
    row = {
        "report_id": "report", "shot_id": "shot", "session_date": "2026-12-01",
        "shot_time": "10:00", "club": "7 Iron", "carry_yd": 150.0,
        "impact_height": 0.0, "impact_offset": 0.0,
    }
    row.update(changes)
    return row


def frame(rows):
    return pd.DataFrame(rows)


def view(rows, **kwargs):
    return build_gapping_view(frame(rows), **kwargs)


def lane_of(result, club):
    return next(l for l in result["lanes"] if l["club"] == club)


def test_centre_strike_boundary_is_inclusive_and_missing_is_not_centre():
    # 3/4/5 mm triangle sits exactly on the 5 mm radius.
    assert is_centre_strike(shot(impact_height=0.003, impact_offset=0.004), 5)
    assert not is_centre_strike(shot(impact_height=0.003, impact_offset=0.004001), 5)
    assert impact_distance_mm(shot(impact_height=0.004, impact_offset=0.003)) == pytest.approx(5.0)
    assert impact_distance_mm(shot(impact_height=None)) is None
    assert not is_centre_strike(shot(impact_height=None, impact_offset=0), CENTRE_RADIUS_MM)
    assert not is_centre_strike(shot(impact_height=float("nan"), impact_offset=0), CENTRE_RADIUS_MM)
    assert not is_centre_strike(shot(impact_height=float("inf"), impact_offset=0), CENTRE_RADIUS_MM)
    # The default test is the 16 mm research radius.
    assert CENTRE_RADIUS_MM == 16
    assert is_centre_strike(shot(impact_height=0.016, impact_offset=0))
    assert not is_centre_strike(shot(impact_height=0.0161, impact_offset=0))


def test_centre_view_uses_only_centre_carries():
    rows = [
        shot(shot_id="toe", impact_offset=0.05, carry_yd=100),
        shot(shot_id="missing-impact", impact_height=None, carry_yd=90),
        shot(shot_id="centre", carry_yd=150),
    ]
    centre = view(rows)
    lane = lane_of(centre, "7 Iron")
    # Only the centred 150-yd shot defines the lane.
    assert lane["median_carry_yd"] == pytest.approx(150)
    assert lane["low_carry_yd"] == pytest.approx(150)
    assert lane["high_carry_yd"] == pytest.approx(150)
    # The faint all-shot reference keeps every finite carry, missing impact or not.
    assert lane["all"]["median_carry_yd"] == pytest.approx(100)
    assert [s["shot_id"] for s in lane["shot_ids"]] == ["centre"]

    both = view(rows, mode="all")
    lane = lane_of(both, "7 Iron")
    assert lane["median_carry_yd"] == pytest.approx(100)
    assert {s["shot_id"] for s in lane["shot_ids"]} == {"toe", "missing-impact", "centre"}


def test_median_and_central_band_are_quantiles_of_finite_carries():
    rows = [shot(shot_id=str(i), carry_yd=float(i + 1)) for i in range(5)]
    lane = view(rows)["lanes"][0]
    assert lane["median_carry_yd"] == pytest.approx(3)
    assert lane["low_carry_yd"] == pytest.approx(1.8)   # p20, linear
    assert lane["high_carry_yd"] == pytest.approx(4.2)  # p80, linear
    # Missing and non-finite carries never enter the math.
    rows += [shot(shot_id="nan", carry_yd=float("nan")),
             shot(shot_id="none", carry_yd=None)]
    lane = view(rows)["lanes"][0]
    assert lane["median_carry_yd"] == pytest.approx(3)
    assert lane["total_shots"] == 5


def test_lanes_are_ordered_longest_to_shortest():
    rows = [shot(shot_id="p", club="Pitching Wedge", carry_yd=120),
            shot(shot_id="d", club="Driver", carry_yd=235),
            shot(shot_id="7i", club="7 Iron", carry_yd=155),
            shot(shot_id="h", club="3 Hybrid", carry_yd=200),
            shot(shot_id="w", club="56 Wedge", carry_yd=90)]
    result = view(rows)
    assert [l["club"] for l in result["lanes"]] == [
        "Driver", "3 Hybrid", "7 Iron", "Pitching Wedge", "56 Wedge"]


def test_signed_gaps_use_adjacent_medians_without_bridging_missing_clubs():
    rows = []
    for club, carry in (("Driver", 230), ("7 Iron", 150), ("50 Wedge", 100)):
        rows += [shot(shot_id=f"{club}-{i}", club=club, carry_yd=carry + i)
                 for i in range(5)]
    result = view(rows)
    driver, seven, wedge = result["lanes"]
    assert driver["gap_to_longer_yd"] is None           # longest club
    assert driver["gap_to_shorter_yd"] == pytest.approx(80)
    assert seven["gap_to_longer_yd"] == pytest.approx(-80)
    assert seven["gap_to_shorter_yd"] == pytest.approx(50)
    assert wedge["gap_to_shorter_yd"] is None           # shortest club
    # Nothing is bridged across a missing neighbour: Driver's gap is measured
    # against the 7 Iron, its adjacent club here, not skipped toward a 3W.
    assert result["clubs"] == ["Driver", "7 Iron", "50 Wedge"]


def test_reversed_gap_shows_overlap_sign():
    rows = [shot(shot_id=f"7i-{i}", club="7 Iron", carry_yd=140 + i) for i in range(5)]
    rows += [shot(shot_id=f"8i-{i}", club="8 Iron", carry_yd=150 + i) for i in range(5)]
    result = view(rows)
    seven, eight = lane_of(result, "7 Iron"), lane_of(result, "8 Iron")
    # The 8 Iron out-carries the 7 Iron: a negative gap down from the 7,
    # which is the same reversal seen as positive from below.
    assert seven["gap_to_shorter_yd"] == pytest.approx(-10)
    assert eight["gap_to_longer_yd"] == pytest.approx(10)


def test_club_selector_filters_the_view_but_keeps_full_bag_medians():
    rows = [shot(shot_id="7i", club="7 Iron", carry_yd=155),
            shot(shot_id="8i", club="8 Iron", carry_yd=140)]
    result = view(rows, selected_club="7 Iron")
    assert result["selected_club"] == "7 Iron"
    assert [l["club"] for l in result["lanes"]] == ["7 Iron"]
    assert result["clubs"] == ["7 Iron", "8 Iron"]   # full bag still known
    lane = result["lanes"][0]
    assert lane["gap_to_shorter_yd"] == pytest.approx(15)
    # Selecting a club nobody played leaves an empty view, not an error.
    empty = view(rows, selected_club="9 Iron")
    assert empty["lanes"] == []


def test_canonical_club_normalizes_spelling():
    assert canonical_club("7Iron") == "7 Iron"
    assert canonical_club("7iron") == "7 iron"
    assert canonical_club("pitching-wedge") == "pitching wedge"
    assert canonical_club("PitchingWedge") == "Pitching Wedge"
    assert canonical_club("  ") is None
    assert canonical_club(None) is None


def test_mode_and_json_safety():
    with pytest.raises(ValueError):
        build_gapping_view(frame([shot()]), mode="recent")
    # A club whose only carries are non-finite has no lane at all — the shot
    # simply does not appear.
    result = view([shot(carry_yd=float("nan"))])
    assert result["lanes"] == []
    json.dumps(result, allow_nan=False)


def test_full_archive_lane_oracle(raw):
    """Exact lane numbers on the checksum-verified raw archive (429 shots).

    These are the same medians as the redesign plan's data table: the page
    answers "what does good contact normally produce" straight from real data.
    """
    rows = []
    for report_id in raw.ids:
        rows.extend(parse_report(raw.raw(report_id)))
    assert len(rows) == raw.total_shots == 429
    result = view(rows)
    expected = {  # club: (centre n, centre median, all-shot median)
        "Driver": (32, 235.2, 226.6),
        "3 Wood": (10, 215.0, 215.1),
        "5 Wood": (3, 185.5, 185.5),
        "3 Hybrid": (6, 199.0, 199.0),
        "4 Iron": (9, 151.2, 146.5),
        "5 Iron": (28, 178.5, 177.8),
        "6 Iron": (9, 173.7, 168.9),
        "7 Iron": (82, 154.6, 153.4),
        "8 Iron": (30, 140.4, 135.5),
        "9 Iron": (18, 140.8, 140.0),
        "Pitching Wedge": (26, 123.3, 121.7),
        "50 Wedge": (36, 104.3, 101.3),
        "54 Wedge": (3, 81.2, 79.5),
        "56 Wedge": (15, 88.9, 86.1),
        "60 Wedge": (2, 32.9, 34.2),
    }
    assert [l["club"] for l in result["lanes"]] == list(expected)  # longest first
    for club, (centre_n, centre_median, all_median) in expected.items():
        lane = lane_of(result, club)
        assert len(lane["shot_ids"]) == centre_n, club
        assert lane["median_carry_yd"] == pytest.approx(centre_median, abs=0.05), club
        assert lane["all"]["median_carry_yd"] == pytest.approx(all_median, abs=0.05), club
        assert lane["low_carry_yd"] <= lane["median_carry_yd"] <= lane["high_carry_yd"]
    # The plan's adjacent gaps fall straight out of the adjacent medians.
    seven, eight = lane_of(result, "7 Iron"), lane_of(result, "8 Iron")
    assert seven["gap_to_shorter_yd"] == pytest.approx(154.6 - 140.4, abs=0.1)
    assert eight["gap_to_longer_yd"] == pytest.approx(140.4 - 154.6, abs=0.1)
    # Lane shot ids are panel-ready: every pair is a real stored shot.
    for lane in result["lanes"]:
        assert all(s["report_id"] and s["shot_id"] for s in lane["shot_ids"])
    json.dumps(result, allow_nan=False)

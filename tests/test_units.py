"""Unit-conversion edge cases.

The TrackMan feed reports distances in metres today, but older/newer releases
have used millimetres. The per-value magnitude heuristic that distinguishes
them is safe for Carry (never under ~30 m) and unsafe for CarrySide, which is
legitimately a fraction of a metre. These tests pin the carry-anchored
behaviour so a unit switch upstream cannot silently inflate side values.
"""

import pytest

from shotledger.columns import format_metric
from shotledger.parser import parse_report
from shotledger.units import distance_to_yd, scale_for_carry


def test_metre_carry_converts_to_yards():
    assert distance_to_yd(137.16) == pytest.approx(150.0)


def test_millimetre_carry_converts_to_yards():
    assert distance_to_yd(137160.0) == pytest.approx(150.0)


def test_scale_for_carry_picks_metres_for_a_metre_carry():
    scale = scale_for_carry(137.16)
    assert scale(137.16) == pytest.approx(150.0)
    # a small side miss stays small
    assert scale(1.5) == pytest.approx(1.64, abs=0.01)


def test_scale_for_carry_picks_millimetres_for_a_millimetre_carry():
    scale = scale_for_carry(137160.0)
    assert scale(137160.0) == pytest.approx(150.0)
    # 1.5 m expressed in mm must stay 1.64 yd, not be read as 1500 metres
    assert scale(1500.0) == pytest.approx(1.64, abs=0.01)


def test_scale_for_carry_handles_missing_carry():
    scale = scale_for_carry(None)
    assert scale(137.16) == pytest.approx(150.0)
    assert scale(None) is None


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), "invalid", False])
def test_distance_converters_drop_invalid_values(bad):
    assert distance_to_yd(bad) is None
    assert scale_for_carry(137.16)(bad) is None


@pytest.mark.parametrize(("value", "key"), [
    (float("inf"), "carry_yd"), (float("-inf"), "launch_angle"), (1e308, "impact_height"),
    ("Infinity", "carry_yd"),
])
def test_nonfinite_display_values_are_blank(value, key):
    assert format_metric(value, key) is None


def test_small_side_value_is_not_inflated_under_millimetre_feed():
    """The regression this guards: a 1.5 m side miss in a millimetre feed.

    Judged on its own magnitude, 1500 looks like metres and becomes 1640 yd.
    Anchored to the shot's carry, it is correctly 1.64 yd.
    """
    scale = scale_for_carry(137160.0)
    assert scale(1500.0) < 5.0


def _report(carry, carry_side, total, total_side):
    return {
        "Id": "report-1",
        "StrokeGroups": [{
            "Club": "7 Iron",
            "Date": "2026-12-01T10:00:00Z",
            "Strokes": [{
                "Id": "shot-1",
                "Time": "2026-12-01T10:00:00Z",
                "Measurement": {
                    "Carry": carry, "CarrySide": carry_side,
                    "Total": total, "TotalSide": total_side,
                    "ClubSpeed": 34.0,
                    "ImpactOffset": 0.0, "ImpactHeight": 0.0,
                },
            }],
        }],
    }


def test_parser_reads_a_whole_shot_in_one_unit_system():
    """Every distance on a shot uses the unit implied by its own carry."""
    metres = parse_report(_report(137.16, 1.5, 145.0, 1.6))[0]
    millis = parse_report(_report(137160.0, 1500.0, 145000.0, 1600.0))[0]
    for field in ("carry_yd", "total_yd", "carry_side_yd", "total_side_yd"):
        assert metres[field] == pytest.approx(millis[field], abs=0.01), field

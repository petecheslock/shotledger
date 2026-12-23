import copy

import pytest

from conftest import REPORT_ID

from shotledger.parser import parse_report, parse_snapshot


def test_parse_report_produces_one_row_per_shot(primary_report):
    shots = parse_report(primary_report, ball_type="Premium", altitude=0.0, temperature=25.0)
    assert len(shots) == 40  # 4 clubs x 10 shots


def test_shot_row_fields_and_unit_conversions(primary_report):
    shots = parse_report(primary_report, ball_type="Premium", altitude=0.0, temperature=25.0)
    pw = [s for s in shots if s["club"] == "Pitching Wedge"]
    assert len(pw) == 10
    s = next(s for s in pw if s["shot_id"] == "88edef92-702c-4d1e-8cfe-1b94f91fd809")
    assert s["report_id"] == REPORT_ID
    assert s["session_date"] == "2026-12-01"
    assert s["shot_time"].startswith("2026-12-01T16:41:46")
    assert s["carry_yd"] == pytest.approx(118.481, abs=0.001)
    assert s["total_yd"] == pytest.approx(123.101, abs=0.001)
    assert s["carry_side_yd"] == pytest.approx(-10.571, abs=0.001)
    assert s["total_side_yd"] == pytest.approx(-11.749, abs=0.001)
    assert s["club_speed_mph"] == pytest.approx(72.591, abs=0.001)
    assert s["spin_rate_rpm"] == pytest.approx(6417.7, abs=0.05)
    assert s["launch_angle"] == pytest.approx(23.83, abs=0.001)
    assert s["dynamic_loft"] == pytest.approx(30.77, abs=0.001)
    assert s["face_angle"] == pytest.approx(-3.12, abs=0.001)
    assert s["club_path"] == pytest.approx(3.31, abs=0.001)
    assert s["face_to_path"] == pytest.approx(-6.43, abs=0.001)
    assert s["attack_angle"] == pytest.approx(-2.97, abs=0.001)
    assert s["smash_factor"] == pytest.approx(1.264, abs=0.001)
    assert s["hang_time_s"] == pytest.approx(5.07, abs=0.001)
    assert s["impact_height"] == pytest.approx(-0.00809, abs=1e-5)
    assert s["impact_offset"] == pytest.approx(0.00111, abs=1e-5)
    # extended fields from the full measurement record
    # (Curve arrives from the API already in yards, not metres)
    assert s["curve"] == pytest.approx(-6.68, abs=0.01)
    assert s["spin_axis"] == pytest.approx(-8.5, abs=0.01)
    assert s["launch_direction"] == pytest.approx(-1.59, abs=0.01)
    assert s["spin_loft"] == pytest.approx(34.29, abs=0.01)
    assert s["max_height_yd"] == pytest.approx(23.7, abs=0.05)
    assert s["landing_angle"] == pytest.approx(46.27, abs=0.01)
    assert s["low_point_yd"] == pytest.approx(0.07, abs=0.01)
    assert s["spin_index"] == pytest.approx(0.950, abs=0.001)
    assert s["smash_index"] == pytest.approx(0.984, abs=0.001)
    assert s["ball_speed_diff_mph"] == pytest.approx(-1.53, abs=0.01)
    assert s["spin_rate_diff"] == pytest.approx(-335.4, abs=0.1)
    assert s["club_category"] == "Iron"
    assert s["handedness"] == "Right"
    assert s["tee_position_x"] == pytest.approx(0.02, abs=0.005)
    assert s["ball_type"] == "Premium"


def test_parse_report_keeps_all_clubs_with_names_normalized(primary_report):
    shots = parse_report(primary_report, ball_type=None, altitude=None, temperature=None)
    clubs = {s["club"] for s in shots}
    assert clubs == {"Pitching Wedge", "50 Wedge", "7 Iron", "8 Iron"}


def test_parse_report_skips_hidden_shots(primary_report):
    report = copy.deepcopy(primary_report)
    hidden = report["StrokeGroups"][0]["Strokes"][0]["Id"]
    report["Settings"]["HiddenShots"] = [hidden]
    shots = parse_report(report, ball_type=None, altitude=None, temperature=None)
    assert len(shots) == 39
    assert hidden not in {s["shot_id"] for s in shots}


def test_parse_report_skips_shot_without_measurement_or_contact(primary_report):
    report = copy.deepcopy(primary_report)
    del report["StrokeGroups"][0]["Strokes"][1]["Measurement"]
    del report["StrokeGroups"][0]["Strokes"][1]["ImpactLocation"]
    shots = parse_report(report, ball_type=None, altitude=None, temperature=None)
    assert len(shots) == 39


def _with_club_speed(primary_report, value):
    """Fixture copy with the first shot's ClubSpeed replaced by `value`."""
    report = copy.deepcopy(primary_report)
    report["StrokeGroups"][0]["Strokes"][0]["Measurement"]["ClubSpeed"] = value
    return parse_report(report, ball_type=None, altitude=None, temperature=None)


@pytest.mark.parametrize("bad", [None, float("nan"), "nan", "NaN", "", "  ", "n/a", float("inf"), False])
def test_parse_report_skips_unusable_club_speed(primary_report, bad):
    """A shot without a finite club speed is not imported."""
    shots = _with_club_speed(primary_report, bad)
    assert len(shots) == 39
    assert shots[0]["club_speed_mph"] is not None
    # The remaining shots keep their speeds.
    assert all(s["club_speed_mph"] is not None for s in shots)


def test_snapshot_with_only_missing_speed_is_a_valid_empty_import(primary_report):
    report = copy.deepcopy(primary_report)
    for group in report["StrokeGroups"]:
        for stroke in group["Strokes"]:
            stroke["Measurement"].pop("ClubSpeed", None)
    assert parse_snapshot(report) == []


def _parse_one(**stroke):
    measurement = dict(stroke.get("Measurement") or {})
    measurement.setdefault("ClubSpeed", 34.0)
    return parse_report({"StrokeGroups": [{"Strokes": [{
        "Id": "s", **stroke, "Measurement": measurement,
    }]}]})


@pytest.mark.parametrize("carry", [None, "n/a", float("inf"), False])
def test_measured_contact_survives_unusable_carry(carry):
    row, = _parse_one(Measurement={"Carry": carry, "ImpactOffset": 0, "ImpactHeight": .002,
                                   "CarrySide": 1500, "LaunchAngle": 12},
                      ImpactLocation={"ImpactOffset": .02, "ImpactHeight": .03})
    assert (row["impact_offset"], row["impact_height"]) == (0, .002)
    assert row["carry_yd"] is None and row["carry_side_yd"] is None
    assert row["launch_angle"] == 12


@pytest.mark.parametrize("measurement", [None, {}, {"ImpactOffset": 0, "ImpactHeight": "Infinity"}])
def test_secondary_contact_pair_survives_incomplete_measurement(measurement):
    row, = _parse_one(Measurement=measurement,
                      ImpactLocation={"ImpactOffset": -.001, "ImpactHeight": 0})
    assert (row["impact_offset"], row["impact_height"]) == (-.001, 0)
    assert row["carry_yd"] is None and row["spin_rate_rpm"] is None


def test_incomplete_sources_do_not_combine_into_contact():
    assert _parse_one(Measurement={"ImpactOffset": 0}, ImpactLocation={"ImpactHeight": 0}) == []


def test_contact_with_total_but_no_carry_uses_total_as_distance_anchor():
    row, = _parse_one(Measurement={"Total": 137160, "TotalSide": 1500},
                      ImpactLocation={"ImpactOffset": 0, "ImpactHeight": 0})
    assert row["carry_yd"] is None
    assert row["total_yd"] == pytest.approx(150)
    assert row["total_side_yd"] == pytest.approx(1.64, abs=.01)


@pytest.mark.parametrize(("field", "value", "column"), [
    ("SpinRate", "bad", "spin_rate_rpm"), ("BallSpeed", {}, "ball_speed_mph"),
    ("TeePosition", 5, "tee_position_x"),
    ("TeePosition", [0, [], 2], "tee_position_y"), ("MaxHeight", False, "max_height_yd"),
    ("Total", "unknown", "total_yd"), ("BallSpeedDifference", 1e308, "ball_speed_diff_mph"),
])
def test_bad_optional_field_only_nulls_that_field(field, value, column):
    row, = _parse_one(Measurement={"Carry": 137.16, field: value, "ImpactOffset": .005,
                                   "ImpactHeight": 0, "LaunchAngle": 12})
    assert row[column] is None
    assert row["carry_yd"] == pytest.approx(150)
    assert row["impact_offset"] == .005 and row["launch_angle"] == 12

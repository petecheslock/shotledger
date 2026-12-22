"""Convert raw TrackMan report JSON into flat shot rows (yards/mph)."""

import math
import re

from .units import M_TO_YD, mps_to_mph, scale_for_carry

SHOT_COLUMNS = [
    "report_id", "shot_id", "session_date", "shot_time", "club", "ball_type",
    "carry_yd", "total_yd", "carry_side_yd", "total_side_yd",
    "club_speed_mph", "ball_speed_mph", "spin_rate_rpm",
    "launch_angle", "launch_direction", "dynamic_loft", "face_angle", "club_path",
    "face_to_path", "attack_angle", "smash_factor", "hang_time_s",
    "impact_height", "impact_offset", "curve", "spin_axis", "spin_loft",
    "max_height_yd", "landing_angle", "low_point_yd", "spin_index", "smash_index",
    "ball_speed_diff_mph", "spin_rate_diff", "club_category", "handedness",
    "tee_position_x", "tee_position_y", "tee_position_z",
]


def pretty_club(name: str) -> str:
    """"PitchingWedge" -> "Pitching Wedge", "7Iron" -> "7 Iron"."""
    if not name:
        return "Unknown"
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=\d)(?=[A-Za-z])", " ", name)


def parse_report(payload: dict, ball_type=None, altitude=None, temperature=None) -> list[dict]:
    """Flatten a report payload into one dict per shot.

    Malformed shots are skipped rather than raising.
    """
    report_id = payload.get("Id") or ""
    hidden = set((payload.get("Settings") or {}).get("HiddenShots") or [])
    shots = []
    for group in payload.get("StrokeGroups") or []:
        session_date = _date_str(group.get("Date"))
        group_club = pretty_club(group.get("Club") or "")
        for stroke in group.get("Strokes") or []:
            row = _parse_stroke(stroke, report_id, session_date, group_club,
                                ball_type, hidden)
            if row is not None:
                shots.append(row)
    return shots


def _parse_stroke(stroke, report_id, session_date, group_club, ball_type, hidden):
    shot_id = stroke.get("Id")
    if not shot_id or shot_id in hidden:
        return None
    m = stroke.get("Measurement")
    if not isinstance(m, dict) or m.get("Carry") is None:
        return None
    tee = m.get("TeePosition") or [None, None, None]
    tee = (list(tee) + [None, None, None])[:3]
    _to_yd = scale_for_carry(m["Carry"])
    try:
        return {
            "report_id": report_id,
            "shot_id": shot_id,
            "session_date": session_date,
            "shot_time": stroke.get("Time") or "",
            "club": pretty_club(stroke.get("Club") or group_club),
            "ball_type": ball_type or stroke.get("Ball") or "",
            # One unit decision per shot, taken from its carry: side values are
            # too small for their own magnitude to reveal metres vs millimetres.
            "carry_yd": _to_yd(m["Carry"]),
            "total_yd": _to_yd(m.get("Total")),
            "carry_side_yd": _to_yd(m.get("CarrySide")),
            "total_side_yd": _to_yd(m.get("TotalSide")),
            "club_speed_mph": _club_speed_mph(m.get("ClubSpeed")),
            "ball_speed_mph": _round(mps_to_mph(m["BallSpeed"]), 2) if m.get("BallSpeed") is not None else None,
            "spin_rate_rpm": _round(m.get("SpinRate"), 1),
            "launch_angle": _round(m.get("LaunchAngle"), 2),
            "launch_direction": _round(m.get("LaunchDirection"), 2),
            "dynamic_loft": _round(m.get("DynamicLoft"), 2),
            "face_angle": _round(m.get("FaceAngle"), 2),
            "club_path": _round(m.get("ClubPath"), 2),
            "face_to_path": _round(m.get("FaceToPath"), 2),
            "attack_angle": _round(m.get("AttackAngle"), 2),
            "smash_factor": _round(m.get("SmashFactor"), 3),
            "hang_time_s": _round(m.get("HangTime"), 2),
            "impact_height": m.get("ImpactHeight"),
            "impact_offset": m.get("ImpactOffset"),
            "curve": _round(m.get("Curve"), 2),
            "spin_axis": _round(m.get("SpinAxis"), 2),
            "spin_loft": _round(m.get("SpinLoft"), 2),
            "max_height_yd": _round(m.get("MaxHeight") * M_TO_YD, 1) if m.get("MaxHeight") is not None else None,
            "landing_angle": _round(m.get("LandingAngle"), 2),
            "low_point_yd": _round(m.get("LowPointDistance") * M_TO_YD, 2) if m.get("LowPointDistance") is not None else None,
            "spin_index": _round(m.get("SpinIndex"), 3),
            "smash_index": _round(m.get("SmashIndex"), 3),
            "ball_speed_diff_mph": _round(mps_to_mph(m["BallSpeedDifference"]), 2) if m.get("BallSpeedDifference") is not None else None,
            "spin_rate_diff": _round(m.get("SpinRateDifference"), 1),
            "club_category": m.get("DetectedClubCategory") or "",
            "handedness": m.get("PlayerDexterity") or "",
            "tee_position_x": _round(tee[0], 3),
            "tee_position_y": _round(tee[1], 3),
            "tee_position_z": _round(tee[2], 3),
        }
    except (KeyError, TypeError, ValueError):
        return None


def _round(value, digits):
    return round(value, digits) if value is not None else None


def _club_speed_mph(value):
    """Club speed (m/s -> mph), or None when the measurement has no usable value.

    TrackMan sometimes reports ClubSpeed as NaN (the literal `NaN` float or the
    string "nan") or leaves it empty; SQLite stores NaN as a poison 0.0 that
    pollutes every average, so it must never reach the database.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        try:
            value = float(value)
        except ValueError:
            return None
    if not isinstance(value, (int, float)) or math.isnan(value):
        return None
    return _round(mps_to_mph(value), 2)


def _date_str(value):
    return str(value)[:10] if value else ""

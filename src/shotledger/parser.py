"""Convert raw TrackMan report JSON into flat shot rows (yards/mph)."""

import re

from .units import M_TO_YD, MPS_TO_MPH, finite_number, scale_for_carry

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
    """Flatten a report payload into one dict per importable shot.

    Malformed shots and shots without a finite club speed are skipped rather
    than raising. The original payload is still archived separately by ingest;
    skipped shots therefore remain available there, but not in ShotLedger stats.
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


def parse_snapshot(payload, **settings):
    """Validate a report before replacing shots; allow an intentional empty import."""
    groups = payload.get("StrokeGroups")
    if not isinstance(groups, list) or not groups or any(
        not isinstance(group, dict) or not isinstance(group.get("Strokes"), list)
        for group in groups
    ):
        raise ValueError("Incomplete report snapshot: missing stroke lists.")
    rows = parse_report(payload, **settings)
    if not rows:
        hidden = set((payload.get("Settings") or {}).get("HiddenShots") or [])
        visible = [s for group in groups for s in group["Strokes"]
                   if isinstance(s, dict) and s.get("Id") not in hidden]
        # Missing club speed is an intentional empty import, not a corrupt
        # snapshot. Other unusable/empty snapshots retain the old validation.
        if visible and not all(not isinstance(s.get("Measurement"), dict) or
                               _round(s["Measurement"].get("ClubSpeed"),
                                      2, MPS_TO_MPH) is None for s in visible):
            raise ValueError("Report snapshot contained no usable shots.")
    return rows


def _parse_stroke(stroke, report_id, session_date, group_club, ball_type, hidden):
    if not isinstance(stroke, dict):
        return None
    shot_id = stroke.get("Id")
    if not shot_id or shot_id in hidden:
        return None
    m = stroke.get("Measurement")
    if not isinstance(m, dict):
        m = {}
    carry = finite_number(m.get("Carry"))
    club_speed = _round(m.get("ClubSpeed"), 2, MPS_TO_MPH)
    # Club speed is required for every imported shot. In particular, do not let
    # a missing/invalid value become a zero or an apparently complete shot in
    # the database; the verbatim raw JSON remains available for inspection.
    if club_speed is None:
        return None
    offset, height = _impact_pair(m)
    if offset is None or height is None:
        fallback = _impact_pair(stroke.get("ImpactLocation"))
        if None not in fallback:
            offset, height = fallback
    if carry is None and (offset is None or height is None):
        return None
    tee = m.get("TeePosition")
    tee = list(tee[:3]) if isinstance(tee, (list, tuple)) else []
    tee += [None] * (3 - len(tee))
    # Only carry-sized distances distinguish the metre and millimetre feeds.
    total = finite_number(m.get("Total"))
    anchor = carry if carry is not None else total
    to_yd = scale_for_carry(anchor)
    club = stroke.get("Club") or group_club
    if not isinstance(club, str):
        return None
    return {
        "report_id": report_id,
        "shot_id": shot_id,
        "session_date": session_date,
        "shot_time": stroke.get("Time") or "",
        "club": pretty_club(club),
        "ball_type": ball_type or stroke.get("Ball") or "",
        "carry_yd": to_yd(carry),
        "total_yd": to_yd(total),
        "carry_side_yd": to_yd(m.get("CarrySide")) if anchor is not None else None,
        "total_side_yd": to_yd(m.get("TotalSide")) if anchor is not None else None,
        "club_speed_mph": club_speed,
        "ball_speed_mph": _round(m.get("BallSpeed"), 2, MPS_TO_MPH),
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
        "impact_height": height,
        "impact_offset": offset,
        "curve": _round(m.get("Curve"), 2),
        "spin_axis": _round(m.get("SpinAxis"), 2),
        "spin_loft": _round(m.get("SpinLoft"), 2),
        "max_height_yd": _round(m.get("MaxHeight"), 1, M_TO_YD),
        "landing_angle": _round(m.get("LandingAngle"), 2),
        "low_point_yd": _round(m.get("LowPointDistance"), 2, M_TO_YD),
        "spin_index": _round(m.get("SpinIndex"), 3),
        "smash_index": _round(m.get("SmashIndex"), 3),
        "ball_speed_diff_mph": _round(m.get("BallSpeedDifference"), 2, MPS_TO_MPH),
        "spin_rate_diff": _round(m.get("SpinRateDifference"), 1),
        "club_category": m.get("DetectedClubCategory") or "",
        "handedness": m.get("PlayerDexterity") or "",
        "tee_position_x": _round(tee[0], 3),
        "tee_position_y": _round(tee[1], 3),
        "tee_position_z": _round(tee[2], 3),
    }


def _impact_pair(source):
    if not isinstance(source, dict):
        return None, None
    return finite_number(source.get("ImpactOffset")), finite_number(source.get("ImpactHeight"))


def _round(value, digits, factor=1):
    value = finite_number(value)
    if value is None:
        return None
    scaled = finite_number(value * factor)
    return None if scaled is None else round(scaled, digits)


def _date_str(value):
    return str(value)[:10] if value else ""

"""Column catalog for the shot list: defaults plus selectable extras."""

from .units import finite_number

# (column key, display label) — key must exist in shots rows.
ALL_COLUMNS = [
    ("session_date", "Date"),
    ("shot_time", "Time"),
    ("club", "Club"),
    ("carry_yd", "Carry (yd)"),
    ("total_yd", "Total (yd)"),
    ("carry_side_yd", "Side (yd)"),
    ("total_side_yd", "Total side (yd)"),
    ("club_speed_mph", "Club speed (mph)"),
    ("ball_speed_mph", "Ball speed (mph)"),
    ("spin_rate_rpm", "Spin (rpm)"),
    ("launch_angle", "Launch (°)"),
    ("launch_direction", "Launch dir (°)"),
    ("dynamic_loft", "Dyn loft (°)"),
    ("face_angle", "Face angle (°)"),
    ("club_path", "Club path (°)"),
    ("face_to_path", "Face-to-path (°)"),
    ("attack_angle", "Attack (°)"),
    ("curve", "Curve (yd)"),
    ("spin_axis", "Spin axis (°)"),
    ("spin_loft", "Spin loft (°)"),
    ("max_height_yd", "Peak height (yd)"),
    ("landing_angle", "Landing angle (°)"),
    ("low_point_yd", "Low point (yd)"),
    ("smash_factor", "Smash"),
    ("smash_index", "Smash index"),
    ("spin_index", "Spin index"),
    ("ball_speed_diff_mph", "Ball-speed diff (mph)"),
    ("spin_rate_diff", "Spin-rate diff (rpm)"),
    ("hang_time_s", "Hang (s)"),
    ("impact_height", "Imp. Height (mm)"),
    ("impact_offset", "Imp. Offset (mm)"),
    ("club_category", "Category"),
    ("handedness", "Handedness"),
    ("tee_position_x", "Tee x (m)"),
    ("tee_position_y", "Tee y (m)"),
    ("tee_position_z", "Tee z (m)"),
    ("ball_type", "Ball"),
    ("report_id", "Report"),
    ("shot_id", "Shot id"),
]

ALL_KEYS = [key for key, _ in ALL_COLUMNS]
LABELS = dict(ALL_COLUMNS)

DEFAULT_COLUMNS = [
    "session_date", "club", "carry_yd", "total_yd", "carry_side_yd",
    "club_speed_mph", "spin_rate_rpm", "launch_angle", "face_to_path",
    "attack_angle", "smash_factor",
]

TEXT_COLUMNS = {"session_date", "shot_time", "club", "club_category",
                "handedness", "ball_type", "report_id", "shot_id"}

# always render, even if somehow omitted from a selection
ALWAYS = ("session_date", "club")


def resolve_columns(requested, saved) -> list[str]:
    """Pick the shot-list columns: ?cols= > saved prefs > defaults.

    Invalid keys are ignored; ordering follows the catalog.
    """
    for candidate in (requested, saved):
        if candidate:
            keys = [c for c in candidate if c in LABELS]
            if keys:
                return _ordered(keys)
    return list(DEFAULT_COLUMNS)


def _ordered(keys: list[str]) -> list[str]:
    result = [k for k in ALL_KEYS if k in keys]
    for forced in ALWAYS:
        if forced not in result:
            result.insert(0, forced)
    return result


# Display formats mirroring the shot sidebar's METRIC_DISPLAY (base template):
# whole yards/mph/rpm; smash to 2 dp; impact location in integer mm from face
# centre (raw values are metres, TrackMan's own UnitPresent scales by 1e3).
METRIC_DP = {
    "carry_yd": 0, "total_yd": 0, "carry_side_yd": 0, "total_side_yd": 0,
    "club_speed_mph": 0, "ball_speed_mph": 0, "spin_rate_rpm": 0,
    "smash_factor": 2,
    "impact_height": 0, "impact_offset": 0,
}
METRIC_SCALE = {"impact_height": 1000, "impact_offset": 1000}


def format_metric(value, key):
    """Round a shot metric for display, or return it unchanged if unformatted.
    Used as the Jinja filter `value | metric("carry_yd")`, hence value first.

    Unusable numeric measurements, including non-finite legacy values, are blank.
    """
    if key in TEXT_COLUMNS or key not in LABELS:
        return value
    number = finite_number(value)
    if number is None:
        return None
    if key not in METRIC_DP:
        return value
    dp = METRIC_DP[key]
    scaled = finite_number(number * METRIC_SCALE.get(key, 1))
    if scaled is None:
        return None
    out = round(scaled, dp)
    if dp == 0:
        out = int(out)
    return 0 if out == 0 else out  # normalise -0 to 0

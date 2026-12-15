"""Column catalog for the shot list: defaults plus selectable extras."""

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

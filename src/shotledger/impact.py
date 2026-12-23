"""Club-face strike view shared by the HTML page and the JSON API.

TrackMan stores impact offset and height in metres.  This module prepares raw
observations and descriptive statistics for a neutral millimetre coordinate
field: no club-head outline is invented, and positive offset is toward the toe
with positive height toward the top of the face.  Display coordinates are
millimetres.

A *centre strike* is contact within ``CENTRE_RADIUS_MM`` (16 mm) radially of
face centre — the same research-backed default the Gapping view uses.  Centre
strikes are the primary (default) mode; "all" keeps every valid point for
context.  There is deliberately no per-shot table in the payload: a dot opens
the shared shot panel instead.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import pandas as pd

from .clubs import club_family, sort_clubs

# The renderer uses this same convention: x=offset_mm, screen_y=-height_mm.
ORIENTATION = {
    "perspective": "face-on club face",
    "x": "impact_offset_mm; heel left / toe right; positive offset is toe",
    "y": "impact_height_mm; screen y = centre_y - height_mm; positive height is high",
    "units": "millimetres from TrackMan's calculated face centre",
    "source_fields": {"offset_m": "impact_offset", "height_m": "impact_height"},
    "conversion": "millimetres = stored metres * 1000",
}

CENTRE_RADIUS_MM = 16.0
MODES = ("centre", "all")
DEFAULT_MODE = "centre"

# Extent of the neutral coordinate field drawn behind the dots (millimetres
# from face centre in every direction).  It is a plain measurement grid, not
# a claim about any club head's shape.
GRID_EXTENT_MM = 60.0
GRID_STEP_MM = 10.0


def _number(value):
    """Return a finite float, or None for missing/non-numeric input."""
    if value is None or isinstance(value, bool) or value is pd.NA or value is pd.NaT:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def impact_pair_mm(row) -> tuple[float | None, float | None]:
    """Convert one stored impact pair to millimetres without mutating the row.

    Either invalid/missing coordinate makes the pair unusable.  The original
    shot stays in the selection; only its dot is absent from the field.
    """
    if not isinstance(row, dict):
        row = row.to_dict()
    offset = _number(row.get("impact_offset"))
    height = _number(row.get("impact_height"))
    if offset is None or height is None:
        return None, None
    return offset * 1000.0, height * 1000.0


def _date(value):
    if value is None or value is pd.NA or value is pd.NaT:
        return ""
    text = str(value).strip()
    return text[:10] if len(text) >= 10 else ""


def _mean(values: list[float]):
    return float(math.fsum(values) / len(values)) if values else None


def _median(values: list[float]):
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _shot_record(row: dict, offset_mm, height_mm) -> dict:
    # Preserve identifiers as strings and all display numbers as finite floats
    # or None. In particular, never put pandas/NaN values into Jinja JSON.
    return {
        "shot_id": str(row.get("shot_id") or ""),
        "report_id": str(row.get("report_id") or ""),
        "session_date": _date(row.get("session_date")),
        "shot_time": str(row.get("shot_time") or ""),
        "club": str(row.get("club") or ""),
        "handedness": str(row.get("handedness") or ""),
        "offset_mm": offset_mm,
        "height_mm": height_mm,
        "radial_mm": math.hypot(offset_mm, height_mm),
        "carry_yd": _number(row.get("carry_yd")),
    }


def build_impact_view(shots: pd.DataFrame, selected_club: str | None = None,
                      all_clubs: Iterable[str] | None = None,
                      mode: str = DEFAULT_MODE) -> dict:
    """Build one JSON-safe strike view for a scoped shot dataframe.

    ``mode`` is ``"centre"`` (default: strikes within ``CENTRE_RADIUS_MM`` of
    face centre) or ``"all"`` (every valid impact, for context).

    ``all_clubs`` optionally supplies the unfiltered bag for the club
    selector; it does not alter any counts.  With no selected club, the first
    club in canonical bag order is displayed.  An exact unknown club is an
    empty selection, never a silent fallback.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if not isinstance(shots, pd.DataFrame):
        shots = pd.DataFrame(shots)
    source_rows = shots.to_dict(orient="records") if not shots.empty else []
    bag = sort_clubs(all_clubs if all_clubs is not None else
                     (row.get("club") for row in source_rows))
    if selected_club:
        club = selected_club
    else:
        club = bag[0] if bag else ""
    selected_rows = [row for row in source_rows if str(row.get("club") or "") == club]

    points = []
    missing_impact = 0
    for row in selected_rows:
        offset_mm, height_mm = impact_pair_mm(row)
        if offset_mm is None or height_mm is None:
            missing_impact += 1
            continue
        points.append(_shot_record(row, offset_mm, height_mm))

    centre_points = [p for p in points if p["radial_mm"] <= CENTRE_RADIUS_MM]
    shown = centre_points if mode == "centre" else points

    dates = sorted({point["session_date"] for point in selected_rows
                    if _date(point.get("session_date"))})
    summary = {
        "shots": len(selected_rows),
        "strikes": len(shown),
        "centre_strikes": len(centre_points),
        "all_strikes": len(points),
        "missing_impact": missing_impact,
        "sessions": len(dates),
        "date_from": dates[0] if dates else None,
        "date_to": dates[-1] if dates else None,
        # Medians are about contact position: mean offset cancels out on
        # either side of centre, so the median is the honest centre tendency.
        "median_offset_mm": _median([p["offset_mm"] for p in shown]),
        "median_height_mm": _median([p["height_mm"] for p in shown]),
        "mean_radial_mm": _mean([p["radial_mm"] for p in shown]),
    }

    return {
        "club": club,
        "clubs": bag,
        "family": club_family(club),
        # Neutral measurement field: the grid the dots are drawn on, in
        # millimetres from face centre. Deliberately no club-head geometry.
        "grid": {
            "extent_mm": GRID_EXTENT_MM,
            "step_mm": GRID_STEP_MM,
        },
        "view": "face_grid",
        "mode": mode,
        "modes": list(MODES),
        "centre_radius_mm": CENTRE_RADIUS_MM,
        "orientation": ORIENTATION,
        "points": points,
        "summary": summary,
    }

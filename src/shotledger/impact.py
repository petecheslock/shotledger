"""Club-face strike view shared by the HTML page and the JSON API.

TrackMan stores impact offset and height in metres.  This module prepares raw
observations and descriptive statistics in millimetres from face centre, with
positive offset toward the toe and positive height toward the top of the face.

Strikes are drawn over a photograph of the matching club family — the same
presentation TrackMan uses, where the face itself is the frame of reference
rather than an abstract grid.  ``FACES`` carries the millimetre calibration
for each photo (see ``web/static/faces/faces.json``), so the renderer scales
dots from measured values and never invents a geometry.  Families without a
photo (putter, unrecognised names) fall back to the neutral grid described by
``GRID_EXTENT_MM``.

The photos are right-handed clubs viewed face-on: toe left, heel right.  A
left-handed player sees that face reversed, so both the artwork and the offset
axis flip together (see ``_orientation``).

A *centre strike* is contact within ``CENTRE_RADIUS_MM`` (16 mm) radially of
face centre — the same research-backed default the Gapping view uses.  Centre
strikes are the primary (default) mode; "all" keeps every valid point for
context.  There is deliberately no per-shot table in the payload: a dot opens
the shared shot panel instead.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from .clubs import club_family, sort_clubs

FACES_DIR = Path(__file__).parent / "web" / "static" / "faces"
FACES_URL = "/static/faces"


def _load_faces() -> dict:
    """Millimetre calibration per club family, keyed as ``club_family`` names.

    Missing or unreadable calibration degrades to the neutral grid rather than
    breaking the page, since the strike data itself is unaffected.
    """
    try:
        with open(FACES_DIR / "faces.json", encoding="utf-8") as handle:
            loaded = json.load(handle)
    except (OSError, ValueError):
        return {}
    faces = {}
    for family, entry in loaded.items():
        try:
            faces[family] = {
                "family": family,
                "url": f"{FACES_URL}/{entry['file']}",
                "image_px": [int(n) for n in entry["image_px"]],
                "centre_px": [float(n) for n in entry["centre_px"]],
                "px_per_mm": float(entry["px_per_mm"]),
                "face_mm": [float(n) for n in entry["face_mm"]],
                # Face edges as signed millimetres from centre
                # [left, top, right, bottom].  Deliberately not symmetric: on
                # an iron or wedge the ball is delivered around the fourth
                # groove up, well below and heelward of the blade's middle, so
                # a box centred on the sweet spot would run off the sole.
                "face_bounds_mm": [float(n) for n in entry["face_bounds_mm"]],
                # Where the club should be struck, as [offset_mm, height_mm]
                # from centre, or None where that is centre itself.  On an
                # iron or wedge the ball is delivered around the fourth
                # groove up, below TrackMan's zero.  It is a coaching target
                # only and never moves a dot: the archive proves zero is the
                # geometric centre (a 104-yard wedge measured 25.1 mm low,
                # which the fourth groove has no room for).
                "target_mm": ([float(n) for n in entry["target_mm"]]
                              if entry.get("target_mm") else None),
                "target_note": entry.get("target_note") or "",
            }
        except (KeyError, TypeError, ValueError):
            continue  # a malformed entry falls back to the grid
    return faces


FACES = _load_faces()

CENTRE_RADIUS_MM = 16.0
MODES = ("centre", "all")
DEFAULT_MODE = "centre"

# Extent of the neutral coordinate field drawn when a club family has no
# photo.  It is a plain measurement grid, not a claim about any club's shape.
GRID_EXTENT_MM = 60.0
GRID_STEP_MM = 10.0


def _orientation(mirror: bool) -> dict:
    """Describe the drawing convention for the handedness being rendered.

    ``mirror`` is True for a left-handed player, whose face reads toe-right.
    Only the drawing direction changes; stored offsets keep their TrackMan
    meaning, where positive is always toward the toe.
    """
    return {
        "perspective": "face-on club face",
        "toe": "right" if mirror else "left",
        "x": ("impact_offset_mm; positive offset is toe, drawn toward the "
              + ("right (heel left)" if mirror else "left (heel right)")),
        "y": "impact_height_mm; screen y = centre_y - height_mm; positive height is high",
        "units": "millimetres from TrackMan's calculated face centre",
        "source_fields": {"offset_m": "impact_offset", "height_m": "impact_height"},
        "conversion": "millimetres = stored metres * 1000",
    }


ORIENTATION = _orientation(mirror=False)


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


def parse_shot_ref(value: str | None) -> tuple[str, str] | None:
    """Parse a ``report_id:shot_id`` shot reference, or None when absent.

    The id pair is joined with ``:`` because both ids are URL-safe tokens that
    never contain a colon themselves.  The empty parts are rejected: a ref
    with no shot id is a typo, not a wildcard.
    """
    if not value:
        return None
    report_id, sep, shot_id = value.partition(":")
    if not sep or not report_id or not shot_id:
        raise ValueError("shot must be given as report_id:shot_id")
    return report_id, shot_id


def build_impact_view(shots: pd.DataFrame, selected_club: str | None = None,
                      all_clubs: Iterable[str] | None = None,
                      mode: str = DEFAULT_MODE,
                      shot: tuple[str, str] | None = None) -> dict:
    """Build one JSON-safe strike view for a scoped shot dataframe.

    ``mode`` is ``"centre"`` (default: strikes within ``CENTRE_RADIUS_MM`` of
    face centre) or ``"all"`` (every valid impact, for context).

    ``all_clubs`` optionally supplies the unfiltered bag for the club
    selector; it does not alter any counts.  With no selected club, the first
    club in canonical bag order is displayed.  An exact unknown club is an
    empty selection, never a silent fallback.

    ``shot`` is a ``(report_id, shot_id)`` pair focusing the view on one
    shot — the link from the shot-detail sidebar.  The club comes from the
    shot itself (``selected_club`` is then ignored), and the focus mode is
    ``"all"``: one dot that the centre filter would hide is exactly what the
    caller came to see.  A shot missing from the dataframe is an empty focus
    view, never a fallback to the full selection.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if not isinstance(shots, pd.DataFrame):
        shots = pd.DataFrame(shots)
    source_rows = shots.to_dict(orient="records") if not shots.empty else []
    focus = None
    club = None
    if shot:
        report_id, shot_id = shot
        source_rows = [row for row in source_rows
                       if str(row.get("report_id") or "") == report_id
                       and str(row.get("shot_id") or "") == shot_id]
        focus = {"report_id": report_id, "shot_id": shot_id,
                 "found": bool(source_rows)}
        mode = "all"
        club = str(source_rows[0].get("club") or "") if source_rows else ""
    elif selected_club:
        club = selected_club
    bag = sort_clubs(all_clubs if all_clubs is not None else
                     (row.get("club") for row in source_rows))
    if club is None:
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

    handedness = _handedness(selected_rows)
    family = club_family(club)
    face = _face_for(family, mirror=handedness == "Left")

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
        "family": family,
        "handedness": handedness,
        # The calibrated club photo for this family, or None when the family
        # has no artwork (putter, unrecognised names) and the dots fall back
        # to the neutral measurement grid below.
        "face": face,
        "grid": {
            "extent_mm": GRID_EXTENT_MM,
            "step_mm": GRID_STEP_MM,
        },
        "view": "club_face" if face else "face_grid",
        "mode": mode,
        "modes": list(MODES),
        # {"report_id", "shot_id", "found"} when focused on one shot via the
        # shot-panel link, else None.  The renderer uses it to replace the
        # aggregate summary language with the single strike's numbers.
        "focus": focus,
        "centre_radius_mm": CENTRE_RADIUS_MM,
        "orientation": _orientation(mirror=handedness == "Left"),
        "points": points,
        "summary": summary,
    }


def _handedness(rows: list[dict]) -> str:
    """The dexterity shared by the selected shots, or "" when ambiguous.

    A bag is overwhelmingly single-handed, but a mixed selection must not
    silently pick one and mirror the art for half the shots, so it renders in
    the right-handed default and says nothing.
    """
    seen = {str(row.get("handedness") or "").strip().title()
            for row in rows} - {""}
    return seen.pop() if len(seen) == 1 else ""


def _face_for(family: str | None, mirror: bool) -> dict | None:
    """Calibrated artwork for a club family, mirrored for a left-hander."""
    entry = FACES.get(family or "")
    return {**entry, "mirror": mirror} if entry else None

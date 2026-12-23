"""Club-face strike view shared by the HTML page and the JSON API.

TrackMan stores impact offset and height in metres.  This module prepares raw
observations, descriptive statistics, and a face-density grid: a
representative club-face outline per club family (typical published face
widths and heights, not manufacturer CAD), a count grid over the face,
Gaussian smoothing, and clipping outside the face — all plain Python, no new
dependencies.  Display coordinates are millimetres with positive offset
=toward the toe and positive height=toward the top of the face.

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

# --- Representative face silhouettes, per club family. ----------------------
# Typical published face dimensions and proportions (millimetres), drawn
# face-on with the toe right and the heel left.  Three real silhouettes:
#
#   driver    — big rounded triangular/pear face: domed crown, the heel
#               tucked down beside the shaft, the face sweeping up to a
#               high toe and rounding at every corner.
#   fairway   — woods and hybrids: the same rounded lozenge, lower and
#               squarer.
#   iron      — crisp classic face: straight top line tilting up toward the
#               toe, tall square heel with the hosel socket, rounded toe,
#               straight leading edge rising heel→toe (wedges same shape,
#               deeper face).
#
# ``cg`` shifts TrackMan's zero (the centre of gravity) below the mid-face.
# Woods describe a rounded triangle: a tall heel side, a crown line that
# rounds from the heel shoulder toward a lower toe, and a leading edge that
# sweeps up to meet it at a rounded toe nose.  ``crown_c`` is how far the
# heel/toe shoulders sit below the crown apex (``top_mm``); ``heel_lift`` is
# how high the toe nose sits above the heel bottom (``bottom_mm``);
# ``k1``/``k2`` pull the crown's control points for a fuller heel shoulder
# and a blunter toe.  Irons keep straight edges (``crown_c`` = 0):
# ``toe_top`` tilts the top line at the toe (negative = toe corner higher
# than the heel corner) and ``hosel`` is the socket block on the heel corner.
FACE_SHAPES = {
    "driver":   {"width_mm": 96.0, "height_mm": 44.0, "cg": 3.0,
                 "toe_top": 0.0, "crown_c": 5.0,
                 "toe_lift": 24.0, "k1": 3.0, "k2": 9.0,
                 "grooves": False, "hosel": {"width_mm": 9.0, "height_mm": 6.0}},
    "fairway":  {"width_mm": 84.0, "height_mm": 36.0, "cg": 2.0,
                 "toe_top": 0.0, "crown_c": 4.0,
                 "toe_lift": 18.0, "k1": 2.0, "k2": 7.0,
                 "grooves": True, "hosel": {"width_mm": 9.0, "height_mm": 6.0}},
    "iron":     {"width_mm": 72.0, "height_mm": 28.0, "cg": 2.0,
                 "toe_top": -3.0, "crown_c": 0.0,
                 "toe_lift": 7.5, "k1": 0.0, "k2": 0.0, "grooves": True,
                 "hosel": {"width_mm": 9.0, "height_mm": 6.0}},
    "wedge":    {"width_mm": 72.0, "height_mm": 32.0, "cg": 3.0,
                 "toe_top": -2.0, "crown_c": 0.0,
                 "toe_lift": 6.0, "k1": 0.0, "k2": 0.0, "grooves": True,
                 "hosel": {"width_mm": 9.0, "height_mm": 6.0}},
}
# Clubs without a family (putter, unknown): a neutral square fallback field.
FALLBACK_FACE = {"width_mm": 72.0, "height_mm": 72.0, "cg": 0.0,
                 "toe_top": 0.0, "crown_c": 0.0,
                 "toe_lift": 0.0, "k1": 0.0, "k2": 0.0,
                 "grooves": False, "hosel": None}

# --- Density parameters (the browser only colours the grid the server
# already computed, so these fully define the heatmap). ---
CELL_MM = 2.0             # coarse count grid
SIGMA_CELLS = 1.8         # Gaussian smoothing (~3.6 mm blur)
DENSITY_FLOOR = 0.04      # cells dimmer than this are dropped: the far
                          # Gaussian tail would wash the plate pale-blue
MIN_DENSITY_POINTS = 12   # below this a "density" is noise: raw dots only
PAD_MM = 12.0             # margin drawn around the face for off-face strikes
# Colour ramp: frequency of hits, from cool (rare) to hot (frequent).
RAMP = [
    (0.00, (214, 228, 240)),
    (0.30, (74, 144, 217)),
    (0.55, (56, 183, 152)),
    (0.75, (245, 197, 66)),
    (1.00, (215, 38, 61)),
]


# Raster face-image descriptors keyed by family, registered by
# ``faceart.ensure_assets`` when the web app first renders.  Kept here so
# ``face_geometry`` (and hence the API payload) can ship them; importers
# must not need PIL or any generated file to answer geometry questions.
_FACE_ART: dict[str, dict] = {}


def register_face_art(assets: dict) -> None:
    """Publish ``{family: {file, ppm, margin_mm, signature}}`` for payloads."""
    _FACE_ART.clear()
    _FACE_ART.update(assets)


def face_geometry(club: str | None) -> dict:
    """Representative face silhouette (mm, relative to the face centre).

    ``top_mm``/``bottom_mm`` bound the face around TrackMan's zero (the CG),
    so a low CG puts more face above the zero than below it.  The silhouette
    is fully defined by the two callables below — the leading edge
    ``bottom_at(t)`` and the crown/top line ``top_at(t)`` (``t`` is heel→toe)
    — plus the exact ``curves`` control points.  The renderer follows the
    control points (Béziers, rounded corners for woods, straight edges for
    irons); the callables keep density clipping conservative near the corners
    (``bottom_at`` is the corner floor, ``top_at`` the true top boundary).
    """
    shape = FACE_SHAPES.get(club_family(club)) or FALLBACK_FACE
    half_w = shape["width_mm"] / 2.0
    # Face bottom (sole) sits below the CG; face top (crown) above it.
    bottom = -(shape["height_mm"] / 2.0 + shape["cg"])
    top = shape["height_mm"] / 2.0 - shape["cg"]
    tl, cc = shape["toe_lift"], shape["crown_c"]
    tt, k1, k2 = shape["toe_top"], shape["k1"], shape["k2"]

    def bottom_at(t: float) -> float:
        return bottom + tl * t

    def top_at(t: float) -> float:
        if cc:      # wood crown: shoulder, apex around t=1/3, toe shoulder
            if t <= 1.0 / 3.0:
                return top - cc + 3.0 * cc * t
            u = (t - 1.0 / 3.0) / (2.0 / 3.0)
            return top - cc * u * u
        return top - tt * t

    # Bézier control points, shared verbatim with the renderer.  Woods round
    # every corner (the k offsets); irons use t-sampled controls, which lie
    # exactly on their straight lines.
    bx = [-half_w, -half_w / 3.0, half_w / 3.0, half_w]
    tx = [half_w, half_w / 3.0, -half_w / 3.0, -half_w]
    # Leading edge: a straight rising line; woods pull the last control down
    # (k2) so the curve rounds off into the toe corner instead of a point.
    # (k1 must stay 0: pulling the first control up scoops the edge concave,
    # which no club has.)
    by = [bottom, bottom + tl / 3, bottom + 2 * tl / 3 - k2, bottom + tl]
    if cc:
        # Crown: rounded heel shoulder (k1), apex near the heel third,
        # settling to the lower toe shoulder at the corner.  The control
        # offsets pull outward from the chord so the drawn curve bulges up
        # into real shoulders instead of flattening onto them.
        ty = [top - cc, top + k1, top - cc / 2.0 + k2 / 3.0, top - cc]
    else:
        ty = [top_at(1.0), top_at(2 / 3), top_at(1 / 3), top_at(0.0)]

    return {
        "family": club_family(club),
        "width_mm": shape["width_mm"],
        "height_mm": shape["height_mm"],
        "half_width_mm": half_w,
        "top_mm": top,
        "bottom_mm": bottom,
        "grooves": shape["grooves"],
        "hosel": shape["hosel"],
        "bottom_at": bottom_at,
        "top_at": top_at,
        # Raster face image descriptor, filled in by faceart.ensure_assets
        # on first page render; None until then (unit tests and import
        # order must never depend on generated files).
        "art": _FACE_ART.get(club_family(club) or ""),
        "curves": {"bottom": [[x, y] for x, y in zip(bx, by)],
                   "top": [[x, y] for x, y in zip(tx, ty)]},
    }


def face_outline(face: dict) -> list[list[float]]:
    """Sample the face silhouette into a closed [x, y] polygon (millimetres).

    Straight chords through the Bézier control points: exactly the iron
    edges, and a conservative interior approximation of the rounded wood
    corners (density clipping never includes material the drawing lacks).
    The hosel is deliberately not in this polygon: it belongs to the head,
    not the striking face, so density never clips around it.
    """
    curves = face["curves"]
    return [[x, y] for x, y in curves["bottom"]] + [[x, y] for x, y in curves["top"]]


def _inside_face(face: dict, x: float, y: float) -> bool:
    half_w = face["half_width_mm"]
    if abs(x) > half_w:
        return False
    t = (x + half_w) / (2 * half_w)
    if not face["bottom_at"](t) <= y <= face["top_at"](t):
        return False
    # Woods bulge: keep the heat inside the chord hull the renderer draws,
    # so density never paints material the face outline lacks.
    return x <= _hull_right(face["curves"], y)


def _poly_edges(curves: dict):
    """Closed polygon edges from the Bézier control points."""
    poly = [[x, y] for x, y in curves["bottom"]] + [[x, y] for x, y in curves["top"]]
    return list(zip(poly, poly[1:] + poly[:1]))


def _hull_right(curves: dict, y: float) -> float:
    right = -math.inf
    for (x0, y0), (x1, y1) in _poly_edges(curves):
        if (y0 <= y <= y1) or (y1 <= y <= y0):
            span = (y1 - y0) or 1.0
            right = max(right, x0 + (x1 - x0) * (y - y0) / span)
    return right


def density_grid(points: list[dict], face: dict):
    """Compute the face-density grid, or None when it would be misleading.

    Deliberately conservative and dependency-free: bucket the qualifying
    centre strikes onto a coarse grid covering the face, smooth it with a
    separable Gaussian, zero every cell whose centre lies outside the face
    outline, then renormalise to a 0–1 peak.  With fewer than
    ``MIN_DENSITY_POINTS`` qualifying shots the answer is "no density".
    """
    coords = []
    for point in points:
        offset, height = point.get("offset_mm"), point.get("height_mm")
        if offset is None or height is None:
            continue
        if point.get("radial_mm", math.inf) > CENTRE_RADIUS_MM:
            continue
        coords.append((offset, height))
    if len(coords) < MIN_DENSITY_POINTS:
        return None

    left, right = -face["half_width_mm"], face["half_width_mm"]
    bottom, top = face["bottom_mm"], face["top_mm"]
    cols = int(math.ceil((right - left) / CELL_MM))
    rows = int(math.ceil((top - bottom) / CELL_MM))
    counts = [[0] * cols for _ in range(rows)]
    for offset, height in coords:
        col = int(math.floor((offset - left) / CELL_MM))
        row = int(math.floor((top - height) / CELL_MM))
        counts[min(rows - 1, max(0, row))][min(cols - 1, max(0, col))] += 1

    # Separable Gaussian blur, truncated at 3 sigma, normalised to sum 1.
    truncate = math.floor(3 * SIGMA_CELLS)
    kernel = [math.exp(-(k * k) / (2 * SIGMA_CELLS * SIGMA_CELLS))
              for k in range(-truncate, truncate + 1)]
    total = math.fsum(kernel)
    kernel = [k / total for k in kernel]

    def smooth(line):
        out = [0.0] * len(line)
        for i in range(len(line)):
            acc = 0.0
            for k, weight in enumerate(kernel):
                j = i + k - truncate
                if 0 <= j < len(line):
                    acc += weight * line[j]
            out[i] = acc
        return out

    smoothed = [smooth(line) for line in counts]
    for c in range(cols):
        column = smooth([smoothed[r][c] for r in range(rows)])
        for r in range(rows):
            smoothed[r][c] = column[r]

    # Clip to the face outline so heat never bleeds off the club face.
    peak = 0.0
    for r in range(rows):
        y_mm = top - (r + 0.5) * CELL_MM
        for c in range(cols):
            x_mm = left + (c + 0.5) * CELL_MM
            if not _inside_face(face, x_mm, y_mm):
                smoothed[r][c] = 0.0
            elif smoothed[r][c] > peak:
                peak = smoothed[r][c]
    if peak <= 0:
        return None

    values = []
    for row_cells in smoothed:
        for value in row_cells:
            # Floor the far Gaussian tail: values this small are
            # indistinguishable from the ramp's cool end and would wash the
            # whole plate in a pale sheet, hiding the metal and the actual
            # pattern.  The visible cutoff is documented by the legend's
            # "fewer hits" cool end.
            value = value / peak
            values.append(0.0 if value < DENSITY_FLOOR else value)
    return {
        "cols": cols,
        "rows": rows,
        "cell_mm": CELL_MM,
        "left_mm": left,
        "top_mm": top,
        "sigma_mm": SIGMA_CELLS * CELL_MM,
        "points": len(coords),
        "values": values,
    }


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
    face centre) or ``"all"`` (every valid impact, for context).  The density
    grid is always computed from the club's centre strikes; ``density.status``
    is ``"gated"`` when there are enough points to show it and ``"sparse"``
    when there are not — the browser then falls back to raw dots.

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
        "sessions": len(dates),
        "date_from": dates[0] if dates else None,
        "date_to": dates[-1] if dates else None,
        # Medians are about contact position: mean offset cancels out on
        # either side of centre, so the median is the honest centre tendency.
        "median_offset_mm": _median([p["offset_mm"] for p in shown]),
        "median_height_mm": _median([p["height_mm"] for p in shown]),
        "mean_radial_mm": _mean([p["radial_mm"] for p in shown]),
    }

    face = face_geometry(club)
    density = density_grid(points, face)
    if density is None:
        density_status = "sparse" if points else "empty"
    else:
        density_status = "gated"

    return {
        "club": club,
        "clubs": bag,
        # Representative per-family face silhouette (typical published face
        # dimensions and proportions) — the right shape per family, not a
        # specific model.
        "face": {
            "family": face["family"],
            "width_mm": face["width_mm"],
            "height_mm": face["height_mm"],
            "top_mm": face["top_mm"],
            "bottom_mm": face["bottom_mm"],
            "grooves": face["grooves"],
            "pad_mm": PAD_MM,
            "outline": face_outline(face),
            # Cubic Bézier silhouette for the renderer (millimetres):
            # leading edge heel→toe and top/crown line toe→heel, rounded at
            # every corner for woods, exactly straight-edged for irons.
            "curves": face["curves"],
            "hosel": face["hosel"],
            # Raster metal face image for this family (see faceart.py): the
            # renderer draws it under the heat map when present, at the same
            # millimetre scale; the geometry signature lets it verify the
            # art matches these numbers before swapping it in.
            "art": face["art"],
        },
        "view": "face_density",
        "mode": mode,
        "modes": list(MODES),
        "centre_radius_mm": CENTRE_RADIUS_MM,
        "min_density_points": MIN_DENSITY_POINTS,
        "ramp": [[stop, list(color)] for stop, color in RAMP],
        "density": density,
        "density_status": density_status,
        "orientation": ORIENTATION,
        "points": points,
        "summary": summary,
    }

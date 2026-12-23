"""Club gapping: what does good contact normally produce with each club?

One lane per club, ordered longest to shortest.  A *centre strike* is a shot
whose measured impact lands within ``CENTRE_RADIUS_MM`` (16 mm) radially of
face centre — the research-backed default.  Each lane reports the
centre-strike median carry and its central 50–80% band (p20–p80), with the
all-shot median kept as a faint reference and a signed gap to the adjacent
longer/shorter club's median.

Calculations are deliberately simple: medians and quantiles over finite
carries, gaps between adjacent medians.  Shots with a missing impact pair are
simply not centre strikes; they still count in the all-shot reference.  Hidden
shots never reach this module — the store only ever hands out visible shots.

The "all shots" view is the same lane picture computed over every finite
carry; the primary (default) view is centre strikes only.
"""

from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd

from .clubs import sort_clubs

CENTRE_RADIUS_MM = 16
DEFAULT_MODE = "centre"
MODES = ("centre", "all")

# Historical alias kept for callers of the audit-era module.
DEFAULT_RADIUS_MM = CENTRE_RADIUS_MM


def canonical_club(value):
    """Normalized display name for a club (e.g. "7Iron" → "7 Iron"), or None.

    Splits the same CamelCase/digit boundaries as `parser.pretty_club` plus
    letter→digit ("7Ii" style spellings) and hyphen/underscore separators.
    """
    if value is None:
        return None
    name = re.sub(r"[-_/.]+", " ", str(value))
    name = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=\d)(?=[A-Za-z])|(?<=[a-z])(?=\d)",
                  " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name or None


def impact_distance_mm(row) -> float | None:
    """Radial impact miss in millimetres; None when the pair is incomplete."""
    if not isinstance(row, dict):
        row = row.to_dict()
    height = _number(row.get("impact_height"))
    offset = _number(row.get("impact_offset"))
    if height is None or offset is None:
        return None
    return math.hypot(offset, height) * 1000.0


def is_centre_strike(row, radius_mm: float = CENTRE_RADIUS_MM) -> bool:
    """Inclusive radial contact test, computed before display rounding."""
    distance = impact_distance_mm(row)
    return distance is not None and distance <= radius_mm


def _number(value):
    if value is None or isinstance(value, bool) or value is pd.NA or value is pd.NaT:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def _quantiles(values: list[float]) -> tuple[float, float, float]:
    """(p20, median, p80) with linear interpolation."""
    p20, median, p80 = np.percentile(values, [20, 50, 80], method="linear")
    return float(p20), float(median), float(p80)


def build_gapping_view(shots, mode: str = DEFAULT_MODE,
                       selected_club: str | None = None) -> dict:
    """Build the JSON-safe club-lane gapping view over a visible-shot frame.

    ``mode`` is ``"centre"`` (default) or ``"all"``.  ``selected_club`` filters
    the *view* to one lane; signed gaps still use the adjacent club's median
    from the full-bag order.  The default shows the whole bag.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if not isinstance(shots, pd.DataFrame):
        shots = pd.DataFrame(shots)

    selected = canonical_club(selected_club) if selected_club else None

    # Group finite carries per club, tagging centre strikes and keeping the
    # (report_id, shot_id) pairs so a lane can open its shots in the panel.
    # Rows whose stored club is empty, NaN or unhashable are not a club:
    # they have no lane and drop out.
    clubs: dict[str, list[dict]] = {}
    shot_ids: dict[str, list[dict]] = {}
    if not shots.empty:
        for row in shots.to_dict(orient="records"):
            try:
                club = canonical_club(row.get("club"))
            except TypeError:
                continue
            carry = _number(row.get("carry_yd"))
            if club is None or carry is None:
                continue
            centre = is_centre_strike(row)
            clubs.setdefault(club, []).append({"carry_yd": carry, "centre": centre})
            if mode == "all" or centre:
                shot_ids.setdefault(club, []).append({
                    "report_id": str(row.get("report_id") or ""),
                    "shot_id": str(row.get("shot_id") or "")})
    for ids in shot_ids.values():
        ids.sort(key=lambda s: (s["shot_id"], s["report_id"]))

    # Lane stats are always computed over the full bag so the faint
    # all-shot reference and gap context stay complete; selection trims the
    # view.  A lane is drawn only where the selected mode has finite carries:
    # a club whose contact never lands inside the centre radius has no
    # centre-strike lane (its all-shot reference stays in the lane data).
    def _has_lane(club):
        rows = clubs[club]
        return any(r["centre"] for r in rows) if mode == "centre" else True
    full = sort_clubs(c for c in clubs if _has_lane(c))
    order = [c for c in full if selected is None or c == selected]
    stats = {}
    for club in clubs:
        rows = clubs[club]
        all_carries = [r["carry_yd"] for r in rows]
        centre_carries = [r["carry_yd"] for r in rows if r["centre"]]
        lane = {"club": club, "total_shots": len(rows)}
        for key, carries in (("centre", centre_carries), ("all", all_carries)):
            if carries:
                p20, median, p80 = _quantiles(carries)
                lane[key] = {"median_carry_yd": median,
                             "low_carry_yd": p20, "high_carry_yd": p80}
            else:
                lane[key] = {"median_carry_yd": None,
                             "low_carry_yd": None, "high_carry_yd": None}
        stats[club] = lane

    lanes = []
    for club in order:
        lane = dict(stats[club])
        carries = ([r["carry_yd"] for r in clubs[club] if r["centre"]]
                   if mode == "centre" else
                   [r["carry_yd"] for r in clubs[club]])
        p20, median, p80 = _quantiles(carries)
        lane.update({
            "median_carry_yd": median,
            "low_carry_yd": p20,
            "high_carry_yd": p80,
            "gap_to_longer_yd": None,
            "gap_to_shorter_yd": None,
            "shot_ids": shot_ids.get(club, []),
        })
        if mode == "centre":
            # The signed gap uses the adjacent club's centre-strike median,
            # always from the full bag, never from the trimmed view.
            position = full.index(club)
            lane["gap_to_longer_yd"] = _signed_gap(
                median, stats, full, position, -1, mode)
            lane["gap_to_shorter_yd"] = _signed_gap(
                median, stats, full, position, +1, mode)
        lanes.append(lane)

    return {
        "mode": mode,
        "centre_radius_mm": CENTRE_RADIUS_MM,
        "selected_club": selected,
        "clubs": list(full),
        "lanes": lanes,
    }


def _signed_gap(median, stats, full, position, step, mode):
    """median − adjacent median, or None at the ends of the bag."""
    neighbour = position + step
    if not 0 <= neighbour < len(full):
        return None
    other = stats[full[neighbour]][mode]["median_carry_yd"]
    if median is None or other is None:
        return None
    return median - other


# Concise public aliases.
calculate_gapping = build_gapping_view

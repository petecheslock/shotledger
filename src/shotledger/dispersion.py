"""Dispersion analytics: left/right, front/back, center of pattern, and trends.

Conventions follow TrackMan's own shot-analysis guidance:
- left/right and front/back (carry) dispersions are reported per axis
- σ is the sample standard deviation for a measured axis
- "middle" is the center of the pattern (what you actually hit on average),
  which drives aim strategy more than the intended target does
- robust versions exclude the worst misses so a shank doesn't define a club
"""

import numpy as np
import pandas as pd

from .clubs import sort_values
from .stats import _finite_distances

GLOSSARY = [
    ("Typical carry (Middle 60)",
     "Central carry distance: the mean after removing the shortest and longest "
     "20% of shots. With fewer than five shots, trimming is a no-op and this is "
     "the plain mean. It is a distance estimate, not a 68% dispersion band."),
    ("σ (sigma / standard deviation)",
     "Spread around the mean on one axis, in yards. A smaller value means a "
     "tighter pattern on that axis. At least two measurements are needed."),
    ("Middle / center of pattern",
     "Where your shots actually land on average — not where you aim. If your middle "
     "is left of the target line, you're hitting a pattern that starts left; aim "
     "accordingly or fix the cause."),
    ("1σ window (typical miss)",
     "The range from one side standard deviation below the average side value "
     "to one standard deviation above it."),
    ("Left/right σ",
     "Side-to-side spread measured perpendicular to the target line. Negative side "
     "values are left, positive are right (right-handed player)."),
    ("Front/back σ",
     "Carry-distance spread along the target line — how much your strikes vary in "
     "length, in yards."),
    ("Raw vs robust",
     "Raw includes every finite measurement on each axis. Robust excludes the "
     "most distant values on each axis separately (up to 10%, with a minimum sample kept), then "
     "recalculates spread. This differs from Typical carry (Middle 60), which trims "
     "20% from each tail of sorted carry distances to estimate central distance. "
     "A big gap between raw and robust suggests occasional catastrophe rather than "
     "general looseness."),
    ("% of carry",
     "Dispersion divided by average carry distance. Lets a wedge and a 7-iron be "
     "compared relative to their different carry distances."),
    ("Rolling window",
     "Each rolling spread averages distances from a moving centre, using the last "
     "N shots with both measurements (default 20)."),
    ("Aim point",
     "Where to actually point the club: your center of pattern for that club. The "
     "pin is where you want the ball to end up; the aim point is where your shots "
     "start. They differ by your bias."),
    ("1σ / 2σ per-axis spread",
     "The ellipse extends one or two standard deviations from the centre along "
     "each axis. It does not predict the percentage of shots that will land inside."),
    ("Wider-axis 2σ distance",
     "Twice the larger of the side and carry standard deviations, in yards. "
     "Shots can finish beyond this distance."),
    ("Wider-axis 2σ distance plus bias",
     "The wider-axis 2σ distance plus the absolute average side offset from the target line."),
    ("Aim window",
     "The rectangular yard box your club has actually covered: bounded by your "
     "most-left, most-right, shortest and longest shots with that club. Unlike the "
     "sigma bands it makes no distribution assumption — it is exactly what you hit. "
     "Aim at the centre of the box and the whole box is your acceptable result."),
    ("Window vs 2σ ellipse",
     "The window uses observed extremes. The ellipse uses the spread about each "
     "axis mean. Neither gives an upper bound for future misses."),
    ("How the window changes as you add shots",
     "Adding shots to the same selection can expand the raw window if a new shot "
     "sets an extreme. The standard deviations may increase or decrease."),
]

_MIN_ROBUST_SHOTS = 8


def _robust_mask(values: np.ndarray, center: float) -> np.ndarray:
    """True for shots kept in the robust calculation: drop the worst 10% by
    absolute deviation from center, but never below _MIN_ROBUST_SHOTS."""
    n = len(values)
    keep = np.ones(n, dtype=bool)
    if n <= 3:
        return keep
    n_exclude = max(0, min(int(np.floor(n * 0.10)), n - _MIN_ROBUST_SHOTS))
    if n_exclude == 0:
        return keep
    order = np.argsort(-np.abs(values - center))
    keep[order[:n_exclude]] = False
    return keep


def _axis_values(group):
    valid = _finite_distances(group)
    return (valid['carry_side_yd'].dropna().to_numpy(dtype=float),
            valid['carry_yd'].dropna().to_numpy(dtype=float))


def landing_pairs(shots):
    """Rows with both coordinates measured, in their original order."""
    if shots.empty:
        return shots
    return _finite_distances(shots).dropna(subset=["carry_side_yd", "carry_yd"])


def _club_stats(g: pd.DataFrame):
    sides, carries = _axis_values(g)
    middle = np.mean(sides) if len(sides) else np.nan
    median_carry = np.median(carries) if len(carries) else np.nan
    keep = _robust_mask(sides, middle)
    r_sides = sides[keep]
    keep_c = _robust_mask(carries, median_carry)
    r_carries = carries[keep_c]
    avg_carry = np.mean(carries) if len(carries) else np.nan
    lr_sigma = np.std(sides, ddof=1) if len(sides) > 1 else np.nan
    fb_sigma = np.std(carries, ddof=1) if len(carries) > 1 else np.nan
    return {
        "shots": len(g), "side_shots": len(sides), "carry_shots": len(carries),
        "shots_used_robust": int(keep.sum()),
        "middle_side": _r(middle),
        "middle_side_robust": _r(np.mean(r_sides)) if len(r_sides) else None,
        "avg_carry_yd": _r(avg_carry),
        "lr_sigma": _r(lr_sigma),
        "lr_sigma_robust": _r(np.std(r_sides, ddof=1)) if len(r_sides) > 1 else None,
        "fb_sigma": _r(fb_sigma),
        "fb_sigma_robust": _r(np.std(r_carries, ddof=1)) if len(r_carries) > 1 else None,
        "lr_sigma_pct": _r(lr_sigma / avg_carry * 100) if avg_carry else None,
        "fb_sigma_pct": _r(fb_sigma / avg_carry * 100) if avg_carry else None,
        "window_lo": _r(middle - lr_sigma),
        "window_hi": _r(middle + lr_sigma),
        "bias_abs": _r(abs(middle)),
    }


def dispersion_stats(shots: pd.DataFrame) -> pd.DataFrame:
    """One row per club with raw + robust dispersion metrics."""
    if shots.empty:
        return pd.DataFrame()
    rows = [{"club": club, **_club_stats(g)} for club, g in shots.groupby("club")]
    df = pd.DataFrame(rows)
    return sort_values(df).reset_index(drop=True)


def aim_zone(shots: pd.DataFrame) -> pd.DataFrame:
    """One row per club: the 'lay this over the green' aiming guidance.

    The legacy 68/95 keys give one/two sample standard deviations on each
    axis. A wider-axis radius requires estimates on both axes.
    """
    if shots.empty:
        return pd.DataFrame()
    rows = []
    for club, g in shots.groupby("club"):
        s = _club_stats(g)
        lr, fb = s["lr_sigma"], s["fb_sigma"]
        wider = max(lr, fb) if lr is not None and fb is not None else None
        rows.append({
            "club": club,
            "shots": s["shots"],
            "side_shots": s["side_shots"], "carry_shots": s["carry_shots"],
            "aim_side_yd": s["middle_side"],
            "aim_side_robust_yd": s["middle_side_robust"],
            "avg_carry_yd": s["avg_carry_yd"],
            "semi_x_68": lr, "semi_y_68": fb,
            "semi_x_95": _r(2 * lr) if lr is not None else None,
            "semi_y_95": _r(2 * fb) if fb is not None else None,
            "radius_68": wider,
            "radius_95": _r(2 * wider) if wider is not None else None,
            "worst_case_from_aim_yd": _r(2 * wider) if wider is not None else None,
            "worst_case_from_target_yd": _r(s["bias_abs"] + 2 * wider) if wider is not None else None,
        })
    df = pd.DataFrame(rows)
    return sort_values(df).reset_index(drop=True)


def _window_edges(values):
    if not len(values):
        return np.nan, np.nan, np.nan, np.nan, 0
    kept = values[_robust_mask(values, np.median(values))]
    return values.min(), values.max(), kept.min(), kept.max(), len(kept)


def aim_window(shots: pd.DataFrame) -> pd.DataFrame:
    """One row per club: the rectangular yard box your club actually covers.

    Bounded by your real extremes — most-left / most-right / shortest / longest —
    rather than a sigma model, so it answers "what box am I really playing out of?"
    The `robust_*` edges exclude your worst few shots so a single shank doesn't
    make the box you aim from look twice as big as it is. Aim at the centre.
    """
    if shots.empty:
        return pd.DataFrame()
    rows = []
    for club, g in shots.groupby("club"):
        sides, carries = _axis_values(g)
        left, right, r_left, r_right, n_side = _window_edges(sides)
        short, long, r_short, r_long, n_carry = _window_edges(carries)
        rows.append({
            "club": club,
            "shots": len(g), "side_shots": len(sides), "carry_shots": len(carries),
            "robust_side_shots": n_side, "robust_carry_shots": n_carry,
            "shots_used_robust": min(n_side, n_carry),
            "side_left_yd": _r(left),
            "side_right_yd": _r(right),
            "carry_short_yd": _r(short),
            "carry_long_yd": _r(long),
            "width_yd": _r(right - left),
            "depth_yd": _r(long - short),
            "aim_side_yd": _r((left + right) / 2),
            "aim_carry_yd": _r((short + long) / 2),
            "robust_side_left_yd": _r(r_left),
            "robust_side_right_yd": _r(r_right),
            "robust_carry_short_yd": _r(r_short),
            "robust_carry_long_yd": _r(r_long),
            "robust_width_yd": _r(r_right - r_left),
            "robust_depth_yd": _r(r_long - r_short),
            "robust_aim_side_yd": _r((r_left + r_right) / 2),
            "robust_aim_carry_yd": _r((r_short + r_long) / 2),
        })
    df = pd.DataFrame(rows)
    return sort_values(df).reset_index(drop=True)


def dispersion_history(shots: pd.DataFrame) -> pd.DataFrame:
    """Per club per session — the inputs for 'am I improving' charts."""
    if shots.empty:
        return pd.DataFrame()
    rows = []
    for (club, date), g in shots.groupby(["club", "session_date"]):
        rows.append({"club": club, "session_date": date, **_club_stats(g)})
    # club groups in canonical order, sessions chronological inside each
    df = pd.DataFrame(rows).sort_values("session_date", kind="stable")
    return sort_values(df).reset_index(drop=True)


def rolling(shots: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Per shot: distance from the club's rolling center, smoothed, in yd and %.

    'spread_yd' is the rolling mean absolute distance from the rolling middle
    (LR + FB combined as a radius); 'spread_pct' expresses it as % of rolling
    carry so clubs of different lengths can share one chart.
    """
    if shots.empty:
        return pd.DataFrame()
    order = [c for c in ("session_date", "shot_time") if c in shots.columns]
    df = shots.sort_values(order, kind="stable").reset_index(drop=True)
    out = []
    for club, g in df.groupby("club"):
        pairs = landing_pairs(g)
        side, carry = pairs["carry_side_yd"], pairs["carry_yd"]
        mid_s = side.rolling(window, min_periods=3).mean()
        mid_c = carry.rolling(window, min_periods=3).mean()
        radius = np.hypot(side - mid_s, carry - mid_c)
        spread = radius.rolling(window, min_periods=3).mean()
        keep_cols = [c for c in ("session_date", "shot_time", "club",
                                 "carry_side_yd", "carry_yd") if c in g.columns]
        part = g[keep_cols].copy()
        for key, metric in (("center_side", mid_s), ("center_carry", mid_c),
                            ("spread_yd", spread), ("spread_pct", spread / mid_c * 100)):
            part[key] = _r(metric.reindex(g.index).to_numpy())
        out.append(part)
    result = pd.concat(out)
    return result.sort_index().reset_index(drop=True)


def improvement(history: pd.DataFrame) -> pd.DataFrame:
    """Observed date-weighted means, split by practice date for each club.

    Ordered longest-club-first, like every other per-club table (clubs.py);
    groupby alone would hand back alphabetical clubs."""
    if history.empty:
        return pd.DataFrame()
    rows = []
    for club, g in history.sort_values("session_date").groupby("club"):
        half = max(1, len(g) // 2)
        early, late = g.iloc[:half], g.iloc[half:]
        lr_early = early["lr_sigma_robust"].mean()
        lr_late = late["lr_sigma_robust"].mean()
        change = _r(lr_late - lr_early)
        rows.append({
            "club": club,
            "avg_carry_yd": _r(g["avg_carry_yd"].mean()),
            "lr_sigma_early": _r(lr_early),
            "lr_sigma_late": _r(lr_late),
            "fb_sigma_early": _r(early["fb_sigma_robust"].mean()),
            "fb_sigma_late": _r(late["fb_sigma_robust"].mean()),
            "bias_early": _r(early["middle_side_robust"].dropna().abs().mean()),
            "bias_late": _r(late["middle_side_robust"].dropna().abs().mean()),
            "sessions": len(g),
            "early_dates": len(early), "late_dates": len(late),
            "early_shots": int(early['shots'].sum()), "late_shots": int(late['shots'].sum()),
            "lr_change_yd": change,
            "lr_verdict": f"{change:+.2f} yd observed" if change is not None else "Unavailable",
        })
    return sort_values(pd.DataFrame(rows, dtype=object)).reset_index(drop=True)


def _r(values):
    """Round to 2dp, mapping anything non-finite to None.

    Infinity is as unserializable as NaN once these numbers reach a figure
    dict or a JSON payload (a zero rolling carry makes `spread_pct` infinite),
    so both collapse to None rather than only NaN.
    """
    values = np.asarray(values, dtype=float)
    result = np.round(values, 2)
    if result.ndim == 0:
        value = float(result)
        return value if np.isfinite(value) else None
    return [float(v) if np.isfinite(v) else None for v in result]

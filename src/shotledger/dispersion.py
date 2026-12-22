"""Dispersion analytics: left/right, front/back, center of pattern, and trends.

Conventions follow TrackMan's own shot-analysis guidance:
- left/right and front/back (carry) dispersions are reported per axis
- mean ± 1σ contains ~68% of shots, ± 2σ ~95%
- "middle" is the center of the pattern (what you actually hit on average),
  which drives aim strategy more than the intended target does
- robust versions exclude the worst misses so a shank doesn't define a club
"""

import numpy as np
import pandas as pd

from .clubs import sort_values

GLOSSARY = [
    ("Typical carry (Middle 60)",
     "Central carry distance: the mean after removing the shortest and longest "
     "20% of shots. With fewer than five shots, trimming is a no-op and this is "
     "the plain mean. It is a distance estimate, not a 68% dispersion band."),
    ("σ (sigma / standard deviation)",
     "The typical distance of your shots from their average, in yards. About 2 out "
     "of 3 shots land within ±1σ, and roughly 19 out of 20 within ±2σ. Smaller = tighter."),
    ("Middle / center of pattern",
     "Where your shots actually land on average — not where you aim. If your middle "
     "is left of the target line, you're hitting a pattern that starts left; aim "
     "accordingly or fix the cause."),
    ("1σ window (typical miss)",
     "middle − 1σ to middle + 1σ: the band that catches about 68% of your shots. "
     "This is the honest 'typical result' for the club."),
    ("Left/right σ",
     "Side-to-side spread measured perpendicular to the target line. Negative side "
     "values are left, positive are right (right-handed player)."),
    ("Front/back σ",
     "Carry-distance spread along the target line — how much your strikes vary in "
     "length, in yards."),
    ("Raw vs robust",
     "Raw includes every shot. Robust excludes your worst few misses by distance "
     "from the pattern centre (up to 10% total, with a minimum sample kept), then "
     "recalculates spread. This differs from Typical carry (Middle 60), which trims "
     "20% from each tail of sorted carry distances to estimate central distance. "
     "A big gap between raw and robust suggests occasional catastrophe rather than "
     "general looseness."),
    ("% of carry",
     "Dispersion divided by average carry distance. Lets a wedge and a 7-iron be "
     "compared fairly, and shows whether the game is truly tightening up."),
    ("Rolling window",
     "Each point averages the last N shots (default 20) instead of one session, so "
     "trends aren't distorted by small sample sizes."),
    ("Aim point",
     "Where to actually point the club: your center of pattern for that club. The "
     "pin is where you want the ball to end up; the aim point is where your shots "
     "start. They differ by your bias."),
    ("68% / 95% circle",
     "A circle around your aim point that catches about 68% (typical shots) or 95% "
     "(nearly everything, including your misses) of shots with that club. Lay it "
     "over the green: anywhere trouble sits inside the circle, don't throw darts there."),
    ("Worst case from aim",
     "2σ: the furthest a bad shot can realistically finish from where you aimed. "
     "Keep hazards outside this radius from your aim point and even your worst "
     "misses stay in play."),
    ("Worst case from target",
     "|bias| + 2σ: the same bad shot measured from the target line instead of from "
     "where you aimed. With a side bias these differ — if you aim at the pin and "
     "your pattern leans right, this is the number that says whether the bunker "
     "right of the green is in play."),
    ("Aim window",
     "The rectangular yard box your club has actually covered: bounded by your "
     "most-left, most-right, shortest and longest shots with that club. Unlike the "
     "sigma bands it makes no distribution assumption — it is exactly what you hit. "
     "Aim at the centre of the box and the whole box is your acceptable result."),
    ("Window vs 95% ellipse",
     "The window is what you have really hit; the 95% ellipse is what a normal "
     "distribution predicts you would hit. If the window is much bigger than the "
     "ellipse, one bad shot is stretching it (check the robust window). If the "
     "ellipse is bigger, your sample is small or your misses are clustered tightly "
     "with a long tail."),
    ("How the window changes as you add shots",
     "A window is made of extremes, so it only ever grows as you scrape more — the "
     "11th session cannot make your 10-session box smaller. Early on it is a thin "
     "rectangle because the corners are set by a handful of shots; as samples build "
     "the corners you never hit stay empty and the real shape becomes the oval the "
     "ellipses describe. That is expected, not drift. Read the window as the simple "
     "'what must my aim clear' box and the 2σ ellipse as the settled shape — they "
     "should converge, and the robust window tells you which one is lying."),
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


def _club_stats(g: pd.DataFrame):
    sides = g["carry_side_yd"].to_numpy(dtype=float)
    carries = g["carry_yd"].to_numpy(dtype=float)
    middle = float(np.mean(sides))
    median_carry = float(np.median(carries))
    keep = _robust_mask(sides, middle)
    r_sides = sides[keep]
    keep_c = _robust_mask(carries, median_carry)
    r_carries = carries[keep_c]
    avg_carry = float(np.mean(carries))
    lr_sigma = float(np.std(sides, ddof=1)) if len(sides) > 1 else 0.0
    return {
        "shots": int(len(sides)),
        "shots_used_robust": int(keep.sum()),
        "middle_side": _r(middle),
        "middle_side_robust": _r(np.mean(r_sides)) if len(r_sides) else None,
        "avg_carry_yd": _r(avg_carry),
        "lr_sigma": _r(lr_sigma),
        "lr_sigma_robust": _r(np.std(r_sides, ddof=1)) if len(r_sides) > 1 else None,
        "fb_sigma": _r(np.std(carries, ddof=1)) if len(carries) > 1 else 0.0,
        "fb_sigma_robust": _r(np.std(r_carries, ddof=1)) if len(r_carries) > 1 else None,
        "lr_sigma_pct": _r(lr_sigma / avg_carry * 100) if avg_carry else None,
        "fb_sigma_pct": _r(np.std(carries, ddof=1) / avg_carry * 100)
        if len(carries) > 1 and avg_carry else None,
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

    The pattern is an ellipse centered on your aim point (semi-axes = 1σ/2σ of
    L/R and F/B spread). The headline circle radius uses the WIDER axis so the
    single number never understates the risk; worst_case_from_aim_yd is how far
    a 2σ miss can finish from where you aimed (|bias| + 2σ) — keep trouble
    outside that and you're safe.
    """
    if shots.empty:
        return pd.DataFrame()
    rows = []
    for club, g in shots.groupby("club"):
        s = _club_stats(g)
        lr = s["lr_sigma"] or 0.0
        fb = s["fb_sigma"] or 0.0
        wider = max(lr, fb)
        rows.append({
            "club": club,
            "shots": s["shots"],
            "aim_side_yd": s["middle_side"],
            "aim_side_robust_yd": s["middle_side_robust"],
            "avg_carry_yd": s["avg_carry_yd"],
            "semi_x_68": _r(lr), "semi_y_68": _r(fb),
            "semi_x_95": _r(2 * lr), "semi_y_95": _r(2 * fb),
            "radius_68": _r(wider),
            "radius_95": _r(2 * wider),
            # Measured from the aim point, as the glossary promises.
            "worst_case_from_aim_yd": _r(2 * wider),
            # Measured from the target line: the widest any miss can reach across
            # the pin, which is what you check against a hazard guarding the green.
            "worst_case_from_target_yd": _r(abs(s["middle_side"]) + 2 * wider),
        })
    df = pd.DataFrame(rows)
    return sort_values(df).reset_index(drop=True)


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
        sides = g["carry_side_yd"].to_numpy(dtype=float)
        carries = g["carry_yd"].to_numpy(dtype=float)
        keep_s = _robust_mask(sides, float(np.median(sides)))
        keep_c = _robust_mask(carries, float(np.median(carries)))
        left, right = float(sides.min()), float(sides.max())
        short, long = float(carries.min()), float(carries.max())
        r_left, r_right = float(sides[keep_s].min()), float(sides[keep_s].max())
        r_short, r_long = float(carries[keep_c].min()), float(carries[keep_c].max())
        rows.append({
            "club": club,
            "shots": int(len(sides)),
            "shots_used_robust": int(min(keep_s.sum(), keep_c.sum())),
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
    df = shots.sort_values(order).reset_index(drop=True)
    out = []
    for club, g in df.groupby("club"):
        side = g["carry_side_yd"].to_numpy(dtype=float)
        carry = g["carry_yd"].to_numpy(dtype=float)
        mid_s = pd.Series(side).rolling(window, min_periods=3).mean().to_numpy()
        mid_c = pd.Series(carry).rolling(window, min_periods=3).mean().to_numpy()
        radius = np.hypot(side - mid_s, carry - mid_c)
        spread = pd.Series(radius).rolling(window, min_periods=3).mean()
        carry_r = pd.Series(carry).rolling(window, min_periods=3).mean()
        keep_cols = [c for c in ("session_date", "shot_time", "club",
                                 "carry_side_yd", "carry_yd") if c in g.columns]
        part = g[keep_cols].copy()
        part["center_side"] = _r(mid_s)
        part["center_carry"] = _r(mid_c)
        part["spread_yd"] = _r(spread.to_numpy())
        part["spread_pct"] = _r((spread / carry_r * 100).to_numpy())
        out.append(part)
    result = pd.concat(out)
    return result.sort_values(order).reset_index(drop=True)


def improvement(history: pd.DataFrame) -> pd.DataFrame:
    """First half vs second half of each club's sessions, with verdicts.

    Ordered longest-club-first, like every other per-club table (clubs.py);
    groupby alone would hand back alphabetical clubs."""
    if history.empty:
        return pd.DataFrame()
    rows = []
    for club, g in history.sort_values("session_date").groupby("club"):
        half = max(1, len(g) // 2)
        early, late = g.iloc[:half], g.iloc[half:]
        if len(g) < 2:
            verdict = "need more sessions"
        else:
            verdict = _verdict(early["lr_sigma_robust"].mean(), late["lr_sigma_robust"].mean())
        rows.append({
            "club": club,
            "avg_carry_yd": _r(g["avg_carry_yd"].mean()),
            "lr_sigma_early": _r(early["lr_sigma_robust"].mean()),
            "lr_sigma_late": _r(late["lr_sigma_robust"].mean()),
            "fb_sigma_early": _r(early["fb_sigma_robust"].mean()),
            "fb_sigma_late": _r(late["fb_sigma_robust"].mean()),
            "bias_early": _r(early["middle_side_robust"].abs().mean()),
            "bias_late": _r(late["middle_side_robust"].abs().mean()),
            "sessions": len(g),
            "lr_verdict": verdict,
        })
    return sort_values(pd.DataFrame(rows)).reset_index(drop=True)


def _verdict(early, late) -> str:
    if early is None or late is None or pd.isna(early) or pd.isna(late) or early == 0:
        return "n/a"
    delta = (late - early) / early * 100
    if delta <= -10:
        return "▼ improving"
    if delta >= 10:
        return "▲ getting wider"
    return "→ steady"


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

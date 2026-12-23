"""Descriptive, shot-level trends and explicit practice-period comparisons.

This module deliberately contains no significance tests, confidence badges or
performance verdicts.  Shots from one practice day are not treated as
independent practice sessions; every result keeps both shot and distinct-date
counts beside the observed values.
"""

from __future__ import annotations

from datetime import date
import math

import numpy as np
import pandas as pd

from .clubs import sort_clubs
from .dispersion import _axis_values, _club_stats, _r, _robust_mask, rolling
from .stats import _finite_distances

ROLLING_WINDOW = 20
ROLLING_GAP_DAYS = 30

# The same metric is calculated independently for each club and period.  The
# extra finite counts make a dash interpretable without confusing it with zero.
METRICS = {
    "mean_carry_yd": {
        "label": "Mean carry (yd)", "short_label": "Mean carry", "unit": "yd",
        "column": "avg_carry_yd", "count": "carry_shots", "kind": "mean",
    },
    "mean_side_yd": {
        "label": "Mean side (yd; negative = left)", "short_label": "Mean side",
        "unit": "yd", "column": "middle_side", "count": "side_shots", "kind": "mean",
    },
    "lr_sigma_yd": {
        "label": "L/R σ raw (yd)", "short_label": "L/R σ raw", "unit": "yd",
        "column": "lr_sigma", "count": "side_shots", "kind": "spread",
    },
    "lr_sigma_robust_yd": {
        "label": "L/R σ robust (yd)", "short_label": "L/R σ robust", "unit": "yd",
        "column": "lr_sigma_robust", "count": "robust_side_shots", "kind": "spread_robust",
    },
    "fb_sigma_yd": {
        "label": "F/B σ raw (yd)", "short_label": "F/B σ raw", "unit": "yd",
        "column": "fb_sigma", "count": "carry_shots", "kind": "spread",
    },
    "fb_sigma_robust_yd": {
        "label": "F/B σ robust (yd)", "short_label": "F/B σ robust", "unit": "yd",
        "column": "fb_sigma_robust", "count": "robust_carry_shots", "kind": "spread_robust",
    },
    "absolute_side_bias_yd": {
        "label": "Absolute mean side bias (yd)", "short_label": "|Side bias|",
        "unit": "yd", "column": "bias_abs", "count": "side_shots", "kind": "mean",
    },
    "rolling_spread_yd": {
        "label": "Rolling spread (yd)", "short_label": "Rolling spread",
        "unit": "yd", "column": "spread_yd", "count": "rolling_shots", "kind": "rolling_yd",
    },
    "rolling_spread_pct": {
        "label": "Rolling spread (% of rolling carry)", "short_label": "Rolling spread",
        "unit": "%", "column": "spread_pct", "count": "rolling_shots", "kind": "rolling",
    },
}


def _valid_date(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} requires an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid {name} date {value!r}: use YYYY-MM-DD") from exc


def validate_period(start, end, label: str = "Period"):
    """Validate an inclusive period and return its canonical ISO bounds."""
    start = _valid_date(start, f"{label} from")
    end = _valid_date(end, f"{label} to")
    if start > end:
        raise ValueError(f"{label} date range is reversed: from must be on or before to")
    return start, end


def validate_disjoint_periods(period_a, period_b):
    """Return two disjoint inclusive ranges, independent of which is later."""
    a_from, a_to = validate_period(*period_a, label="Period A")
    b_from, b_to = validate_period(*period_b, label="Period B")
    if a_from <= b_to and b_from <= a_to:
        raise ValueError("Period A and Period B must be disjoint date ranges")
    if a_to < b_from:
        return (a_from, a_to), (b_from, b_to)
    return (b_from, b_to), (a_from, a_to)


def _dates(frame: pd.DataFrame):
    if frame.empty or "session_date" not in frame:
        return []
    dates = set()
    for value in frame["session_date"]:
        if value is None:
            continue
        try:
            if pd.isna(value):
                continue
        except (TypeError, ValueError):
            pass
        text = str(value)
        if text and text not in ("<NA>", "NaT"):
            dates.add(text)
    return sorted(dates)


def _json_rolling(roll: pd.DataFrame) -> pd.DataFrame:
    """Keep rolling warm-up/missing values as None for strict JSON views."""
    for column in ("center_side", "center_carry", "spread_yd", "spread_pct",
                   "carry_side_yd", "carry_yd"):
        if column in roll:
            values = [_r(value) for value in roll[column]]
            roll[column] = pd.Series(values, index=roll.index, dtype=object)
    return roll


def period_summary(shots: pd.DataFrame) -> pd.DataFrame:
    """One descriptive row per club in an already scoped shot selection.

    ``shots`` counts stored rows, while each metric also exposes the number of
    finite observations that actually contributed to it.  Practice dates are
    distinct calendar dates, not report IDs.
    """
    if shots is None or shots.empty:
        return pd.DataFrame()
    clean = _finite_distances(shots.copy())
    rows = []
    roll = rolling(clean, window=ROLLING_WINDOW, gap_days=ROLLING_GAP_DAYS)
    roll = _json_rolling(roll)
    rolling_counts = roll.groupby("club")["spread_yd"].apply(
        lambda values: sum(value is not None and math.isfinite(float(value))
                           for value in values)).to_dict() if not roll.empty else {}
    for club, group in clean.groupby("club", sort=False):
        stats = _club_stats(group)
        sides, carries = _axis_values(group)
        robust_side_shots = int(_robust_mask(sides, float(np.mean(sides))).sum()) if len(sides) else 0
        robust_carry_shots = int(_robust_mask(carries, float(np.median(carries))).sum()) if len(carries) else 0
        dates = _dates(group)
        row = {
            "club": club,
            "shots": int(len(group)),
            "shot_count": int(len(group)),
            "practice_dates": len(dates),
            "distinct_practice_dates": len(dates),
            "practice_date_list": dates,
            "reports": int(group["report_id"].dropna().nunique()) if "report_id" in group else 0,
            "first_practice_date": dates[0] if dates else None,
            "last_practice_date": dates[-1] if dates else None,
            "carry_shots": int(stats["carry_shots"]),
            "side_shots": int(stats["side_shots"]),
            "robust_side_shots": robust_side_shots,
            "robust_carry_shots": robust_carry_shots,
            "rolling_shots": int(rolling_counts.get(club, 0)),
        }
        for key, definition in METRICS.items():
            if definition["kind"] in ("rolling", "rolling_yd"):
                column = "spread_pct" if definition["kind"] == "rolling" else "spread_yd"
                values = roll.loc[roll["club"] == club, column].dropna() if not roll.empty else pd.Series(dtype=float)
                value = float(values.mean()) if len(values) else None
                count = int(len(values))
            else:
                value = stats.get(definition["column"])
                count = int(stats.get(definition["count"], 0) or 0)
                if definition["kind"] in ("spread", "spread_robust") and count < 2:
                    value = None
            row[key] = _r(value)
            row[f"{key}_n"] = count
        rows.append(row)
    if not rows:
        return pd.DataFrame()
    result = pd.DataFrame(rows, dtype=object)
    # sort_clubs supplies the same bag order as every other per-club view.
    order = {club: i for i, club in enumerate(sort_clubs(result["club"].tolist()))}
    return (result.assign(__bag=result["club"].map(order))
            .sort_values("__bag", kind="stable").drop(columns="__bag")
            .reset_index(drop=True))


def compare_periods(period_a: pd.DataFrame, period_b: pd.DataFrame) -> pd.DataFrame:
    """Align two period summaries by club, retaining one-period-only clubs."""
    a = period_summary(period_a)
    b = period_summary(period_b)
    clubs = sort_clubs(set(a.get("club", [])) | set(b.get("club", [])))
    rows = []
    for club in clubs:
        left = a[a["club"] == club].iloc[0].to_dict() if not a.empty and (a["club"] == club).any() else None
        right = b[b["club"] == club].iloc[0].to_dict() if not b.empty and (b["club"] == club).any() else None
        row = {"club": club}
        for side, summary in (("a", left), ("b", right)):
            for key in ("shots", "shot_count", "practice_dates", "distinct_practice_dates",
                        "reports", "practice_date_list", "first_practice_date", "last_practice_date"):
                row[f"{side}_{key}"] = summary.get(key) if summary else (0 if key in ("shots", "shot_count", "practice_dates", "distinct_practice_dates", "reports") else [] if key == "practice_date_list" else None)
            for metric, definition in METRICS.items():
                row[f"{side}_{metric}"] = summary.get(metric) if summary else None
                row[f"{side}_{metric}_n"] = summary.get(f"{metric}_n", 0) if summary else 0
        for metric, definition in METRICS.items():
            av, bv = row[f"a_{metric}"], row[f"b_{metric}"]
            available = av is not None and bv is not None
            if available:
                try:
                    available = not (pd.isna(av) or pd.isna(bv))
                except (TypeError, ValueError):
                    available = False
            change = _r(bv - av) if available else None
            row[f"{metric}_change"] = change
            # A relative delta is useful only with a non-zero baseline.  Yard
            # deltas remain available when that baseline is zero.
            row[f"{metric}_change_pct"] = (_r((bv - av) / av * 100)
                                                   if available and av != 0 else None)
            row[f"{metric}_unit"] = definition["unit"]
            row[f"{metric}_label"] = definition["label"]
        # Keep an explicitly yard-denominated companion for the normalized
        # rolling metric. Consumers can use it when a percentage baseline is
        # zero (or when they want absolute rather than relative change).
        row["rolling_spread_pct_change_yd"] = row["rolling_spread_yd_change"]
        row["rolling_spread_change_yd"] = row["rolling_spread_yd_change"]
        rows.append(row)
    if not rows:
        return pd.DataFrame()
    # Keep missing values as actual None in object columns.  pandas otherwise
    # coerces them to NaN, which would leak into Jinja/JSON as non-finite values.
    result = pd.DataFrame(rows, dtype=object)
    for column in result.columns:
        if column.endswith(("_change", "_change_pct")) or column in METRICS:
            values = [_r(value) for value in result[column]]
            result[column] = pd.Series(values, index=result.index, dtype=object)
    return result


# A concise public alias for callers that use the roadmap terminology.
period_comparison = compare_periods


def build_trend_view(shots: pd.DataFrame):
    """Return the rolling figure inputs and descriptive comparison metadata."""
    clean = _finite_distances(shots.copy()) if not shots.empty else shots
    roll = rolling(clean, window=ROLLING_WINDOW, gap_days=ROLLING_GAP_DAYS)
    # Assigning None into a numeric DataFrame column coerces it back to NaN;
    # normalize once more at the public/view boundary for strict JSON consumers.
    return _json_rolling(roll), period_summary(clean)

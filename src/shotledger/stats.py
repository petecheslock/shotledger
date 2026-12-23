"""Aggregations over shot data: per-club distance/dispersion and history."""

import numpy as np
import pandas as pd

from .clubs import club_sort_key, sort_values

# Keep the established API field name, but make the display distinguish a
# robust distance estimate from the sigma-based 68% dispersion bands.
MIDDLE_60_LABEL = "Typical carry (Middle 60)"
MIDDLE_60_EXPLANATION = (
    "Typical carry (Middle 60) is the mean after removing the shortest and "
    "longest 20% of measured carries (or using them all when there are fewer than five). "
    "It describes central distance, not spread."
)
CARRY_TYPICAL_MIN_SHOTS = 5
CARRY_BAND_MIN_SHOTS = 20
SPREAD_MIN_SHOTS = 10

SPREAD_EXPLANATION = (
    "Likely range is your p20 to p80 carry: the whole yards between the ends "
    "of the band half your shots land in, with the extreme 20% at both ends "
    "trimmed so a shank or a perfect strike doesn't stretch a club's reach.  "
    "Read the rows top to bottom to see your gapping: ranges that overlap "
    "are clubs that cover the same ground; daylight between two ranges is a "
    f"distance nobody covers.  Needs at least {SPREAD_MIN_SHOTS} measured "
    "carries; small samples are marked est."
)


def _half_iqr(arr):
    """Half the interquartile range of finite values, or NaN for too few."""
    arr = np.sort(arr[np.isfinite(arr)])
    if arr.size < 4:
        return float("nan")
    q1, q3 = np.percentile(arr, [25, 75], method="linear")
    return float((q3 - q1) / 2.0)


def _finite_distances(shots):
    """Ignore invalid historical measurements independently, preserving row counts."""
    result = shots.copy()
    for column in ("carry_yd", "carry_side_yd"):
        values = pd.to_numeric(shots[column], errors="coerce")
        result[column] = values.where(np.isfinite(values))
    return result


def carry_summary(shots: pd.DataFrame) -> pd.DataFrame:
    """Summarize the finite carries used by the per-club carry chart.

    ``shots`` remains the number of stored rows; ``carry_shots`` is the finite
    denominator used for every value below. Quantiles are calculated before
    rounding, with NumPy's linear interpolation pinned explicitly.
    """
    columns = [
        "club", "carry_shots", "shortest", "longest", "typical_carry",
        "carry_p20", "carry_p80", "show_typical", "show_band", "carries",
        "shot_ids", "report_ids",
    ]
    if shots.empty:
        return pd.DataFrame(columns=columns)

    clean = shots.copy()
    carries = pd.to_numeric(clean["carry_yd"], errors="coerce")
    clean["carry_yd"] = carries.where(np.isfinite(carries))
    rows = []
    for club, group in clean.groupby("club", sort=False):
        finite = group["carry_yd"].notna()
        measured = group.loc[finite]
        values = measured["carry_yd"].to_numpy(dtype=float)
        n = len(values)
        p20 = p80 = float("nan")
        if n >= CARRY_BAND_MIN_SHOTS:
            p20, p80 = np.percentile(values, [20, 80], method="linear")
        rows.append({
            "club": club,
            "carry_shots": n,
            "shortest": float(values.min()) if n else float("nan"),
            "longest": float(values.max()) if n else float("nan"),
            "typical_carry": _trimmed_mean(values, 0.2),
            "carry_p20": float(p20),
            "carry_p80": float(p80),
            "show_typical": n >= CARRY_TYPICAL_MIN_SHOTS,
            "show_band": n >= CARRY_BAND_MIN_SHOTS,
            "carries": [float(value) for value in values],
            "shot_ids": [str(value) for value in measured["shot_id"]] if "shot_id" in measured else [""] * n,
            "report_ids": [str(value) for value in measured["report_id"]] if "report_id" in measured else [""] * n,
        })
    result = pd.DataFrame(rows, columns=columns)
    numeric = ["shortest", "longest", "typical_carry", "carry_p20", "carry_p80"]
    result[numeric] = result[numeric].round(1)
    result["__bag"] = result["club"].map(club_sort_key)
    return (result.sort_values("__bag", kind="stable")
            .drop(columns="__bag").reset_index(drop=True))


def club_stats(shots: pd.DataFrame) -> pd.DataFrame:
    """One row per club: distance distribution and left/right dispersion.

    ``middle_60`` is a trimmed central-distance estimate, not a 68% sigma band.
    With fewer than five shots, tail trimming is a no-op and it equals the mean.
    """
    if shots.empty:
        return pd.DataFrame(columns=[
            "club", "shots", "carry_shots", "side_shots", "longest", "avg", "middle", "middle_60", "shortest",
            "carry_p20", "carry_p80", "likely_long", "likely_short", "likely_source",
            "avg_side", "side_stdev", "left", "right"])

    grouped = _finite_distances(shots).groupby("club")
    stats = grouped.agg(
        shots=("carry_yd", "size"),
        carry_shots=("carry_yd", "count"),
        side_shots=("carry_side_yd", "count"),
        longest=("carry_yd", "max"),
        avg=("carry_yd", "mean"),
        middle=("carry_yd", "median"),
        shortest=("carry_yd", "min"),
        side_stdev=("carry_side_yd", "std"),
        left=("carry_side_yd", lambda s: int((s < 0).sum())),
        right=("carry_side_yd", lambda s: int((s > 0).sum())),
    )
    stats["middle_60"] = grouped["carry_yd"].apply(lambda s: _trimmed_mean(s, 0.2))
    # trimmed mean: a lone shank shouldn't skew the left/right bias estimate
    stats["avg_side"] = grouped["carry_side_yd"].apply(lambda s: _trimmed_mean(s, 0.2))

    def _spread(values):
        """Likely long/short reach of the club: outlier-trimmed band ends.

        Same trimming philosophy as Middle 60: p80/p20 at 20+ shots, and
        median ± half-IQR (a tighter, clearly-flagged estimate) for 10–19,
        where percentiles at the 20% mark would wobble on two or three
        shots.  Fewer than 10 measured carries: no claim at all.
        """
        arr = np.asarray(values, dtype=float)
        arr = arr[np.isfinite(arr)]
        n = arr.size
        if n < SPREAD_MIN_SHOTS:
            return pd.Series({"likely_long": np.nan, "likely_short": np.nan,
                              "likely_source": ""})
        if n >= CARRY_BAND_MIN_SHOTS:
            p20, p80 = np.percentile(arr, [20, 80], method="linear")
            return pd.Series({"likely_long": p80, "likely_short": p20,
                              "likely_source": "p20-p80"})
        mid = float(np.median(arr))
        half = _half_iqr(arr)
        return pd.Series({"likely_long": mid + half, "likely_short": mid - half,
                          "likely_source": "iqr"})

    stats = stats.join(grouped["carry_yd"].apply(_spread).unstack())
    # one canonical order everywhere: driver → woods → hybrids → irons →
    # wedges → putter (clubs.py), not alphabetical and not distance-sorted —
    # distance order scatters a 4 Iron wherever its yardage happened to land
    # relative to its neighbours, and clubs swap rows between sessions
    stats = stats.reset_index()
    percentiles = carry_summary(shots)[["club", "carry_p20", "carry_p80"]]
    stats = stats.merge(percentiles, on="club", how="left", validate="one_to_one")
    stats["__bag"] = stats["club"].map(club_sort_key)
    stats = (stats.sort_values("__bag", kind="stable")
                  .drop(columns="__bag").reset_index(drop=True))
    numeric = ["longest", "avg", "middle", "middle_60", "shortest", "carry_p20", "carry_p80",
               "avg_side", "side_stdev"]
    stats[numeric] = stats[numeric].round(1)
    # The band ends arrive as object columns (their companion flag is text),
    # and rounding an object column silently does nothing: convert first.
    for column in ("likely_long", "likely_short"):
        stats[column] = pd.to_numeric(stats[column], errors="coerce").round(1)
    return stats


def _trimmed_mean(values, proportion: float) -> float:
    """Mean of the middle (1 - 2*proportion) of the distribution.

    Missing values are dropped before trimming. `np.sort` sorts NaN to the
    end, so leaving them in would make the trim asymmetric — it would discard
    a real low value while the NaN survived at the top — and the result would
    be biased upward rather than merely noisy.
    """
    arr = np.asarray(values, dtype=float)
    arr = np.sort(arr[np.isfinite(arr)])
    if arr.size == 0:
        return float("nan")
    k = int(np.floor(arr.size * proportion))
    trimmed = arr[k: arr.size - k] if arr.size - 2 * k >= 1 else arr
    return float(trimmed.mean())


def club_history(shots: pd.DataFrame) -> pd.DataFrame:
    """One row per club per session: how the numbers move over time."""
    if shots.empty:
        return pd.DataFrame(columns=[
            "club", "session_date", "shots", "carry_shots", "side_shots", "avg_carry", "avg_side", "side_stdev"])
    hist = _finite_distances(shots).groupby(["club", "session_date"]).agg(
        shots=("carry_yd", "size"),
        carry_shots=("carry_yd", "count"),
        side_shots=("carry_side_yd", "count"),
        avg_carry=("carry_yd", "mean"),
        avg_side=("carry_side_yd", "mean"),
        side_stdev=("carry_side_yd", "std"),
    ).reset_index()
    for col in ("avg_carry", "avg_side", "side_stdev"):
        hist[col] = hist[col].round(1)
    # club groups in canonical order; chronological sessions inside each
    hist = hist.sort_values("session_date", kind="stable")
    return sort_values(hist).reset_index(drop=True)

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


def _finite_distances(shots):
    """Ignore invalid historical measurements independently, preserving row counts."""
    result = shots.copy()
    for column in ("carry_yd", "carry_side_yd"):
        values = pd.to_numeric(shots[column], errors="coerce")
        result[column] = values.where(np.isfinite(values))
    return result


def club_stats(shots: pd.DataFrame) -> pd.DataFrame:
    """One row per club: distance distribution and left/right dispersion.

    ``middle_60`` is a trimmed central-distance estimate, not a 68% sigma band.
    With fewer than five shots, tail trimming is a no-op and it equals the mean.
    """
    if shots.empty:
        return pd.DataFrame(columns=[
            "club", "shots", "carry_shots", "side_shots", "longest", "avg", "middle", "middle_60", "shortest",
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
    # one canonical order everywhere: driver → woods → hybrids → irons →
    # wedges → putter (clubs.py), not alphabetical and not distance-sorted —
    # distance order scatters a 4 Iron wherever its yardage happened to land
    # relative to its neighbours, and clubs swap rows between sessions
    stats = stats.reset_index()
    stats["__bag"] = stats["club"].map(club_sort_key)
    stats = (stats.sort_values("__bag", kind="stable")
                  .drop(columns="__bag").reset_index(drop=True))
    numeric = ["longest", "avg", "middle", "middle_60", "shortest", "avg_side", "side_stdev"]
    stats[numeric] = stats[numeric].round(1)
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

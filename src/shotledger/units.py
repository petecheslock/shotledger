"""Unit conversions for TrackMan report data (API returns metric units)."""

import math

M_TO_YD = 1.0 / 0.9144
MPS_TO_MPH = 2.2369362920544

# The API sometimes reports distance-like values in millimetres.
MM_TO_YD = M_TO_YD / 1000.0


def finite_number(value):
    """Read a finite measurement, including numeric strings used by some feeds."""
    if isinstance(value, bool) or not isinstance(value, (float, int, str)):
        return None
    try:
        value = float(value)
    except (ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def m_to_yd(meters: float) -> float:
    return meters * M_TO_YD


def mps_to_mph(meters_per_second: float) -> float:
    return meters_per_second * MPS_TO_MPH


# Above this, a raw distance can only be millimetres: no golf shot carries
# 2000 metres, and 2000 mm is only 2.2 yd — far short of any full shot.
_MM_THRESHOLD = 2000


def distance_to_yd(value):
    """Convert a TrackMan *carry-sized* distance field (Carry/Total).

    Newer TrackMan releases report these in millimetres; older ones in metres.
    A club shot is never under ~30 m or over ~500 m, so a magnitude check on
    the value reliably distinguishes the two units. None passes through.

    **Do not use this for side values.** CarrySide/TotalSide are legitimately
    a fraction of a metre, so their own magnitude cannot reveal the unit: a
    1.5 m miss sent as 1500 mm would be read as 1500 metres. Use
    `scale_for_carry()` to pick the unit once per shot from its carry, then
    apply that to every distance on the shot.
    """
    value = finite_number(value)
    if value is None:
        return None
    return value * MM_TO_YD if abs(value) > _MM_THRESHOLD else value * M_TO_YD


def scale_for_carry(carry):
    """Return a converter for every distance on a shot with this carry.

    Pass the total distance if the carry is unavailable. Either full distance
    sets the scale for small side misses. With neither, the returned per-value
    heuristic is suitable only for carry-sized distances.
    """
    carry = finite_number(carry)
    if carry is None:
        return distance_to_yd
    factor = MM_TO_YD if abs(carry) > _MM_THRESHOLD else M_TO_YD

    def convert(value):
        value = finite_number(value)
        return None if value is None else finite_number(value * factor)

    return convert

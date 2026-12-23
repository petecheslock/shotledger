"""Figures must not carry NaN/Infinity into the templates.

Figure dicts are embedded with Jinja's `|tojson`, which emits bare `NaN` and
`Infinity` tokens. Those happen to be valid *JavaScript* literals, so today
they render; they are not valid *JSON*. Any move to `JSON.parse`, a
`<script type="application/json">` block, or the `/api/impact`-style
endpoints would turn them into a parse error. `null` is Plotly's documented
gap marker and is safe everywhere, so figures emit that instead.
"""

import json

import pandas as pd
import pytest

from shotledger.dispersion import _r
from shotledger.figures import _num, distance_box, landing_overlay


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_num_maps_non_finite_to_none(bad):
    assert _num(bad) is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_r_maps_non_finite_to_none(bad):
    assert _r(bad) is None
    assert _r([bad, 1.0]) == [None, 1.0]


def _assert_strict_json(obj, label):
    """json.dumps with allow_nan=False raises on NaN/Infinity."""
    try:
        json.dumps(obj, allow_nan=False)
    except ValueError as exc:  # pragma: no cover - failure path
        pytest.fail(f"{label} is not JSON-safe: {exc}")


def test_distance_box_with_zero_and_missing_carries_is_json_safe():
    shots = pd.DataFrame({
        "session_date": ["2026-01-01"] * 5,
        "shot_time": [f"10:0{i}" for i in range(5)],
        "club": ["7 Iron"] * 5,
        "report_id": ["r1"] * 5,
        "shot_id": [f"s{i}" for i in range(5)],
        "carry_yd": [0.0, 150.0, float("nan"), None, 155.0],
    })
    _assert_strict_json(distance_box(shots), "distance_box")


def test_landing_overlay_with_non_finite_coordinates_is_json_safe():
    shots = pd.DataFrame({
        "session_date": ["2026-01-01"] * 6,
        "shot_time": [f"10:0{i}" for i in range(6)],
        "club": ["7 Iron"] * 6,
        "report_id": ["r1"] * 6,
        "shot_id": [f"s{i}" for i in range(6)],
        "carry_side_yd": [1.0, float("nan"), -1.0, float("inf"), 0.0, None],
        "carry_yd": [150.0, 151.0, float("inf"), 149.0, None, 152.0],
    })
    _assert_strict_json(landing_overlay(shots), "landing_overlay")

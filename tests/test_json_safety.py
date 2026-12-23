"""Figures must not carry NaN/Infinity into the templates.

Figure dicts are embedded with Jinja's `|tojson`, which emits bare `NaN` and
`Infinity` tokens. Those happen to be valid *JavaScript* literals, so today
they render; they are not valid *JSON*. Any move to `JSON.parse`, a
`<script type="application/json">` block, or the planned `/api/impact`-style
endpoints would turn them into a parse error. `null` is Plotly's documented
gap marker and is safe everywhere, so figures emit that instead.
"""

import json
import math

import pandas as pd
import pytest

from shotledger.dispersion import _r, rolling
from shotledger.figures import _num, rolling_spread, trend_lines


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


def test_trend_lines_with_missing_sessions_is_json_safe():
    history = pd.DataFrame([
        {"club": "7 Iron", "session_date": "2026-11-01", "avg_carry": 150.0},
        {"club": "7 Iron", "session_date": "2026-11-08", "avg_carry": float("nan")},
        {"club": "7 Iron", "session_date": "2026-11-15", "avg_carry": 152.0},
    ])
    _assert_strict_json(trend_lines(history), "trend_lines")


def test_rolling_spread_with_zero_carry_is_json_safe():
    """A zero rolling carry makes spread_pct infinite before the fix."""
    shots = pd.DataFrame({
        "session_date": ["2026-01-01"] * 5,
        "shot_time": [f"10:0{i}" for i in range(5)],
        "club": ["7 Iron"] * 5,
        "carry_side_yd": [1.0, -1.0, 2.0, -2.0, 0.0],
        "carry_yd": [0.0] * 5,
    })
    _assert_strict_json(rolling_spread(rolling(shots)), "rolling_spread")


def test_rolling_never_emits_non_finite_spread():
    shots = pd.DataFrame({
        "session_date": ["2026-01-01"] * 5,
        "shot_time": [f"10:0{i}" for i in range(5)],
        "club": ["7 Iron"] * 5,
        "carry_side_yd": [1.0, -1.0, 2.0, -2.0, 0.0],
        "carry_yd": [0.0] * 5,
    })
    for value in rolling(shots)["spread_pct"]:
        assert value is None or math.isfinite(value), value


def test_rolling_chart_preserves_missing_shot_positions_and_handles_no_pairs():
    frame = pd.DataFrame({'session_date': ['2026-11-01'] * 8, 'club': ['PW'] * 8,
                          'carry_side_yd': [0, 1, 0, 1, 2, None, 1, 0], 'carry_yd': [100] * 8})
    trace = rolling_spread(rolling(frame))['data'][0]
    assert trace['x'] == ['2026-11-01'] * 8 and trace['y'][5] is None
    assert all(len(point) == 4 for point in trace['customdata'])
    empty = rolling_spread(rolling(frame.assign(carry_side_yd=None)))
    assert empty['data'] == [] and empty['layout']['annotations']

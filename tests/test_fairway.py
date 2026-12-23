import pandas as pd
import json
import pytest

from shotledger import figures

PANEL_WIDTH = figures.PANEL_WIDTH_PX


def assert_square_axes(layout):
    """The rendered plot must follow the scale rules of _scaled_view: equal
    px/yd on both axes whenever the view is scale-bound (the pattern fills
    the plot area), a side range capped at fairway+rough once the canvas
    grows past the pattern (extra height = fairway, not stretch), and the
    exact range _scaled_view promises for these axes."""
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    plot_h = layout["height"] - figures._FIG_MARGIN_V
    tol = ((x1 - x0) / figures.PLOT_WIDTH_PX
           + (y1 - y0) / plot_h) * 0.6 / plot_h
    full_span = x1 - x0
    s = min(figures.BASE_PX_PER_YARD, figures.PLOT_WIDTH_PX / full_span)
    # _scaled_view inputs, recovered: the carry span without its slack, and
    # the side content half (the fairway is always inside the drawn range)
    span = full_span - 2 * figures.CARRY_SLACK_YD
    drawn = (y1 - y0) / 2
    half = max(drawn, figures.FAIRWAY_HALF)
    degenerate = 2 * half <= 2 * figures.MIN_FIG_HEIGHT / s
    if degenerate:  # content fits under the MIN floor
        expected = max(min(half, figures.MIN_FIG_HEIGHT / s / 2),
                       figures.FAIRWAY_HALF)
        # a degenerate view keeps the fairway or its snug band, never more;
        # px/yd equality does not bind there
        assert half <= figures.MIN_FIG_HEIGHT / s / 2 or drawn >= half - 1e-6
    else:
        inner_h = max(figures.FAIRWAY_FIG_HEIGHT, figures.MIN_FIG_HEIGHT,
                      span, 2 * half * s)
        expected = max(min(inner_h / s / 2,
                           figures.FAIRWAY_HALF + figures.SIDE_PAD_YD), half)
        if abs(inner_h - 2 * half * s) < 1e-6:  # pattern fills the plot area
            assert abs((y1 - y0) / plot_h - (x1 - x0) / figures.PLOT_WIDTH_PX) <= tol
    assert abs(drawn - expected) <= tol * plot_h + 1e-6


def make_shots(club, carries, sides, report="r-1"):
    return pd.DataFrame({
        "club": [club] * len(carries),
        "carry_yd": carries,
        "carry_side_yd": sides,
        "shot_id": [f"{club}-{i}" for i in range(len(carries))],
        "report_id": [report] * len(carries),
        "session_date": ["2026-12-01"] * len(carries),
    })


def two_club_shots():
    """Clubs ~15 yd apart in carry: their 95% circles should leave a gap."""
    return pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)


def find_shapes(fig, **props):
    return [s for s in fig["layout"]["shapes"]
            if all(s.get(k) == v for k, v in props.items())]


def gap_bands(fig):
    return [a for a in fig["layout"].get("annotations", []) if "gap" in a.get("text", "")]


def gap_shapes(fig):
    return [s for s in fig["layout"]["shapes"] if s.get("name") == "gap"]


def traces_of(fig):
    return fig["data"]


def circles_of(fig):
    return [t for t in fig["data"] if t.get('meta', {}).get('zone') in ('68', '95')]


def shots_traces(fig):
    return [t for t in fig["data"] if t.get("mode") == "markers" and not t["name"].endswith(("%",))]


def test_clubs_list_longest_first():
    result = figures.fairway_dispersion(two_club_shots())
    assert result["clubs"] == ["7 Iron", "50 Wedge"]
    assert isinstance(result["figure"], dict)


def test_one_map_only_all_clubs_always_fully_framed():
    """Tabs are gone: a single map whose axes frame every club, so toggling
    a club can never re-scale the graph."""
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figure"]
    x0, x1 = fig["layout"]["xaxis"]["range"]
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).to_dict("records")
    lo = min(r["avg_carry_yd"] - r["semi_y_95"] for r in zone)
    hi = max(r["avg_carry_yd"] + r["semi_y_95"] for r in zone)
    assert x0 <= min(lo, float(two_club_shots()["carry_yd"].min()))
    assert x1 >= max(hi, float(two_club_shots()["carry_yd"].max()))
    assert_square_axes(fig["layout"])


def test_map_has_25_yd_fairway_centered_on_centerline():
    result = figures.fairway_dispersion(make_shots("7 Iron", [150] * 10, [0] * 10))
    fig = result["figure"]
    fairways = find_shapes(fig, type="rect")
    assert fairways, "expected a fairway rectangle"
    fairway = fairways[0]
    assert fairway["y0"] == -12.5
    assert fairway["y1"] == 12.5
    lines = find_shapes(fig, type="line")
    centerlines = [ln for ln in lines if ln["y0"] == 0 and ln["y1"] == 0]
    assert centerlines, "expected a centerline at y=0"


def test_shots_traced_per_club_grouped_for_toggling():
    """One shots trace per club, named by the club and grouped, so a club
    button (or legend click) switches it whole-group on/off."""
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figure"]
    by_club = {t["name"]: t for t in shots_traces(fig)}
    assert set(by_club) == {"7 Iron", "50 Wedge"}
    for club, t in by_club.items():
        assert t["legendgroup"] == club
        assert t["showlegend"] is True
        subset = two_club_shots()
        subset = subset[subset["club"] == club]
        assert len(t["x"]) == len(subset)
    assert any(abs(x - 150) < 1 for x in by_club["7 Iron"]["x"])  # carry on x
    assert any(abs(y) > 0 for y in by_club["7 Iron"]["y"])         # side on y


def test_95_and_68_overlays_match_pattern_shape_not_wider_axis_circles():
    """A circle at max(LR,FB)·k is wildly taller than the shot pattern when
    front/back σ dominates; the overlays must follow the per-axis shape.
    Rotated map: carry is x (horizontal), side is y."""
    shots = make_shots("6 Iron", list(range(100, 140, 2)) * 2, [0.0] * 40)  # σ≈11.7 yd carry, 0 side
    fig = figures.fairway_dispersion(shots)["figure"]
    e95 = next(t for t in circles_of(fig) if t["name"].endswith("2σ"))
    e68 = next(t for t in circles_of(fig) if t["name"].endswith("1σ"))
    for e, lo, hi in ((e95, 44, 48), (e68, 21, 25)):
        assert max(e["y"]) - min(e["y"]) <= 1.0  # no side height to show
        assert lo <= max(e["x"]) - min(e["x"]) <= hi  # matches the carry spread's σ scale


def test_circles_are_real_scatter_geometry_not_dropped_path_traces():
    """Regression: circle traces carried geometry only in a `path` attribute
    with x/y empty — Plotly silently renders nothing for that on scatter
    traces, so no circles appeared on the page despite the JSON looking right."""
    circles = circles_of(figures.fairway_dispersion(two_club_shots())["figure"])
    assert circles
    for t in circles:
        assert t["type"] == "scatter"
        assert len(t["x"]) >= 32 and len(t["y"]) == len(t["x"])


def test_two_toggleable_circles_per_club_grouped_under_the_club():
    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    circles = circles_of(fig)
    assert len(circles) == 4, "expected a 68% and a 95% circle per club"
    for club in ("7 Iron 2σ", "7 Iron 1σ", "50 Wedge 2σ", "50 Wedge 1σ"):
        matches = [t for t in circles if t["name"] == club]
        assert matches, f"missing circle trace: {club}"
        assert matches[0]['legendgroup'] == club.rsplit(' ', 1)[0]
        assert matches[0]['meta']['zone'] == ('68' if club.endswith('1σ') else '95')


def test_all_clubs_shows_gap_band_between_disjoint_clubs():
    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    bands = gap_bands(fig)
    assert len(bands) == 1
    assert "2σ" in bands[0]["text"] and "%" not in bands[0]["text"]
    assert len(gap_shapes(fig)) == 1


def test_height_derives_from_side_span_at_fixed_scale():
    """Grain paper: a degenerate side span still renders (fairway band), and
    the drawn window is exactly what _scaled_view promises."""
    shots = make_shots("7 Iron", [150] * 10, [0] * 10)  # degenerate: no side spread
    layout = figures.fairway_dispersion(shots)["figure"]["layout"]
    assert layout["height"] >= figures.MIN_FIG_HEIGHT
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    assert y1 - y0 >= 1  # a degenerate side span still renders a real band
    assert_square_axes(layout)
    assert abs((x1 - x0) - 40) < 0.01  # 150 ± 20 slack, exactly
    assert (x1 - x0) * min(figures.BASE_PX_PER_YARD,
                           figures.PLOT_WIDTH_PX / (x1 - x0)) \
        <= figures.PLOT_WIDTH_PX + 1e-6


def test_scale_never_exceeds_base_and_shrinks_for_long_sets():
    shots = pd.concat([
        make_shots("Driver", [250, 252, 248, 251, 249, 253, 247, 250, 250, 249],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    layout = figures.fairway_dispersion(shots)["figure"]["layout"]
    span = layout["xaxis"]["range"][1] - layout["xaxis"]["range"][0]
    px_per_yd = figures.PLOT_WIDTH_PX / span  # design scale (width-fill bound)
    assert px_per_yd <= figures.BASE_PX_PER_YARD + 1e-9
    assert span * px_per_yd <= figures.PLOT_WIDTH_PX + 1e-6


def test_axes_rotated_carry_on_x_side_on_y():
    fig = figures.fairway_dispersion(make_shots("7 Iron", [150] * 10, [0] * 10))["figure"]
    layout = fig["layout"]
    assert "Carry" in layout["xaxis"]["title"]
    assert "Side" in layout["yaxis"]["title"]
    shot = shots_traces(fig)[0]
    assert shot["x"] and abs(shot["x"][0] - 150) < 1  # carry on x
    assert shot["y"] and abs(shot["y"][0]) < 1        # side on y


def test_carry_axis_hugs_data_with_20_yd_slack():
    """The map must frame what it draws (shots ∪ 95% zones of every club)
    plus exactly 20 yd slack on each carry end — no dead scale from 0 to the
    first club."""
    from shotledger.dispersion import aim_zone

    shots = two_club_shots()
    zone = aim_zone(shots).to_dict("records")
    lo = min(min(r["avg_carry_yd"] - r["semi_y_95"] for r in zone),
             float(shots["carry_yd"].min()))
    hi = max(max(r["avg_carry_yd"] + r["semi_y_95"] for r in zone),
             float(shots["carry_yd"].max()))
    x0, x1 = figures.fairway_dispersion(shots)["figure"]["layout"]["xaxis"]["range"]
    assert abs(x0 - (lo - 20)) < 0.01, f"expected {lo - 20}, got {x0}"
    assert abs(x1 - (hi + 20)) < 0.01, f"expected {hi + 20}, got {x1}"


def test_equal_scale_height_keeps_clusters_fully_in_view():
    """Rotated: the carry spread runs across the wide x axis, so every club
    stays framed and the scale follows _scaled_view (no squashing)."""
    shots = two_club_shots()
    fig = figures.fairway_dispersion(shots)["figure"]
    layout = fig["layout"]
    x0, x1 = layout["xaxis"]["range"]
    assert x0 <= shots["carry_yd"].min() and x1 >= shots["carry_yd"].max()
    assert_square_axes(layout)


def test_stays_equal_scale_for_extreme_carry_spread():
    """Even if clusters are farther apart than the window, the scale rules
    survive: ranges may expand but never rescale the axes."""
    shots = pd.concat([
        make_shots("Driver", [250, 252, 248, 251, 249, 253, 247, 250, 250, 249],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    layout = figures.fairway_dispersion(shots)["figure"]["layout"]
    assert_square_axes(layout)
    assert layout["xaxis"]["range"][1] >= 250 + 20  # driver framed, not clipped


def test_gap_band_label_states_bounds():
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).set_index("club")
    lo = zone.loc["50 Wedge", "avg_carry_yd"] + zone.loc["50 Wedge", "semi_y_95"]
    hi = zone.loc["7 Iron", "avg_carry_yd"] - zone.loc["7 Iron", "semi_y_95"]
    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    text = [a["text"] for a in fig["layout"]["annotations"]
            if "gap" in a.get("text", "")][0]
    assert f"{lo:.0f}–{hi:.0f} yd" in text


def test_ring_labels_are_spaced_at_least_50_yd_apart():
    """At the rotated map's px/yd scale, labels on every 25 yd ring collide;
    only every other ring gets one."""
    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    texts = [a["text"] for a in fig["layout"]["annotations"]
             if a["text"].endswith(" yd") and "gap" not in a["text"]]
    vals = sorted(int(t.split()[0]) for t in texts)
    assert vals, "expected ring labels"
    assert all(b - a >= 50 for a, b in zip(vals, vals[1:]))


def test_carry_axis_ticks_yield_to_ring_labels():
    """The ring labels below the plot are the distance readout; Plotly's own
    x ticks land on top of them and render as '1a20yd' garbage."""
    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    assert fig["layout"]["xaxis"].get("showticklabels") is False


def test_gap_band_is_a_vertical_stripe_between_the_clusters():
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).set_index("club")
    lo = zone.loc["50 Wedge", "avg_carry_yd"] + zone.loc["50 Wedge", "semi_y_95"]
    hi = zone.loc["7 Iron", "avg_carry_yd"] - zone.loc["7 Iron", "semi_y_95"]
    band = gap_shapes(figures.fairway_dispersion(two_club_shots())["figure"])[0]
    assert abs(band["x0"] - lo) < 0.01 and abs(band["x1"] - hi) < 0.01
    assert band["y0"] == -1 and band["y1"] == 1 and band["yref"] == "paper"


def test_68_circles_are_darker_than_95_circles():
    import colorsys

    def lightness(hex_color):
        r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return colorsys.rgb_to_hls(r, g, b)[1]

    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    traces = {t["name"]: t["line"]["color"] for t in circles_of(fig)}
    assert lightness(traces["7 Iron 1σ"]) < lightness(traces["7 Iron 2σ"])


def test_95_zones_default_hidden_in_legend_only():
    """Both zone sets always exist, but the map ships with the 68% circles
    alone on the canvas; the 95% waits in the legend for one click."""
    result = figures.fairway_dispersion(two_club_shots())
    vis = {t["name"]: t.get("visible", True) for t in circles_of(result["figure"])}
    assert vis["7 Iron 1σ"] is True
    assert vis["7 Iron 2σ"] == "legendonly"
    assert result["zones"] == "68"


def test_zones_argument_selects_defaults():
    for zones, wanted in {"95": ("legendonly", True), "both": (True, True),
                          "none": ("legendonly", "legendonly")}.items():
        result = figures.fairway_dispersion(two_club_shots(), zones=zones)
        vis = {t["name"]: t.get("visible", True) for t in circles_of(result["figure"])}
        assert (vis["7 Iron 1σ"], vis["7 Iron 2σ"]) == wanted
        assert result["zones"] == zones


def test_invalid_zones_rejected():
    with pytest.raises(ValueError):
        figures.fairway_dispersion(two_club_shots(), zones="everything")


@pytest.mark.parametrize('builder', [figures.landing_overlay, figures.fairway_dispersion])
def test_maps_with_missing_coordinates_show_only_pairs(builder):
    shots = make_shots('Driver', [250, 500, None], [0, float('inf'), -99])
    payload = builder(shots)
    dots = next(t for t in payload['figure']['data'] if t['name'] == 'Driver')
    assert len(dots['x']) == len(dots['y']) == len(dots['customdata']) == 1
    assert not circles_of(payload['figure'])
    json.dumps(payload, allow_nan=False)
    empty = builder(shots.iloc[1:])
    assert empty['clubs'] == [] and empty['figure']['data'] == []
    assert empty['figure']['layout']['annotations']
    assert empty.get('default') is None


def test_scatter_centres_use_only_plotted_pairs():
    shots = make_shots('PW', [100, 200, None], [0, None, 80])
    for fig in [figures.dispersion_scatter(shots), *figures.club_session_scatters(shots).values()]:
        assert all(t['x'] == [0] and t['y'] == [100] for t in fig['data'])
    carry_fig = figures.distance_box(shots)
    dots = next(t for t in carry_fig['data'] if t.get('mode') == 'markers')
    assert dots['x'] == [100, 200]


def test_single_pair_is_in_fairway_view_even_with_large_side_value():
    fig = figures.fairway_dispersion(make_shots('Driver', [200], [52]))['figure']
    assert fig['layout']['yaxis']['range'][1] >= 52


def test_extra_height_shows_fairway_not_stretch():
    """The map is tall for the room on the page; a view whose zones stay
    shorter than the grown canvas caps its side range at fairway+rough —
    never the full empty canvas, and never below the fairway itself."""
    tall_enough = make_shots("7 Iron", [150, 153, 147, 151, 149, 152, 148, 150, 151, 149],
                             [0, 10, -10, 4, -4, 7, -7, 1, 5, -2])
    lay = figures.fairway_dispersion(tall_enough)["figure"]["layout"]
    s = figures.BASE_PX_PER_YARD  # a window this short is never width-bound
    assert lay["yaxis"]["range"][1] == min(figures.FAIRWAY_FIG_HEIGHT / s / 2,
                                           figures.FAIRWAY_HALF + figures.SIDE_PAD_YD)


def test_no_gap_band_when_circles_overlap():
    shots = pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("8 Iron", [151, 153, 149, 152, 150, 154, 148, 151, 151, 150],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    fig = figures.fairway_dispersion(shots)["figure"]
    assert gap_bands(fig) == []
    assert gap_shapes(fig) == []


def test_shot_dots_carry_side_panel_payload():
    """A map click addresses the exact row: customdata is
    [shot_id, report_id, club, session_date, carry, side]."""
    fig = figures.fairway_dispersion(two_club_shots())["figure"]
    traces = [t for t in fig["data"] if t.get("mode") == "markers"
              and t.get("customdata")]
    assert traces, "shot traces must carry customdata"
    for t in traces:
        for point in t["customdata"]:
            shot_id, report_id, club, date, carry, side = point
            assert shot_id and report_id
            assert club in ("7 Iron", "50 Wedge") and report_id == "r-1"
            assert date == "2026-12-01"
            assert isinstance(carry, float) and isinstance(side, float)
    # circle overlays are not clickable shot dots: no customdata there
    assert all("customdata" not in t for t in fig["data"]
               if (t.get("name") or "").endswith("σ"))

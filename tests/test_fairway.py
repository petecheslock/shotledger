import pandas as pd

from shotledger import figures

PANEL_WIDTH = figures.PANEL_WIDTH_PX


def assert_square_axes(layout):
    """The rendered plot area (canvas minus margins) must have equal px/yd
    on both axes: x range / plot width == y range / plot height, within the
    rounding of the layout height."""
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    plot_h = layout["height"] - figures._FIG_MARGIN_V
    tol = ((x1 - x0) / figures.PLOT_WIDTH_PX
           + (y1 - y0) / plot_h) * 0.6 / plot_h
    span = x1 - x0
    s = min(figures.BASE_PX_PER_YARD, figures.PLOT_WIDTH_PX / span)
    if min(span, y1 - y0) <= figures.MIN_FIG_HEIGHT / s + 1e-6:
        # short window: the MIN floor sets the height, so the y ratio is
        # side/MIN (by design) while the x ratio stays window/plot-width
        assert abs((y1 - y0) / plot_h - (y1 - y0) / figures.MIN_FIG_HEIGHT) <= tol
    else:
        assert abs((x1 - x0) / figures.PLOT_WIDTH_PX - (y1 - y0) / plot_h) <= tol


def make_shots(club, carries, sides):
    return pd.DataFrame({
        "club": [club] * len(carries),
        "carry_yd": carries,
        "carry_side_yd": sides,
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


def test_tabs_list_has_all_first_then_clubs_by_carry_desc():
    result = figures.fairway_dispersion(two_club_shots())
    assert result["tabs"] == ["all", "7 Iron", "50 Wedge"]
    assert set(result["figures"]) == {"all", "7 Iron", "50 Wedge"}


def test_single_club_view_has_25_yd_fairway_centered_on_centerline():
    result = figures.fairway_dispersion(make_shots("7 Iron", [150] * 10, [0] * 10))
    fig = result["figures"]["7 Iron"]
    fairways = find_shapes(fig, type="rect")
    assert fairways, "expected a fairway rectangle"
    fairway = fairways[0]
    assert fairway["y0"] == -12.5
    assert fairway["y1"] == 12.5
    lines = find_shapes(fig, type="line")
    centerlines = [ln for ln in lines if ln["y0"] == 0 and ln["y1"] == 0]
    assert centerlines, "expected a centerline at y=0"


def test_single_club_view_shots_and_average_marker():
    result = figures.fairway_dispersion(make_shots("7 Iron", [150] * 10, [0] * 10))
    fig = result["figures"]["7 Iron"]
    marker_traces = [t for t in fig["data"] if t.get("mode") == "markers"]
    assert sum(len(t["x"]) for t in marker_traces) >= 11  # 10 shots + avg
    assert any(t["marker"].get("symbol") == "x" for t in marker_traces)


def circles_of(fig):
    return [t for t in fig["data"] if t.get("name", "").endswith(("68%", "95%"))]


def test_95_and_68_overlays_match_pattern_shape_not_wider_axis_circles():
    """A circle at max(LR,FB)·k is wildly taller than the shot pattern when
    front/back σ dominates; the overlays must follow the per-axis shape.
    Rotated map: carry is x (horizontal), side is y."""
    shots = make_shots("6 Iron", list(range(100, 140, 2)) * 2, [0.0] * 40)  # σ≈11.7 yd carry, 0 side
    fig = figures.fairway_dispersion(shots)["figures"]["6 Iron"]
    e95 = next(t for t in circles_of(fig) if t["name"].endswith("95%"))
    e68 = next(t for t in circles_of(fig) if t["name"].endswith("68%"))
    for e, lo, hi in ((e95, 44, 48), (e68, 21, 25)):
        assert max(e["y"]) - min(e["y"]) <= 1.0  # no side height to show
        assert lo <= max(e["x"]) - min(e["x"]) <= hi  # matches the carry spread's σ scale


def test_circles_are_real_scatter_geometry_not_dropped_path_traces():
    """Regression: circle traces carried geometry only in a `path` attribute
    with x/y empty — Plotly silently renders nothing for that on scatter
    traces, so no circles appeared on the page despite the JSON looking right."""
    result = figures.fairway_dispersion(two_club_shots())
    for key in ("7 Iron", "all"):
        circles = circles_of(result["figures"][key])
        assert circles
        for t in circles:
            assert t["type"] == "scatter"
            assert len(t["x"]) >= 32 and len(t["y"]) == len(t["x"])


def test_single_club_tab_shows_own_68_and_95_circles():
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figures"]["7 Iron"]
    circles = circles_of(fig)
    assert sorted(t["name"] for t in circles) == ["7 Iron 68%", "7 Iron 95%"]
    assert all(t["legendgroup"] and t["showlegend"] for t in circles)


def test_all_clubs_overlay_has_two_toggleable_circles_per_club():
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figures"]["all"]
    circles = circles_of(fig)
    assert len(circles) == 4, "expected a 68% and a 95% circle per club"
    for club in ("7 Iron 95%", "7 Iron 68%", "50 Wedge 95%", "50 Wedge 68%"):
        matches = [t for t in circles if t["name"] == club]
        assert matches, f"missing circle trace: {club}"
        assert matches[0].get("legendgroup"), f"{club} must be toggleable via legendgroup"


def test_all_clubs_shows_gap_band_between_disjoint_clubs():
    result = figures.fairway_dispersion(two_club_shots())
    fig = result["figures"]["all"]
    bands = gap_bands(fig)
    assert len(bands) == 1
    assert "gap" in bands[0]["text"]
    assert len(gap_shapes(fig)) == 1


def test_all_view_covers_every_club_circle_and_stays_equal_scale():
    """The coverage view must frame each club's 95% ellipse (its whole point)
    while keeping pixels-per-yard equal on both axes. Two clubs 50 yd apart:
    ellipse extent 93…157 (64 yd) exceeds the 60 yd window, which must expand
    rather than clip the ellipses or break the equal scale."""
    result = figures.fairway_dispersion(two_club_shots())
    layout = result["figures"]["all"]["layout"]
    x0, x1 = layout["xaxis"]["range"]  # carry
    y0, y1 = layout["yaxis"]["range"]  # side
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).to_dict("records")
    lo = min(r["avg_carry_yd"] - r["semi_y_95"] for r in zone)
    hi = max(r["avg_carry_yd"] + r["semi_y_95"] for r in zone)
    assert x0 <= lo and x1 >= hi
    assert_square_axes(layout)


def test_height_derives_from_side_span_at_fixed_scale():
    """Grain paper: the plot is a square window scaled at px/yd, so a
    degenerate side span still gets a MIN_FIG_HEIGHT-tall panel (side axis
    padded), and a tall side span grows the height at the same scale."""
    shots = make_shots("7 Iron", [150] * 10, [0] * 10)  # degenerate: no side spread
    layout = figures.fairway_dispersion(shots)["figures"]["7 Iron"]["layout"]
    assert layout["height"] >= figures.MIN_FIG_HEIGHT
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    assert y1 - y0 >= 1  # a degenerate side span still renders a real band
    # proportional ranges at the panel width, with the window snug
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
    layout = figures.fairway_dispersion(shots)["figures"]["all"]["layout"]
    span = layout["xaxis"]["range"][1] - layout["xaxis"]["range"][0]
    px_per_yd = figures.PLOT_WIDTH_PX / span  # design scale (width-fill bound)
    assert px_per_yd <= figures.BASE_PX_PER_YARD + 1e-9
    assert span * px_per_yd <= figures.PLOT_WIDTH_PX + 1e-6


def test_axes_rotated_carry_on_x_side_on_y():
    shots = make_shots("7 Iron", [150] * 10, [0] * 10)
    layout = figures.fairway_dispersion(shots)["figures"]["7 Iron"]["layout"]
    assert "Carry" in layout["xaxis"]["title"]
    assert "Side" in layout["yaxis"]["title"]
    shot = figures.fairway_dispersion(shots)["figures"]["7 Iron"]["data"][0]
    assert shot["x"] and abs(shot["x"][0] - 150) < 1  # carry on x
    assert shot["y"] and abs(shot["y"][0]) < 1  # side on y


def test_carry_axis_hugs_data_with_20_yd_slack():
    """The map must frame what it draws (shots ∪ 95% zones of the clubs in
    view) plus exactly 20 yd slack on each carry end — no dead scale from 0
    to the first club. The all view uses both clubs, each tab only its own."""
    from shotledger.dispersion import aim_zone

    result = figures.fairway_dispersion(two_club_shots())
    zone = aim_zone(two_club_shots()).to_dict("records")

    def extent(shots_df, clubs):
        rows = [r for r in zone if r["club"] in clubs]
        lo = min(min(r["avg_carry_yd"] - r["semi_y_95"] for r in rows),
                 float(shots_df["carry_yd"].min()))
        hi = max(max(r["avg_carry_yd"] + r["semi_y_95"] for r in rows),
                 float(shots_df["carry_yd"].max()))
        return lo, hi

    shots = two_club_shots()
    for key, club_rows, clubs in [("all", shots, {"7 Iron", "50 Wedge"}),
                                  ("7 Iron", shots[shots["club"] == "7 Iron"], {"7 Iron"}),
                                  ("50 Wedge", shots[shots["club"] == "50 Wedge"], {"50 Wedge"})]:
        lo, hi = extent(club_rows, clubs)
        x0, x1 = result["figures"][key]["layout"]["xaxis"]["range"]
        assert abs(x0 - (lo - 20)) < 0.01, f"{key}: expected {lo - 20}, got {x0}"
        assert abs(x1 - (hi + 20)) < 0.01, f"{key}: expected {hi + 20}, got {x1}"


def test_equal_scale_height_keeps_clusters_fully_in_view():
    """Rotated: the carry spread runs across the wide x axis, so all shots of a
    club stay framed and both axes share one px/yd scale (no more squashing)."""
    shots = pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    result = figures.fairway_dispersion(shots)
    layout = result["figures"]["7 Iron"]["layout"]
    club = shots[shots["club"] == "7 Iron"]
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    assert x0 <= club["carry_yd"].min() and x1 >= club["carry_yd"].max()  # club fully in view
    assert_square_axes(layout)
    all_layout = result["figures"]["all"]["layout"]
    ax0, ax1 = all_layout["xaxis"]["range"]
    ay0, ay1 = all_layout["yaxis"]["range"]
    assert_square_axes(all_layout)


def test_all_view_stays_equal_scale_for_extreme_carry_spread():
    """Even if clusters are farther apart than the window, the equal px/yd
    scale must survive: ranges may expand but never rescale the axes."""
    shots = pd.concat([
        make_shots("Driver", [250, 252, 248, 251, 249, 253, 247, 250, 250, 249],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("50 Wedge", [100, 102, 98, 101, 99, 103, 97, 100, 100, 99],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    layout = figures.fairway_dispersion(shots)["figures"]["all"]["layout"]
    x0, x1 = layout["xaxis"]["range"]
    y0, y1 = layout["yaxis"]["range"]
    assert_square_axes(layout)
    assert x1 >= 250 + 20  # driver shots framed with slack, not clipped


def test_gap_band_label_states_bounds():
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).set_index("club")
    lo = zone.loc["50 Wedge", "avg_carry_yd"] + zone.loc["50 Wedge", "semi_y_95"]
    hi = zone.loc["7 Iron", "avg_carry_yd"] - zone.loc["7 Iron", "semi_y_95"]
    result = figures.fairway_dispersion(two_club_shots())
    text = [a["text"] for a in result["figures"]["all"]["layout"]["annotations"]
            if "gap" in a.get("text", "")][0]
    assert f"{lo:.0f}–{hi:.0f} yd" in text


def test_ring_labels_are_spaced_at_least_50_yd_apart():
    """At the rotated map's px/yd scale, labels on every 25 yd ring collide;
    only every other ring gets one."""
    result = figures.fairway_dispersion(two_club_shots())
    for key in ("all", "7 Iron"):
        texts = [a["text"] for a in result["figures"][key]["layout"]["annotations"]
                 if a["text"].endswith(" yd") and "gap" not in a["text"]]
        vals = sorted(int(t.split()[0]) for t in texts)
        assert vals, "expected ring labels"
        assert all(b - a >= 50 for a, b in zip(vals, vals[1:]))


def test_carry_axis_ticks_yield_to_ring_labels():
    """The ring labels below the plot are the distance readout; Plotly's own
    x ticks land on top of them and render as '1a20yd' garbage."""
    result = figures.fairway_dispersion(two_club_shots())
    for key in ("all", "7 Iron"):
        assert result["figures"][key]["layout"]["xaxis"].get("showticklabels") is False


def test_gap_band_is_a_vertical_stripe_between_the_clusters():
    from shotledger.dispersion import aim_zone

    zone = aim_zone(two_club_shots()).set_index("club")
    lo = zone.loc["50 Wedge", "avg_carry_yd"] + zone.loc["50 Wedge", "semi_y_95"]
    hi = zone.loc["7 Iron", "avg_carry_yd"] - zone.loc["7 Iron", "semi_y_95"]
    band = gap_shapes(figures.fairway_dispersion(two_club_shots())["figures"]["all"])[0]
    assert abs(band["x0"] - lo) < 0.01 and abs(band["x1"] - hi) < 0.01
    assert band["y0"] == -1 and band["y1"] == 1 and band["yref"] == "paper"


def test_68_circles_are_darker_than_95_circles():
    import colorsys

    def lightness(hex_color):
        r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        return colorsys.rgb_to_hls(r, g, b)[1]

    result = figures.fairway_dispersion(two_club_shots())
    traces = {t["name"]: t["line"]["color"] for t in circles_of(result["figures"]["all"])}
    assert lightness(traces["7 Iron 68%"]) < lightness(traces["7 Iron 95%"])


def test_all_clubs_no_gap_band_when_circles_overlap():
    shots = pd.concat([
        make_shots("7 Iron", [150, 152, 148, 151, 149, 153, 147, 150, 150, 149],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
        make_shots("8 Iron", [151, 153, 149, 152, 150, 154, 148, 151, 151, 150],
                   [0, 2, -2, 1, -1, 3, -3, 0, 1, -1]),
    ], ignore_index=True)
    result = figures.fairway_dispersion(shots)
    fig = result["figures"]["all"]
    assert gap_bands(fig) == []
    assert gap_shapes(fig) == []

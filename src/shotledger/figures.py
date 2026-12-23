"""Plotly figure builders for the web dashboard (plain JSON-able dicts)."""

import math
from datetime import date

import pandas as pd

from .clubs import sort_clubs
from .dispersion import landing_pairs
from .gapping import CENTRE_RADIUS_MM
from .stats import CARRY_BAND_MIN_SHOTS, carry_summary


def _clubs_in_longest_order(shots):
    """The clubs present in `shots`, longest club first — the lane, trace,
    tab and palette order shared by every figure below."""
    return [] if shots.empty else sort_clubs(list(shots["club"].unique()))


def _scatter(x, y, **style):
    point = {
        "type": "scatter", "mode": "markers", "x": list(map(_num, x)),
        "y": list(map(_num, y)),
        "marker": {"size": 9, "opacity": 0.75,
                   "color": style.pop("color", "#1f6fb2")},
    }
    point.update(style)
    return point


def _num(v):
    """A plot-ready number, or None for anything that isn't finite.

    Figures are embedded via Jinja `|tojson`, which would write NaN/Infinity
    as bare tokens — valid JavaScript but invalid JSON, so they break the
    moment a payload is parsed rather than evaluated. None becomes `null`,
    which is also Plotly's documented way to leave a gap in a line.
    """
    try:
        value = round(float(v), 2)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def distance_box(shots) -> dict:
    """Per-club carry lanes: every finite shot, observed range and robust summary.

    The old box plot made quartiles look authoritative for a handful of shots.
    These lanes instead keep the observations as the primary evidence.  The
    optional p20–p80 band is deliberately withheld below 20 finite carries;
    Typical carry is shown from five, matching the table's small-sample note.
    """
    summary = carry_summary(shots)
    summary = summary[summary["carry_shots"] > 0]
    if summary.empty:
        return _empty_figure("No finite carry measurements.")
    clubs = summary["club"].tolist()
    palette = _club_palette(max(1, len(clubs)))
    traces = []
    annotations = []
    lane_height = 88
    for index, (club, color) in enumerate(zip(clubs, palette)):
        row = summary[summary["club"] == club].iloc[0]
        y = len(clubs) - index - 1
        # A deterministic symmetric jitter keeps repeated/equal carries visible
        # without requiring a random seed or changing the underlying data.
        carries = row["carries"]
        n = len(carries)
        offsets = [0.0 if n == 1 else ((i % 5) - 2) * 0.105 for i in range(n)]
        dot_y = [y + offset for offset in offsets]
        traces.append({
            "type": "scatter", "mode": "lines", "name": f"{club} observed range",
            "legendgroup": club, "showlegend": False, "hoverinfo": "skip",
            "x": [_num(row["shortest"]), _num(row["longest"])], "y": [y - 0.27, y - 0.27],
            "line": {"color": color, "width": 5},
        })
        if row["show_band"]:
            band_opacity = 0.12 + 0.08 * min(1.0, (n - CARRY_BAND_MIN_SHOTS) / 20)
            traces.append({
                "type": "scatter", "mode": "lines", "name": f"{club} p20–p80",
                "legendgroup": club, "showlegend": False, "hoverinfo": "skip",
                "x": [_num(row["carry_p20"]), _num(row["carry_p80"]),
                      _num(row["carry_p80"]), _num(row["carry_p20"]), _num(row["carry_p20"])],
                "y": [y - 0.19, y - 0.19, y + 0.19, y + 0.19, y - 0.19],
                "fill": "toself", "fillcolor": color,
                "opacity": band_opacity,
                "line": {"color": color, "width": 1.5},
            })
        traces.append({
            "type": "scatter", "mode": "markers", "name": club,
            "legendgroup": club, "showlegend": False,
            "x": list(map(_num, carries)), "y": list(map(_num, dot_y)),
            "marker": {"size": 8 if n < 20 else 7, "color": color, "opacity": 0.72},
            # Shot identity is retained for the shared shot-detail side panel.
            "customdata": [[shot_id, report_id, club, _num(value)]
                           for shot_id, report_id, value in zip(
                               row["shot_ids"], row["report_ids"], carries)],
            "hovertemplate": "%{customdata[2]}: %{customdata[3]:.1f} yd carry<extra></extra>",
        })
        if row["show_typical"]:
            typical = _num(row["typical_carry"])
            # Keep the tick above the dots so it remains distinguishable when
            # the trimmed mean coincides with one of the observed carries.
            traces.append({
                "type": "scatter", "mode": "lines+markers", "name": f"{club} Typical carry",
                "legendgroup": club, "showlegend": False,
                "x": [typical, typical], "y": [y - 0.29, y + 0.29],
                "line": {"color": "#172b3a", "width": 6},
                "marker": {"size": 18, "symbol": "line-ns", "color": "#172b3a"},
                "hovertemplate": f"Typical carry: {typical:.1f} yd<extra></extra>",
            })
        # Direct labels make the key values readable without hover, including
        # on narrow screens where a legend or tooltip is easy to miss.
        annotations.extend([
            {"xref": "x", "yref": "y", "x": _num(row["shortest"]), "y": y - 0.36,
             "text": f"short {row['shortest']:.1f}", "showarrow": False,
             "font": {"size": 13, "color": color}, "xanchor": "left"},
            {"xref": "x", "yref": "y", "x": _num(row["longest"]), "y": y - 0.36,
             "text": f"long {row['longest']:.1f}", "showarrow": False,
             "font": {"size": 13, "color": color}, "xanchor": "right"},
        ])
        if row["show_typical"]:
            annotations.append({
                "xref": "x", "yref": "y", "x": _num(row["typical_carry"]), "y": y + 0.52,
                "text": f"Typical {row['typical_carry']:.1f}", "showarrow": False,
                "font": {"size": 13, "color": "#172b3a"}, "xanchor": "center",
            })
        if row["show_band"]:
            annotations.extend([
                {"xref": "x", "yref": "y", "x": _num(row["carry_p20"]), "y": y + 0.36,
                 "text": f"p20 {row['carry_p20']:.1f}", "showarrow": False,
                 "font": {"size": 9, "color": color}, "xanchor": "right"},
                {"xref": "x", "yref": "y", "x": _num(row["carry_p80"]), "y": y + 0.36,
                 "text": f"p80 {row['carry_p80']:.1f}", "showarrow": False,
                 "font": {"size": 9, "color": color}, "xanchor": "left"},
            ])
    height = max(220, lane_height * len(clubs) + 105)
    return {
        "data": traces,
        "layout": {
            "height": height,
            "margin": {"l": 145, "r": 35, "t": 45, "b": 65},
            "xaxis": {"title": "Carry (yd)", "zeroline": False, "gridcolor": "#edf1f4"},
            "yaxis": {"tickmode": "array", "tickvals": list(range(len(clubs))),
                      "ticktext": [f"{club} ({int(summary[summary['club'] == club].iloc[0]['carry_shots'])})"
                                   for club in reversed(clubs)],
                      "range": [-0.85, len(clubs) - 0.15], "showgrid": False},
            "annotations": annotations, "showlegend": False,
            "paper_bgcolor": "#fff", "plot_bgcolor": "#fff",
        },
        "config": {"displaylogo": False, "responsive": True},
    }


def _empty_figure(message="No shots with both carry and side measurements."):
    return {"data": [], "layout": {
        "height": 240, "xaxis": {"visible": False}, "yaxis": {"visible": False},
        "annotations": [{"text": message,
                         "xref": "paper", "yref": "paper", "x": 0.5, "y": 0.5,
                         "showarrow": False}]},
        "config": {"displaylogo": False, "responsive": True}}


def dispersion_scatter(shots) -> dict:
    """Landing scatter, one toggleable trace per club; x = side, y = carry."""
    shots = landing_pairs(shots)
    if shots.empty:
        return _empty_figure()
    traces = []
    for club in _clubs_in_longest_order(shots):  # legend follows club order
        g = shots[shots["club"] == club]
        mean_x = float(g["carry_side_yd"].mean())
        mean_y = float(g["carry_yd"].mean())
        traces.append({
            "type": "scatter", "mode": "markers", "name": club, "legendgroup": club,
            "x": list(map(_num, g["carry_side_yd"])), "y": list(map(_num, g["carry_yd"])),
            "marker": {"size": 10, "opacity": 0.75},
            "customdata": [[s["club"], _num(s["carry_yd"]), _num(s["carry_side_yd"])]
                           for _, s in g.iterrows()],
            "hovertemplate": "%{customdata[1]} yd, %{customdata[2]} side<extra>%{fullData.name}</extra>",
        })
        traces.append({
            "type": "scatter", "mode": "markers", "name": f"{club} avg", "legendgroup": club,
            "showlegend": False, "x": [round(mean_x, 2)], "y": [round(mean_y, 2)],
            "marker": {"size": 16, "symbol": "x", "color": "#000"},
        })
    layout = {"height": 480, "margin": {"l": 60, "r": 20, "t": 40, "b": 45},
              "xaxis": {"title": "Side (yd)  − left / + right"},
              "yaxis": {"title": "Carry (yd)"},
              "shapes": [{"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1,
                          "yref": "paper", "line": {"color": "#888", "dash": "dash"}}],
              "legend": {"orientation": "h", "y": 1.12}, "paper_bgcolor": "#fff"}
    return {"data": traces, "layout": layout, "config": {"displaylogo": False, "responsive": True}}


def club_session_scatters(shots) -> dict:
    """One annotation panel per session: landing spots of a single club.

    Uses facets via yoffset-free simple approach: sessions become separate
    traces and the caller renders one div per session; here we return a dict
    keyed by session date.
    """
    figures = {}
    for date, g in shots.groupby("session_date"):
        g = landing_pairs(g)
        if g.empty:
            figures[str(date)] = _empty_figure()
            continue
        traces = [{
            "type": "scatter", "mode": "markers", "name": "shots",
            "x": list(map(_num, g["carry_side_yd"])), "y": list(map(_num, g["carry_yd"])),
            "marker": {"size": 10, "opacity": 0.75, "color": "#c0392b"},
            "hovertemplate": "%{y} yd, %{x} side<extra></extra>",
        }, {
            "type": "scatter", "mode": "markers", "name": "avg", "showlegend": False,
            "x": [round(float(g["carry_side_yd"].mean()), 2)],
            "y": [round(float(g["carry_yd"].mean()), 2)],
            "marker": {"size": 16, "symbol": "x", "color": "#000"},
        }]
        layout = {"height": 300, "margin": {"l": 55, "r": 15, "t": 30, "b": 40},
                  "title": {"text": f"Session {date}", "font": {"size": 14}},
                  "xaxis": {"title": "Side (yd)"}, "yaxis": {"title": "Carry (yd)"},
                  "shapes": [{"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1,
                              "yref": "paper", "line": {"color": "#888", "dash": "dash"}}],
                  "showlegend": False, "paper_bgcolor": "#fff"}
        figures[str(date)] = {"data": traces, "layout": layout,
                              "config": {"displaylogo": False, "staticPlot": False, "responsive": True}}
    return figures


# Sample-hole scenery for the landing map, from course-architecture data:
# the USGA's mapping study puts the average US putting green at ~5,500 sq ft
# (USGA Green Section Record), and mapped municipal/mid-market courses run
# ~27 yd deep × ~24 yd wide — an ellipse of those axes gives that area.
GREEN_DEPTH_YD, GREEN_WIDTH_YD = 28.0, 25.0
# Fringe/collar is typically 3–15 ft; the 5 yd of side rough matches the
# sample fairway map's rough padding (SIDE_PAD_YD).
GREEN_FRINGE_YD = 3.0
# A par-4 green sits ~65 yd in front of a bogey golfer's drive landing zone
# (USGA course-rating procedure); the corridor is fairway-width, 30 yd.
FAIRWAY_RUN_YD, FAIRWAY_WIDTH_YD = 65.0, 30.0
# The landing map's shared view: the green plus this much margin, so the
# green fills the canvas instead of drowning in it (a driver's full 2σ
# ellipse shown at a scale where the green reads was ~130 yd across — the
# green became a postage stamp). Misses beyond the window still exist — the
# window's annotation says what fraction of the selected club's shots it
# actually holds.
GREEN_VIEW_MARGIN_YD = 6.0


def landing_overlay(shots, zones="68", mode="all", context_shots=None) -> dict:
    """'Where your shots actually land': ONE sample hole, ONE club at a time.

    Drawing every club's sample green on one map turned into a wall of
    overlapping ovals (and layout shapes have no visibility API, so club
    toggles could not hide them). Instead the map holds a single green,
    drawn to scale so dispersion has a target to read against, and the
    panel's club chips pick which club's pattern rides on it. The y scale is
    RELATIVE — "yd behind / past your center distance" — so every club's
    pattern lands on the same green, and the shared window is sized to the
    green plus a margin (framed on the longest club, the widest pattern) so
    the green FILLS the map: switching clubs never moves a pixel, and
    patterns stay directly comparable. A driver's 2σ ellipse may spill past
    the window — the green is the reference, ellipses can bleed; shots
    clipped vertically are reported in a corner note.

    Per club (all in its legendgroup, one shared colour): the shots, an X
    on the robust centre of pattern, a flag at the pin planted there (that
    is the aim point the tables recommend), its 1σ/2σ ellipses, and its
    aim-window box — the window ships as a faint FILL trace named
    `"{club} window"` (traces toggle; layout shapes don't). The scenery —
    fairway corridor, fringe ring, putting surface, target line — is fixed.

    ``mode`` is the shared strike toggle: "all" (default) plots every shot
    with both coordinates; "centre" plots only centre strikes (the 16 mm
    radial definition shared with Gapping and Impact).  In centre mode the
    map SHIFTS on the centre strike's own average carry — the pin is where
    good contact sits — and, when ``context_shots`` supplies the wider
    all-shot set, each club also ships a faint, hidden-by-default
    "{club} all shots" trace plus a grey "all shots" marker showing the
    all-shot middle and median.  One toggle click replaces the pattern
    rather than stacking another σ model on it, and the context is always
    the same shot set the all-shots view draws.  The context traces share
    the club's legendgroup, so they follow club selection; the JS solo
    painter reveals them from their names (suffix "all shots").

    Zone toggles reuse the overview map's pref: "68" draws the 1σ ellipse,
    "95" the 2σ one, "both"/"none" either side of those; the hidden set
    stays one legend click away.

    x = side (yd, − left / + right), y = relative carry, equal px/yd on
    both axes so σ shapes keep their true shape.
    """
    from .dispersion import aim_window, aim_zone

    if zones not in ("68", "95", "both", "none"):
        raise ValueError(f"Unknown zones {zones!r} (use 68|95|both|none)")
    if mode not in ("centre", "all"):
        raise ValueError(f"Unknown mode {mode!r} (use centre|all)")
    show95 = zones in ("95", "both")
    show68 = zones in ("68", "both")
    shots = landing_pairs(shots)
    if mode == "centre" and not shots.empty:
        from .dispersion import centre_strike_mask

        shots = shots[centre_strike_mask(shots)]
    if shots.empty:
        return {"clubs": [], "figure": _empty_figure(), "zones": zones,
                "kind": "landing", "mode": mode, "default": None,
                "centre_radius_mm": CENTRE_RADIUS_MM}
    # The all-shot reference pattern, drawn faintly under the centre strikes
    # so "how does good contact differ?" answers itself on the map.
    context = landing_pairs(context_shots) if mode == "centre" and context_shots is not None \
        else pd.DataFrame()
    clubs = _clubs_in_longest_order(shots)
    palette = _club_palette(len(clubs))
    zone = {r["club"]: r for r in aim_zone(shots).to_dict("records")}
    win = {r["club"]: r for r in aim_window(shots).to_dict("records")}

    data = []
    shot_lo, shot_hi, win_lo, win_hi = {}, {}, {}, {}
    for club, color in zip(clubs, palette):
        # only the default (longest) club ships visible; the rest wait in
        # their legendgroup, one chip-click away
        vis_club = club == max(clubs, key=lambda c: zone[c]["avg_carry_yd"])
        g = shots[shots["club"] == club]
        z, w = zone[club], win[club]
        cx = z["aim_side_robust_yd"]  # robust centre: aim here
        # every club rides the one green at y = 0: its shots shifted so the
        # (mode's) average carry sits on the pin, which turns y into "short /
        # long of your center distance" and lets wedges and drivers share
        # the map
        shift = float(z["avg_carry_yd"])
        xs = list(map(_num, g["carry_side_yd"]))
        ys = [round(float(v) - shift, 2) for v in g["carry_yd"]]
        shot_lo[club], shot_hi[club] = min(ys), max(ys)
        win_lo[club], win_hi[club] = (round(w["carry_short_yd"] - shift, 2),
                                      round(w["carry_long_yd"] - shift, 2))
        data.append({  # the aim window as a faint fill: one real yard box,
                      # not a model — and a trace, so club selection can hide it
            "type": "scatter", "mode": "lines", "name": f"{club} window",
            "legendgroup": club, "showlegend": False, "hoverinfo": "skip",
            "visible": True if vis_club else "legendonly",
            "x": [w["side_left_yd"], w["side_right_yd"], w["side_right_yd"],
                  w["side_left_yd"], w["side_left_yd"]],
            "y": [win_lo[club]] * 2 + [win_hi[club]] * 2 + [win_lo[club]],
            "fill": "toself", "fillcolor": "rgba(22,160,133,0.10)",
            "line": {"color": "rgba(22,160,133,0.5)", "width": 1.5},
        })
        for semi_x, semi_y, set_name, col, width, dash, vis in (
                (z["semi_x_95"], z["semi_y_95"], "95", "#e67e22", 1.5, "dash", show95),
                (z["semi_x_68"], z["semi_y_68"], "68", "#2980b9", 1.75, None, show68)):
            if len(g) >= 2:
                data.append(_ellipse_trace(cx, 0, semi_x, semi_y, club=club, zone=set_name,
                                           color=col, width=width, dash=dash, visible=vis and vis_club))
        data.append({  # the pin this club throws darts at
            "type": "scatter", "mode": "markers", "name": f"{club} pin",
            "legendgroup": club, "showlegend": False,
            "visible": True if vis_club else "legendonly",
            "x": [cx], "y": [0],
            "marker": {"size": 13, "symbol": "flag", "color": "#2c3e50"},
            "hovertemplate": "pin (your center of pattern)<extra></extra>",
        })
        data.append({
            "type": "scatter", "mode": "markers", "name": f"{club} centre",
            "legendgroup": club, "showlegend": False, "hoverinfo": "skip",
            "visible": True if vis_club else "legendonly",
            "x": [cx], "y": [0],
            "marker": {"size": 15, "symbol": "x", "color": "#000"},
        })
        if not context.empty:
            cg = context[context["club"] == club]
            if len(cg):
                # the all-shot middle, shifted onto the same centre-strike
                # pin: where every shot settles relative to good contact
                all_side = float(cg["carry_side_yd"].mean())
                all_carry = float(cg["carry_yd"].median())
                data.append({
                    "type": "scatter", "mode": "markers",
                    "name": f"{club} all shots", "legendgroup": club,
                    "showlegend": False, "visible": False,
                    "x": [round(all_side, 2)], "y": [round(all_carry - shift, 2)],
                    "marker": {"size": 16, "symbol": "circle-open-dot",
                               "color": "#66788a"},
                    "hovertemplate": "all shots: %{y} yd of centre distance, "
                                     "%{x} side<extra></extra>",
                })
        data.append({
            "type": "scatter", "mode": "markers", "name": club,
            "legendgroup": club, "showlegend": True,
            "visible": True if vis_club else "legendonly",
            "x": xs, "y": ys,
            "marker": {"size": 10, "opacity": 0.75, "color": color},
            "customdata": [[r["shot_id"], r["report_id"], club,
                            _num(r["carry_yd"]), _num(r["carry_side_yd"])]
                           for _, r in g.iterrows()],
            "hovertemplate": "%{customdata[2]}: %{customdata[3]} yd carry, "
                             "%{customdata[4]} side<extra></extra>",
        })
        if not context.empty:
            cg = context[context["club"] == club]
            if len(cg):
                # faint every-shot scatter: identical geometry to the
                # all-shots mode map, so the toggle swaps patterns in place
                data.append({
                    "type": "scatter", "mode": "markers",
                    "name": f"{club} all shots", "legendgroup": club,
                    "showlegend": False, "visible": False,
                    "x": list(map(_num, cg["carry_side_yd"])),
                    "y": [round(float(v) - shift, 2) for v in cg["carry_yd"]],
                    "marker": {"size": 7, "opacity": 0.35,
                               "color": "#90a4b5"},
                    "customdata": [[r["shot_id"], r["report_id"], club,
                                    _num(r["carry_yd"]), _num(r["carry_side_yd"])]
                                   for _, r in cg.iterrows()],
                    "hovertemplate": "%{customdata[2]} (all shots): %{customdata[3]} "
                                     "yd carry, %{customdata[4]} side<extra></extra>",
                })

    # ONE fixed window for every club (selecting only shows/hides traces, so
    # the map never re-scales) sized to the GREEN plus a small margin, not to
    # every club's 2σ extent: framed on the widest club's σ ellipse the green
    # shrank to a postage stamp. The longest club's shots dominate the y
    # spread, so the window covers them plus the whole green; shorter clubs
    # sit inside it. A driver's 2σ ellipse may spill past the edges — the
    # green is the reference, the ellipses can bleed — and the window's own
    # containment % is annotated when a club's pattern spills out.
    # Context shots widen the frame when they reach further than the primary
    # pattern, so revealing the faint set never clips dots.
    pad = GREEN_VIEW_MARGIN_YD
    long_club = max(clubs, key=lambda c: zone[c]["avg_carry_yd"])  # widest pattern
    edge_clubs = list(clubs)
    frame = dict(win)          # side extremes per club, in yd from the target
    frame_lo, frame_hi = dict(shot_lo), dict(shot_hi)
    if not context.empty:
        for club in _clubs_in_longest_order(context):
            cg = context[context["club"] == club]
            # context dots shift on the same pin as the club's centre strikes
            # (clubs only present in the context use their own mean carry)
            shift = zone[club]["avg_carry_yd"] if club in zone \
                else float(cg["carry_yd"].mean())
            edge_clubs.append(club)
            frame[club] = {"side_left_yd": float(cg["carry_side_yd"].min()),
                           "side_right_yd": float(cg["carry_side_yd"].max())}
            frame_lo[club] = round(float(cg["carry_yd"].min()) - shift, 2)
            frame_hi[club] = round(float(cg["carry_yd"].max()) - shift, 2)
    x_half = max(GREEN_WIDTH_YD / 2 + GREEN_FRINGE_YD,
                 max(max(abs(frame[c]["side_left_yd"]),
                         abs(frame[c]["side_right_yd"])) for c in edge_clubs)) + pad
    y_top = max(max(frame_hi[c] for c in edge_clubs),
                GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD + pad)
    x_lo, x_hi = -x_half, x_half
    y_lo, y_hi = -max(y_top, GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD + pad), y_top
    # a club's pattern can only exceed the window if it out-drives the
    # longest club (shouldn't happen; a wild session might) — say so rather
    # than silently clipping dots
    spill_notes = []
    for club in clubs:
        outside = shot_hi[club] > y_hi or shot_lo[club] < y_lo
        if outside or win_hi[club] > y_hi or win_lo[club] < y_lo:
            inside = int(((shots["club"] == club) &
                          shots["carry_yd"].sub(zone[club]["avg_carry_yd"])
                          .between(y_lo, y_hi)).sum())
            spill_notes.append(f"{club}: window shows {inside}/{len(shots[shots['club'] == club])} shots")
    # the fairway corridor behind the green, cropped to the visible window
    shapes = [
        {"type": "rect", "x0": -FAIRWAY_WIDTH_YD / 2, "x1": FAIRWAY_WIDTH_YD / 2,
         "y0": y_lo, "y1": -GREEN_DEPTH_YD / 2, "xref": "x", "yref": "y",
         "line": {"width": 0}, "fillcolor": "rgba(76,154,87,0.13)", "layer": "below"},
        {"type": "ellipse",
         "x0": -GREEN_WIDTH_YD / 2 - GREEN_FRINGE_YD,
         "x1": GREEN_WIDTH_YD / 2 + GREEN_FRINGE_YD,
         "y0": -GREEN_DEPTH_YD / 2 - GREEN_FRINGE_YD,
         "y1": GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD,
         "xref": "x", "yref": "y",
         "line": {"width": 0}, "fillcolor": "rgba(76,154,87,0.28)", "layer": "below"},
        {"type": "ellipse",
         "x0": -GREEN_WIDTH_YD / 2, "x1": GREEN_WIDTH_YD / 2,
         "y0": -GREEN_DEPTH_YD / 2, "y1": GREEN_DEPTH_YD / 2,
         "xref": "x", "yref": "y",
         "line": {"color": "rgba(30,110,60,0.6)", "width": 1.5},
         "fillcolor": "rgba(52,140,80,0.33)", "layer": "below"},
        {"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1, "yref": "paper",
         "line": {"color": "#333", "width": 1.5, "dash": "dot"}},
    ]
    layout = {
        "height": 560, "margin": {"l": 55, "r": 20, "t": 50, "b": 60},
        "title": {"text": "One sample hole, one club at a time "
                          "(pick a club above)",
                  "font": {"size": 13}, "x": 0.5, "xanchor": "center"},
        # equal yards-per-pixel on both axes so σ shapes keep their true shape
        "xaxis": {"title": "Side (yd)  − left / + right", "range": [x_lo, x_hi],
                  "scaleanchor": "y", "scaleratio": 1, "zeroline": False},
        # relative: each club's average carry sits at 0, on the green
        "yaxis": {"title": "yd behind / past your center distance",
                  "range": [y_lo, y_hi], "zeroline": False},
        "showlegend": True, "legend": {"orientation": "h", "yanchor": "top",
                                       "y": -0.14, "font": {"size": 11}},
        "paper_bgcolor": "#fff",
        "shapes": shapes,
        "annotations": [
            {"xref": "x", "yref": "y", "x": 0,
             "y": GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD, "yanchor": "bottom",
             "text": "sample green (25 × 28 yd, ~5,400 sq ft — USGA average)",
             "showarrow": False, "font": {"size": 9, "color": "#2e7d4f"}},
        ] + [
            {"xref": "paper", "yref": "paper", "x": 0.99, "y": 1.0,
             "xanchor": "right", "yanchor": "top", "showarrow": False,
             "text": note, "font": {"size": 9, "color": "#b35c00"}}
            for note in spill_notes
        ],
    }
    figure = {"data": data, "layout": layout,
              "config": {"displaylogo": False, "responsive": True}}
    # every trace already sits in relative yards on the one green; the JS
    # single-select only toggles visibility (payload `kind: "landing"`)
    return {"clubs": clubs, "figure": figure, "zones": zones, "kind": "landing",
            "mode": mode, "default": long_club, "centre_radius_mm": CENTRE_RADIUS_MM}


def strike_comparison(shots, club: str) -> dict:
    """One club's landing pattern TWICE: every shot faintly, centre strikes
    solidly, on the same green and the same shift (the centre-strike average
    carry sits at 0).  This answers "how do well-struck shots differ?" as one
    picture — a scatter overlay, not a table of exclusions.

    Returns `{"club", "summary", "figure", "default"}`; `summary` carries the
    side / carry medians of each pattern plus their differences, so the panel
    can state the shift in words next to the map.  Returns None when the club
    has no shots with both coordinates.
    """
    from .dispersion import centre_strike_mask

    pairs = landing_pairs(shots)
    pairs = pairs[pairs["club"] == club] if not pairs.empty else pairs
    if pairs.empty:
        return None
    centre = pairs[centre_strike_mask(pairs)]
    shift = (float(centre["carry_yd"].mean()) if len(centre)
             else float(pairs["carry_yd"].mean()))

    def medians(frame):
        if not len(frame):
            return None, None
        return (round(float(frame["carry_side_yd"].median()), 1),
                round(float(frame["carry_yd"].median()), 1))

    all_side, all_carry = medians(pairs)
    centre_side, centre_carry = medians(centre)
    summary = {
        "club": club,
        "all_shots": len(pairs),
        "centre_shots": len(centre),
        "all_median_side_yd": all_side,
        "all_median_carry_yd": all_carry,
        "centre_median_side_yd": centre_side,
        "centre_median_carry_yd": centre_carry,
        "median_side_diff_yd": (round(centre_side - all_side, 1)
                                if centre_side is not None and all_side is not None else None),
        "median_carry_diff_yd": (round(centre_carry - all_carry, 1)
                                 if centre_carry is not None and all_carry is not None else None),
    }

    data = [{  # every shot, faint: the context the centre strikes sit inside
        "type": "scatter", "mode": "markers", "name": "All shots",
        "x": list(map(_num, pairs["carry_side_yd"])),
        "y": [round(float(v) - shift, 2) for v in pairs["carry_yd"]],
        "marker": {"size": 7, "opacity": 0.35, "color": "#90a4b5"},
        "customdata": [[r["shot_id"], r["report_id"], club,
                        _num(r["carry_yd"]), _num(r["carry_side_yd"])]
                       for _, r in pairs.iterrows()],
        "hovertemplate": "%{customdata[3]} yd carry, %{customdata[4]} side"
                         "<extra>all shots</extra>",
    }]
    if len(centre):
        data.append({  # centre strikes, solid, drawn last (on top)
            "type": "scatter", "mode": "markers", "name": "Centre strikes",
            "x": list(map(_num, centre["carry_side_yd"])),
            "y": [round(float(v) - shift, 2) for v in centre["carry_yd"]],
            "marker": {"size": 10, "opacity": 0.8, "color": "#1f6fb2"},
            "customdata": [[r["shot_id"], r["report_id"], club,
                            _num(r["carry_yd"]), _num(r["carry_side_yd"])]
                           for _, r in centre.iterrows()],
            "hovertemplate": "%{customdata[3]} yd carry, %{customdata[4]} side"
                             "<extra>centre strike</extra>",
        })
        xs, ys = centre_side, 0.0
        data.append({
            "type": "scatter", "mode": "markers", "name": "Centre-strike middle",
            "showlegend": True, "x": [xs], "y": [ys],
            "marker": {"size": 16, "symbol": "x", "color": "#000"},
            "hovertemplate": "centre-strike middle<extra></extra>",
        })
    if all_side is not None:
        data.append({
            "type": "scatter", "mode": "markers", "name": "All-shots middle",
            "showlegend": True, "x": [all_side],
            "y": [round(all_carry - shift, 2)],
            "marker": {"size": 15, "symbol": "circle-open-dot", "color": "#66788a"},
            "hovertemplate": "all-shots middle<extra></extra>",
        })

    all_rel = [round(float(v) - shift, 2) for v in pairs["carry_yd"]]
    pad = GREEN_VIEW_MARGIN_YD
    x_half = max(GREEN_WIDTH_YD / 2 + GREEN_FRINGE_YD,
                 abs(float(pairs["carry_side_yd"].min())),
                 abs(float(pairs["carry_side_yd"].max()))) + pad
    y_top = max(max(all_rel), GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD + pad)
    y_lo = -max(y_top, GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD + pad)
    data = data[::-1]  # the primary pattern first in the legend, scenery last
    shapes = [
        {"type": "ellipse",
         "x0": -GREEN_WIDTH_YD / 2 - GREEN_FRINGE_YD,
         "x1": GREEN_WIDTH_YD / 2 + GREEN_FRINGE_YD,
         "y0": -GREEN_DEPTH_YD / 2 - GREEN_FRINGE_YD,
         "y1": GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD,
         "xref": "x", "yref": "y",
         "line": {"width": 0}, "fillcolor": "rgba(76,154,87,0.28)", "layer": "below"},
        {"type": "ellipse",
         "x0": -GREEN_WIDTH_YD / 2, "x1": GREEN_WIDTH_YD / 2,
         "y0": -GREEN_DEPTH_YD / 2, "y1": GREEN_DEPTH_YD / 2,
         "xref": "x", "yref": "y",
         "line": {"color": "rgba(30,110,60,0.6)", "width": 1.5},
         "fillcolor": "rgba(52,140,80,0.33)", "layer": "below"},
        {"type": "line", "x0": 0, "x1": 0, "y0": 0, "y1": 1, "yref": "paper",
         "line": {"color": "#333", "width": 1.5, "dash": "dot"}},
    ]
    layout = {
        "height": 560, "margin": {"l": 55, "r": 20, "t": 50, "b": 60},
        "title": {"text": f"{club}: every shot vs centre strikes",
                  "font": {"size": 13}, "x": 0.5, "xanchor": "center"},
        "xaxis": {"title": "Side (yd)  − left / + right", "range": [-x_half, x_half],
                  "scaleanchor": "y", "scaleratio": 1, "zeroline": False},
        "yaxis": {"title": "yd behind / past your centre-strike distance",
                  "range": [y_lo, y_top], "zeroline": False},
        "showlegend": True, "legend": {"orientation": "h", "yanchor": "top",
                                       "y": -0.14, "font": {"size": 11}},
        "paper_bgcolor": "#fff", "shapes": shapes,
        "annotations": [
            {"xref": "x", "yref": "y", "x": 0,
             "y": GREEN_DEPTH_YD / 2 + GREEN_FRINGE_YD, "yanchor": "bottom",
             "text": "sample green (25 × 28 yd, ~5,400 sq ft — USGA average)",
             "showarrow": False, "font": {"size": 9, "color": "#2e7d4f"}},
        ],
    }
    return {
        "club": club,
        "summary": summary,
        "figure": {"data": data, "layout": layout,
                   "config": {"displaylogo": False, "responsive": True}},
        "default": None,
    }


FAIRWAY_HALF = 12.5  # sample fairway is 25 yd wide
CARRY_SLACK_YD = 20  # empty yards kept beyond the shortest/longest drawn content
PANEL_WIDTH_PX = 1000  # assumed canvas width for the px/yd scale (panels are ~1000 px)
BASE_PX_PER_YARD = PANEL_WIDTH_PX / 60  # grain-paper scale, shrunk only for very long sets
# The panel has vertical room to spare, so the map grows downward instead of
# padding the side axis: every view renders at this shared height (grown down
# from the old square-window look) rather than one tall and one short per
# club tab. The side range never runs at a smaller px/yd than the carry
# axis — σ circles stay circles — and grows only to the 25-yd fairway plus
# rough (SIDE_PAD_YD), so extra height shows fairway, not stretched space.
FAIRWAY_FIG_HEIGHT = 480
MIN_FIG_HEIGHT = 240  # content floor; a wider window may still grow the figure
SIDE_PAD_YD = 7.5
_FIG_MARGIN_V = 100  # layout margin top + bottom (px)
PLOT_WIDTH_PX = PANEL_WIDTH_PX - 75  # layout margin left + right (px)
_FAIRWAY_FILL = "rgba(76, 154, 87, 0.35)"
_ROUGH_FILL = "rgba(44, 92, 54, 0.18)"
_GAP_FILL = "rgba(230, 126, 34, 0.15)"
_RING_COLOR = "rgba(255, 255, 255, 0.55)"


def _club_palette(n):
    """Visually distinct hex colors, starting at the app's accent blue."""
    import colorsys

    return ["#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(
        (0.567 + 0.83 * i / max(1, n - 1)) % 1.0, 0.47, 0.62)) for i in range(n)]


def _club_hue(club, clubs):
    """(light, dark) hex pair per club: light = 2σ outline, dark = 1σ."""
    import colorsys

    i = clubs.index(club)
    h = (0.567 + 0.83 * i / max(1, len(clubs) - 1)) % 1.0
    light = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, 0.60, 0.62))
    dark = "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, 0.38, 0.62))
    return light, dark


def _ellipse_trace(cx, cy, semi_x, semi_y, *, club, zone, color, width, dash=None, fill="none",
                   visible=True):
    """Per-axis σ ellipse as a closed line trace so legend clicks can toggle
    it (x/y follow the rotated map: x = carry, y = side). A circle at
    max(semi_x, semi_y) would be far wider than the pattern when front/back σ
    dominates. Geometry must live in x/y: a scatter trace with empty x/y
    renders as nothing (verified in the browser). `visible=False` ships the
    trace hidden — in the legend, one click away (see the panel's zone
    controls)."""
    import math

    t = [i * 2 * math.pi / 72 for i in range(73)]
    sigma = "1σ" if zone == "68" else "2σ"
    return {"type": "scatter", "mode": "lines", "name": f"{club} {sigma}",
            "legendgroup": club, "meta": {"zone": zone}, "showlegend": True,
            "hovertemplate": f"{club}: {sigma} per-axis spread<extra></extra>",
            "visible": True if visible else "legendonly",
            "x": [round(cx + semi_x * math.cos(a), 2) for a in t],
            "y": [round(cy + semi_y * math.sin(a), 2) for a in t],
            "fill": fill, "fillcolor": f"{color}14",
            "line": {"color": color, "width": width, **({"dash": dash} if dash else {})}}


def _fairway_layout_shapes(x_left, x_right):
    """Rotated map decorations: x = carry, y = side. The fairway is a
    horizontal band, the centerline runs left-right along y = 0, and the
    distance rings are vertical lines every 25 yd."""
    import math

    shapes = [
        {"type": "rect", "x0": x_left, "x1": x_right,
         "y0": -FAIRWAY_HALF, "y1": FAIRWAY_HALF,
         "line": {"width": 0}, "fillcolor": _FAIRWAY_FILL, "layer": "below"},
        {"type": "rect", "x0": 0, "x1": 1, "y0": 0.5, "y1": 1,
         "xref": "paper", "yref": "paper",
         "line": {"width": 0}, "fillcolor": _ROUGH_FILL, "layer": "below"},
        {"type": "rect", "x0": 0, "x1": 1, "y0": 0, "y1": 0.5,
         "xref": "paper", "yref": "paper",
         "line": {"width": 0}, "fillcolor": _ROUGH_FILL, "layer": "below"},
        {"type": "line", "x0": x_left, "x1": x_right, "y0": 0, "y1": 0,
         "line": {"color": "#ffffff", "width": 2, "dash": "dash"}},
    ]
    first = math.ceil(x_left / 25.0) * 25
    for x in range(first, int(math.ceil(x_right / 25.0)) * 25 + 1, 25):
        if x < x_left:
            continue
        shapes.append({"type": "line", "y0": -1, "y1": 1, "yref": "paper",
                       "x0": x, "x1": x,
                       "line": {"color": _RING_COLOR, "width": 1}})
    return shapes


def _ring_labels(x_left, x_right):
    """Distance labels every 50 yd: at the map's px/yd scale, labelling every
    25 yd ring packs the text on top of itself."""
    import math

    first = math.ceil(x_left / 50.0) * 50
    return [{"xref": "x", "yref": "paper", "y": 0, "yanchor": "top",
             "x": x, "xanchor": "center",
             "text": f"{x} yd", "showarrow": False,
             "font": {"size": 10, "color": "#5d7285"}}
            for x in range(first, int(math.ceil(x_right / 50.0)) * 50 + 1, 50)
            if x >= x_left]


def _fairway_layout(club_name, shots_n, x_lo, x_right, side_half, height):
    """Layout for the rotated map: x = carry (yd), y = side (yd, − left / +
    right). The ranges from _scaled_view already agree on px/yd at the
    assumed panel width, so the drawn zones keep their true shape."""
    return {
        "height": round(height), "margin": {"l": 55, "r": 20, "t": 50, "b": 50},
        "title": {"text": f"{club_name} — {shots_n} shots on a sample fairway, 25 yd wide",
                  "font": {"size": 13}, "x": 0.5, "xanchor": "center"},
        "xaxis": {"title": "Carry (yd)", "range": [x_lo, x_right], "zeroline": False,
                  "showticklabels": False},  # ring labels below the plot are the readout
        "yaxis": {"title": "Side (yd)  − left / + right",
                  "range": [-side_half, side_half], "zeroline": False},
        "shapes": _fairway_layout_shapes(x_lo, x_right),
        "paper_bgcolor": "#fff",
        "plot_bgcolor": "#eef3ee",
        "showlegend": False,
        "annotations": _ring_labels(x_lo, x_right),
    }


def _scaled_view(side_lo, side_hi, x_lo, x_hi, slack=CARRY_SLACK_YD):
    """Grain-paper view: one px/yd scale on both axes of the panel's plot
    area (canvas minus margins), so zones read as true circles/ellipses at
    any window size. The carry axis gets `slack` yards on each end — no
    tee-to-top scale, no dead space before the first club. The scale is
    BASE_PX_PER_YARD, shrunk only so the carry window still fits the plot
    width. Every view shares FAIRWAY_FIG_HEIGHT (wider windows and tall side
    spans grow past it) so switching club tabs does not bounce the page. The
    side range keeps at least the carry axis's px/yd — σ circles stay true
    circles, never ovals from a stretched axis — and grows only up to the
    fairway plus SIDE_PAD_YD of rough, so extra height shows fairway instead
    of empty space. A view with no real side span keeps a snug band rather
    than a wide empty fairway.
    Returns (x_lo, x_hi, side_half, height_px)."""
    x_lo, x_hi = x_lo - slack, x_hi + slack
    span = x_hi - x_lo
    half = 1.1 * max(abs(side_lo), abs(side_hi))
    s = min(BASE_PX_PER_YARD, PLOT_WIDTH_PX / span)
    inner_h = max(span, MIN_FIG_HEIGHT, 2 * half * s, FAIRWAY_FIG_HEIGHT)
    if 2 * half <= 2 * MIN_FIG_HEIGHT / s and half < FAIRWAY_HALF:
        # no real side span: a band just past the fairway, not a full canvas
        # of empty rough (the fairway is always drawn, so never show less)
        side_half = max(half, MIN_FIG_HEIGHT / s / 2, FAIRWAY_HALF)
    else:  # short content still reads as fairway: the cap is the floor
        side_half = max(min(inner_h / s / 2, FAIRWAY_HALF + SIDE_PAD_YD), half)
    return x_lo, x_hi, side_half, inner_h + _FIG_MARGIN_V


def _club_scatter(g, color):
    mean_x = round(float(g["carry_yd"].mean()), 2)
    mean_y = round(float(g["carry_side_yd"].mean()), 2)
    return [{
        "type": "scatter", "mode": "markers", "name": "shots", "showlegend": False,
        "x": list(map(_num, g["carry_yd"])), "y": list(map(_num, g["carry_side_yd"])),
        "marker": {"size": 10, "opacity": 0.75, "color": color},
        # short fields only; the sidebar fetches the full row from the API
        "customdata": [[s["shot_id"], s["report_id"], s["club"],
                        s["session_date"], _num(s["carry_yd"]), _num(s["carry_side_yd"])]
                       for _, s in g.iterrows()],
        "hovertemplate": "%{customdata[4]} yd, %{customdata[5]} side<extra></extra>",
    }, {
        "type": "scatter", "mode": "markers", "name": "avg", "showlegend": False,
        "x": [mean_x], "y": [mean_y],
        "marker": {"size": 16, "symbol": "x", "color": "#000"},
        "hovertemplate": "center of pattern<extra></extra>",
    }]


def _gap_bands(zone):
    """Gaps between 2σ carry intervals for neighbours in measured carry order."""
    bands = []
    z = zone.sort_values("avg_carry_yd", ascending=False)
    for a, b in zip(z.to_dict("records"), z.to_dict("records")[1:]):
        if a['shots'] < 2 or b['shots'] < 2:
            continue
        long_lo = a["avg_carry_yd"] - a["semi_y_95"]
        short_hi = b["avg_carry_yd"] + b["semi_y_95"]
        if long_lo <= short_hi:
            continue
        band = round(long_lo - short_hi, 1)
        label = f"{short_hi:.0f}–{long_lo:.0f} yd · {band:g} yd gap (2σ carry spread)"
        bands.append((short_hi, long_lo, label))
    return bands


def fairway_dispersion(shots, zones="68") -> dict:
    """Trackman-style dispersion on a 25 yd sample fairway: ONE map that
    overlays every club, where each club is a toggle instead of a tab.

    One trace per club for the shots (named by club) plus its 1σ and 2σ
    zone traces (`"<club> 1σ"` / `"<club> 2σ"`), every trace grouped under
    its club — so legend clicks and the panel's club buttons can switch a
    club whole-group on/off. The axes never move when a club is hidden: the
    view always frames every club's shots and 2σ zones.

    `zones` is the default set of circles to draw ("68", "95", "both" or
    "none"); the other set ships hidden in the legend, one click away.

    Rotated map: x = carry, y = side, so the wide distance spread runs across
    the page. Views keep one px/yd on both axes (height set from the side
    span at an assumed panel width) so the zones read as true
    circles/ellipses; the carry axis frames everything drawn with
    CARRY_SLACK_YD yards of slack on each end.
    """
    from .dispersion import aim_zone

    if zones not in ("68", "95", "both", "none"):
        raise ValueError(f"Unknown zones {zones!r} (use 68|95|both|none)")
    show95 = zones in ("95", "both")
    show68 = zones in ("68", "both")
    shots = landing_pairs(shots)
    if shots.empty:
        return {"clubs": [], "figure": _empty_figure(), "zones": zones}
    clubs = _clubs_in_longest_order(shots)
    palette = _club_palette(len(clubs))
    zone = aim_zone(shots)

    data = []
    for club, color in zip(clubs, palette):
        shots_trace = _club_scatter(shots[shots["club"] == club], color)[0]
        shots_trace["name"] = club          # legend = club name
        shots_trace["legendgroup"] = club
        shots_trace["showlegend"] = True
        data.append(shots_trace)
    circles = []
    gap_annotations = []
    rows = zone[zone['shots'] >= 2].to_dict("records")
    for row in rows:
        light, dark = _club_hue(row["club"], clubs)
        circles.append(_ellipse_trace(row["avg_carry_yd"], row["aim_side_yd"],
                                      row["semi_y_95"], row["semi_x_95"],
                                      club=row['club'], zone="95", color=light,
                                      width=2, visible=show95))
        circles.append(_ellipse_trace(row["avg_carry_yd"], row["aim_side_yd"],
                                      row["semi_y_68"], row["semi_x_68"],
                                      club=row['club'], zone="68", color=dark,
                                      width=1.5, fill="toself", visible=show68))
    x_left, x_right, side_half, height = _scaled_view(
        min([float(shots["carry_side_yd"].min())] + [r["aim_side_yd"] - r["semi_x_95"] for r in rows]),
        max([float(shots["carry_side_yd"].max())] + [r["aim_side_yd"] + r["semi_x_95"] for r in rows]),
        min([float(shots["carry_yd"].min())] + [r["avg_carry_yd"] - r["semi_y_95"] for r in rows]),
        max([float(shots["carry_yd"].max())] + [r["avg_carry_yd"] + r["semi_y_95"] for r in rows]))
    shapes = _fairway_layout_shapes(x_left, x_right)
    for lo, hi, label in _gap_bands(zone):
        shapes.append({"type": "rect", "y0": -1, "y1": 1, "yref": "paper",
                       "x0": lo, "x1": hi, "name": "gap",
                       "line": {"width": 0}, "fillcolor": _GAP_FILL, "layer": "below"})
        gap_annotations.append(
            {"xref": "x", "yref": "paper", "y": 1, "yanchor": "bottom",
             "x": (lo + hi) / 2, "xanchor": "center",
             "text": label, "showarrow": False,
             "font": {"size": 11, "color": "#b35c00"}})
    layout = _fairway_layout("All clubs", len(shots), x_left, x_right,
                             side_half, height)
    layout["shapes"] = shapes
    layout["showlegend"] = True
    layout["legend"] = {"orientation": "h", "yanchor": "top", "y": -0.18,
                        "font": {"size": 11}}
    layout["annotations"] = layout["annotations"] + gap_annotations
    figure = {"data": data + circles, "layout": layout,
              "config": {"displaylogo": False, "responsive": True}}
    return {"clubs": clubs, "figure": figure, "zones": zones}


def rolling_spread(rolling_df, gap_days: int = 30) -> dict:
    """Pooled rolling spread on a real calendar axis, one line per club.

    Each point retains its practice date in ``customdata``.  A null separator
    is inserted when consecutive practice dates are more than ``gap_days``
    apart, so a line never visually interpolates a long absence.  Warm-up and
    missing-measurement nulls are retained as well.
    """
    traces = []
    if rolling_df.empty:
        return _empty_figure("No rolling spread estimate for these shots.")
    order = [col for col in ("session_date", "shot_time", "report_id", "shot_id")
             if col in rolling_df.columns]
    for club in _clubs_in_longest_order(rolling_df):
        g = rolling_df[rolling_df["club"] == club]
        g = g.sort_values(order, kind="stable") if order else g
        xs, ys, customdata = [], [], []
        previous_date = None
        for _, row in g.iterrows():
            raw_date = row.get("session_date")
            try:
                missing_date = raw_date is None or bool(raw_date != raw_date)
            except (TypeError, ValueError):
                # pd.NA and similar scalar missing markers do not support bool.
                missing_date = raw_date is None or str(raw_date) in ("<NA>", "NaT")
            date_text = str(raw_date) if not missing_date and str(raw_date) else ""
            current_date = None
            if date_text:
                try:
                    current_date = date.fromisoformat(date_text[:10])
                except ValueError:
                    current_date = None
            if (previous_date is not None and current_date is not None and
                    (current_date - previous_date).days > gap_days):
                # Plotly treats a null point as a line break.  The marker-only
                # observations on either side remain visible.  Keep the gap
                # duration in hover metadata as well as on the date axis.
                xs.append(None)
                ys.append(None)
                customdata.append([f"Gap: {(current_date - previous_date).days} days", "", "", ""])
            xs.append(date_text or None)
            value = _num(row.get("spread_pct"))
            ys.append(value)
            customdata.append([
                date_text or "Undated",
                str(row.get("shot_time") or ""),
                _num(row.get("spread_yd")),
                _num(row.get("carry_yd")),
            ])
            if current_date is not None:
                previous_date = current_date
        if all(y is None for y in ys):
            continue
        traces.append({
            "type": "scatter", "mode": "lines+markers", "name": club,
            "x": xs, "y": ys, "customdata": customdata,
            "connectgaps": False,
            "marker": {"size": 5, "opacity": 0.65},
            "hovertemplate": ("%{customdata[0]} %{customdata[1]}<br>"
                              "%{y}% of rolling carry<br>"
                              "%{customdata[2]} yd radius · carry %{customdata[3]} yd"
                              f"<extra>{club}</extra>"),
        })
    if not traces:
        return _empty_figure("No rolling spread estimate for these shots.")
    layout = {"height": 430, "margin": {"l": 65, "r": 25, "t": 55, "b": 65},
              "xaxis": {"title": "Practice date (calendar time; lines break after long absences)",
                        "type": "date"},
              "yaxis": {"title": "Rolling spread (% of rolling carry)"},
              "legend": {"orientation": "h", "y": 1.15}, "paper_bgcolor": "#fff"}
    return {"data": traces, "layout": layout, "config": {"displaylogo": False, "responsive": True}}


def trend_lines(history, value: str = "avg_carry", ylabel: str = "yd") -> dict:
    """One line per club over sessions. `value` is a club_history column."""
    traces = []
    for club in sort_clubs(history["club"].unique()):  # legend follows club order
        g = history[history["club"] == club]
        g = g.sort_values("session_date")
        traces.append({
            "type": "scatter", "mode": "lines+markers", "name": club,
            "x": [str(d) for d in g["session_date"]],
            "y": list(map(_num, g[value])),
            "hovertemplate": "%{y} <extra>" + club + "</extra>",
        })
    zero_line = value == "avg_side"
    layout = {"height": 380, "margin": {"l": 60, "r": 20, "t": 40, "b": 60},
              "xaxis": {"title": "Session"}, "yaxis": {"title": ylabel},
              "legend": {"orientation": "h", "y": 1.15}, "paper_bgcolor": "#fff"}
    if zero_line:
        layout["shapes"] = [{"type": "line", "x0": 0, "x1": 1, "xref": "paper",
                             "y0": 0, "y1": 0, "line": {"color": "#888", "dash": "dash"}}]
    return {"data": traces, "layout": layout, "config": {"displaylogo": False, "responsive": True}}

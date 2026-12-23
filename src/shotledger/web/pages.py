"""Server-rendered dashboard pages (Jinja2) for the ShotLedger app."""

import json
import math
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from .. import figures
from ..archive import archive_links, build_records
from ..clubs import sort_clubs
from ..columns import (ALL_KEYS, DEFAULT_COLUMNS, LABELS, METRIC_SCALE, TEXT_COLUMNS,
                       format_metric, resolve_columns)
from ..mirror import mirrored_report_ids
from ..stats import (CARRY_BAND_MIN_SHOTS, MIDDLE_60_EXPLANATION, MIDDLE_60_LABEL,
                     SPREAD_EXPLANATION, club_history, club_stats)
from ..urlutil import parse_share_url

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _display_value(value):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "—"
    return value


templates.env.finalize = _display_value
# {{ value | metric("carry_yd") }} in templates: the sidebar's rounding rules
# (whole yards/mph/rpm, smash to 2 dp, impact in mm) applied server-side too.
templates.env.filters["metric"] = format_metric


def _profile_number(value, digits=1):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "—"
    return f"{value:,.{digits}f}"


templates.env.filters["profile_number"] = _profile_number
templates.env.globals["middle_60_label"] = MIDDLE_60_LABEL
templates.env.globals["middle_60_explanation"] = MIDDLE_60_EXPLANATION
templates.env.globals["carry_band_min_shots"] = CARRY_BAND_MIN_SHOTS
templates.env.globals["spread_explanation"] = SPREAD_EXPLANATION
templates.env.globals["carry_chart_explanation"] = (
    "Dots show every finite carry; the line is the observed shortest–longest range. "
    "Typical carry appears with at least 5 finite carries; the p20–p80 band appears "
    f"with at least {CARRY_BAND_MIN_SHOTS}. Counts in lane labels are finite carries, "
    "not total shot rows."
)


def _date_params(request: Request):
    """Scope + date-range context for the page toolbars."""
    scope, since, date_from, date_to, _club = _scope_params(request)
    return {"scope": scope, "since": since or "",
            "date_from": date_from or "", "date_to": date_to or "",
            "club_filter": _club or ""}


def _cols_param(request: Request):
    raw = request.query_params.get("cols")
    return [c for c in raw.split(",") if c] if raw else None


def _data_dir(request: Request) -> Path:
    return Path(request.app.state.data_dir)


def _prefs_path(request: Request) -> Path:
    return _data_dir(request) / "prefs.json"


def _prefs(request: Request) -> dict:
    path = _prefs_path(request)
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_prefs(request: Request, prefs: dict):
    _prefs_path(request).write_text(json.dumps(prefs))


_ZONE_CHOICES = {"68", "95", "both", "none"}


def _fairway(request: Request, shots):
    """Dispersion-map figure set with the saved circle preference applied."""
    zones = _prefs(request).get("dispersion_zones")
    return figures.fairway_dispersion(shots, zones=zones if zones in _ZONE_CHOICES else "68")


def _scope_params(request: Request):
    """Parse scope, since, from, to, club query params for pages.

    Returns (scope, since, date_from, date_to, club); dates are echoed back to
    the toolbars as given, and validated when the query runs.
    """
    scope = request.query_params.get("scope", "all")
    if scope not in ("all", "latest"):
        scope = "all"
    return (scope,
            request.query_params.get("since") or None,
            request.query_params.get("from") or None,
            request.query_params.get("to") or None,
            request.query_params.get("club") or None)


def register_pages(app: FastAPI, store_fn, load_shots_fn):
    """Attach page routes to the app (created in api.create_app)."""

    # footer identity, available to every template; the answer cannot change
    # while the process runs
    from ..build_info import version_info
    templates.env.globals.setdefault("app_version", version_info())

    @app.get("/", response_class=HTMLResponse)
    def overview(request: Request):
        shots = load_shots_fn(request)
        if shots.empty and store_fn().list_reports().empty:
            return templates.TemplateResponse(request, "empty.html.jinja", {"active": ""})
        stats = club_stats(shots)
        headline = {
            "shots": int(shots["carry_yd"].size),
            "reports": int(shots["report_id"].nunique()),
            "practice_dates": int(shots["session_date"].replace("", None).nunique()),
            "clubs": int(shots["club"].nunique()),
            "date_range": _date_range(shots),
        }
        return templates.TemplateResponse(request, "overview.html.jinja", {
            "headline": headline,
            "club_query": urlencode([(k, request.query_params[k]) for k in
                                    ("scope", "from", "to", "since") if request.query_params.get(k)]),
            "stats": stats.to_dict(orient="records"),
            "distance_fig": figures.distance_box(shots) if stats["carry_shots"].any() else None,
            "fairway": _fairway(request, shots) if not shots.empty else None,
            **_date_params(request),
            "active": "overview",
        })

    @app.get("/club/{club_name}", response_class=HTMLResponse)
    def club_page(request: Request, club_name: str):
        shots = load_shots_fn(request, club_override=club_name)
        if shots.empty:
            from ..api import _error_page
            return _error_page(f"No shots for club “{club_name}” in the selected scope.")
        stats = club_stats(shots)
        history = club_history(shots).sort_values("session_date", ascending=False)
        param_cols = ["spin_rate_rpm", "launch_angle", "club_speed_mph",
                      "dynamic_loft", "face_to_path", "attack_angle",
                      "curve", "max_height_yd", "landing_angle", "hang_time_s"]
        params = (shots.groupby("session_date")[param_cols].mean().round(1)
                  .reset_index().sort_values("session_date", ascending=False))
        return templates.TemplateResponse(request, "club.html.jinja", {
            "club": club_name,
            "date_range": _date_range(shots),
            "stat": stats.to_dict(orient="records")[0],
            "history": history.to_dict(orient="records"),
            "params": params.to_dict(orient="records"),
            "scatters": figures.club_session_scatters(shots),
            "active": "overview",
        })

    @app.get("/trends", response_class=HTMLResponse)
    def trends(request: Request):
        from ..trends import (ROLLING_GAP_DAYS, ROLLING_WINDOW,
                              build_trend_view, compare_periods,
                              validate_disjoint_periods)

        comparison_keys = ("period_a_from", "period_a_to", "period_b_from", "period_b_to")
        comparison_requested = any(request.query_params.get(key) for key in comparison_keys)
        # The rolling toolbar and comparison use the same validated scope
        # rules as the other pages; latest cannot be combined with date bounds.
        shots = load_shots_fn(request)
        roll, scoped_summary = build_trend_view(shots)
        clubs = sort_clubs(shots["club"].unique()) if not shots.empty else []
        sessions = int(shots["session_date"].replace("", None).nunique()) if not shots.empty else 0
        comparison = None
        comparison_error = None
        period_a = period_b = None
        if comparison_requested:
            try:
                values = [request.query_params.get(key) for key in comparison_keys]
                if not all(values):
                    raise ValueError("Choose both start and end dates for Period A and Period B")
                period_a, period_b = validate_disjoint_periods(values[:2], values[2:])
                # Load each explicit range through the same visible-shot store
                # path as every other page.  The club filter remains a filter,
                # while the main scope toolbar continues to control the rolling
                # view above.
                club_filter = request.query_params.get("club") or None
                period_a_shots = store_fn().load_shots(
                    scope="all", date_from=period_a[0], date_to=period_a[1], club=club_filter)
                period_b_shots = store_fn().load_shots(
                    scope="all", date_from=period_b[0], date_to=period_b[1], club=club_filter)
                comparison = compare_periods(period_a_shots, period_b_shots).to_dict(orient="records")
            except (TypeError, ValueError) as exc:
                comparison_error = str(exc)
        return templates.TemplateResponse(request, "trends.html.jinja", {
            "rolling_fig": figures.rolling_spread(roll, gap_days=ROLLING_GAP_DAYS),
            "scoped_summary": scoped_summary.to_dict(orient="records"),
            "comparison": comparison,
            "comparison_error": comparison_error,
            "comparison_requested": comparison_requested,
            "period_a": period_a, "period_b": period_b,
            "period_a_from": request.query_params.get("period_a_from", ""),
            "period_a_to": request.query_params.get("period_a_to", ""),
            "period_b_from": request.query_params.get("period_b_from", ""),
            "period_b_to": request.query_params.get("period_b_to", ""),
            "rolling_window": ROLLING_WINDOW,
            "rolling_gap_days": ROLLING_GAP_DAYS,
            "clubs": clubs, "sessions": sessions,
            **_date_params(request), "active": "trends",
        })

    @app.get("/shots", response_class=HTMLResponse)
    def shots_page(request: Request):
        df = load_shots_fn(request)
        clubs = sort_clubs(store_fn().load_shots()["club"].unique())
        columns = resolve_columns(_cols_param(request), _prefs(request).get("shot_columns"))
        return templates.TemplateResponse(request, "shots.html.jinja", {
            "shots": _display_shots(df, columns),
            "columns": columns,
            "labels": LABELS,
            "all_columns": ALL_KEYS,
            "selected": columns,
            "default_columns": DEFAULT_COLUMNS,
            "clubs": clubs,
            **_date_params(request),
            "active": "shots",
        })

    @app.get("/shots.csv")
    def shots_csv(request: Request):
        from ..api import _csv_response
        return _csv_response(load_shots_fn(request), "shots.csv")

    @app.get("/links.csv")
    def links_csv(request: Request):
        """Every stored share link, as a spreadsheet."""
        from ..api import _csv_response
        return _csv_response(archive_links(store_fn(), _data_dir(request)), "links.csv")

    @app.get("/links.jsonl")
    def links_jsonl(request: Request):
        """The same rows as JSON Lines: one report per line, git-merge friendly."""
        from fastapi.responses import PlainTextResponse
        records = build_records(store_fn(), _data_dir(request))
        body = "".join(json.dumps(r.as_dict(), ensure_ascii=False) + "\n"
                       for r in records)
        return PlainTextResponse(body, media_type="application/x-ndjson",
                                 headers={"content-disposition":
                                          'attachment; filename="links.jsonl"'})

    @app.get("/links", response_class=HTMLResponse)
    def links_page(request: Request):
        """The link archive: what to open, when we got it, whether it still opens."""
        data_dir = _data_dir(request)
        records = build_records(store_fn(), data_dir)
        mirrored = set(mirrored_report_ids(data_dir / "mirror"))
        return templates.TemplateResponse(request, "links.html.jinja", {
            "links": [r.as_dict() for r in records],
            "mirrored": mirrored,
            # Where a session can be opened with no link at all: the mirror page.
            "local_copy": {r.report_id: f"/{r.report_id}" for r in records
                           if r.report_id in mirrored},
            "expired": [r for r in records if r.link_status == "expired"],
            "missing": [r for r in records if r.shots_archived != "yes"],
            "active": "links",
        })

    @app.post("/api/links/check")
    def api_links_check(request: Request):
        """Re-open every stored link and record which ones still resolve."""
        from ..api import _check_origin
        _check_origin(request)
        only_unknown = request.query_params.get("unknown") == "1"
        df = archive_links(store_fn(), _data_dir(request), check=True,
                           only_unknown=only_unknown)
        return {"checked": len(df),
                "alive": int((df["link_status"] == "alive").sum()) if not df.empty else 0,
                "expired": int((df["link_status"] == "expired").sum()) if not df.empty else 0}

    @app.get("/gapping", response_class=HTMLResponse)
    def gapping_page(request: Request):
        from ..gapping import MODES, build_gapping_view
        params = request.query_params
        mode = params.get("mode", "centre")
        if mode not in MODES:
            raise HTTPException(400, f"mode must be one of {MODES}")
        # The club filters the view to a single lane; it is applied by
        # build_gapping_view (after full-bag gap context), not by the loader.
        scope, since, date_from, date_to, _ = _scope_params(request)
        scoped = store_fn().load_shots(scope=scope, since=since,
                                       date_from=date_from, date_to=date_to,
                                       club=None)
        result = build_gapping_view(scoped, mode=mode,
                                    selected_club=params.get("club"))
        return templates.TemplateResponse(request, "gapping.html.jinja", {
            "result": result,
            "mode": mode,
            "selected": result["selected_club"] or "",
            "clubs": result["clubs"],
            **_date_params(request),
            "active": "gapping",
        })

    @app.get("/dispersion", response_class=HTMLResponse)
    def dispersion_page(request: Request):
        from ..dispersion import MODES as DISPERSION_MODES
        from ..dispersion import select_mode
        mode = request.query_params.get("mode", "all")
        if mode not in DISPERSION_MODES:
            raise HTTPException(400, f"mode must be one of {DISPERSION_MODES}")
        shots = load_shots_fn(request)
        if shots.empty:
            return templates.TemplateResponse(request, "empty.html.jinja", {"active": ""})
        primary = select_mode(shots, mode)
        zones = _prefs(request).get("dispersion_zones")
        landing = figures.landing_overlay(
            primary, zones=zones if zones in _ZONE_CHOICES else "68",
            mode=mode, context_shots=shots if mode == "centre" else None)
        comparison = None
        if mode == "centre" and landing["clubs"]:
            comparison_club = request.query_params.get("compare") or landing["default"]
            comparison = figures.strike_comparison(shots, comparison_club)
        return templates.TemplateResponse(request, "dispersion.html.jinja", {
            "mode": mode,
            "landing": landing,
            "comparison": comparison,
            "clubs": landing["clubs"],
            **_date_params(request),
            "active": "dispersion",
        })

    @app.get("/impact", response_class=HTMLResponse)
    def impact_page(request: Request):
        from ..impact import MODES, build_impact_view

        mode = request.query_params.get("mode", "centre")
        if mode not in MODES:
            raise HTTPException(400, f"mode must be one of {MODES}")
        shots = load_shots_fn(request)
        # Keep every club in the selector even when the current exact-club
        # filter reduces the visible dataframe to one club.
        scope, since, date_from, date_to, _club = _scope_params(request)
        bag = store_fn().load_shots(scope=scope, since=since,
                                    date_from=date_from, date_to=date_to,
                                    club=None)["club"].unique()
        result = build_impact_view(shots, selected_club=request.query_params.get("club"),
                                   all_clubs=bag, mode=mode)
        return templates.TemplateResponse(request, "impact.html.jinja", {
            "result": result,
            **_date_params(request),
            "active": "impact",
        })

    @app.get("/scrape", response_class=HTMLResponse)
    def scrape_page(request: Request):
        return templates.TemplateResponse(request, "scrape.html.jinja", {"active": "scrape"})

    @app.get("/system", response_class=HTMLResponse)
    def system_page(request: Request):
        from .. import system as system_mod
        status = system_mod.system_status(_data_dir(request), system_mod._started_monotonic)
        return templates.TemplateResponse(request, "system.html.jinja", {
            "active": "system",
            "s": status,
            "uptime": system_mod.uptime_str(status["uptime_s"]),
        })

    @app.get("/prefs")
    def prefs_get(request: Request):
        return _prefs(request)

    @app.post("/prefs")
    async def prefs_set(request: Request):
        from ..api import _check_origin
        _check_origin(request)
        body = await request.json()
        prefs = _prefs(request)
        columns = body.get("shot_columns")
        if columns is not None:
            resolved = resolve_columns(columns, None)
            prefs["shot_columns"] = resolved
        zones = body.get("dispersion_zones")
        if zones is not None:
            if zones not in _ZONE_CHOICES:
                raise HTTPException(422, f"zones must be one of {sorted(_ZONE_CHOICES)}")
            prefs["dispersion_zones"] = zones
        _save_prefs(request, prefs)
        return {"ok": True, "shot_columns": prefs.get("shot_columns"),
                "dispersion_zones": prefs.get("dispersion_zones")}

    @app.get("/report/{report_id}", response_class=HTMLResponse)
    def report_page(request: Request, report_id: str):
        shots = store_fn().load_shots(club=None).query("report_id == @report_id")
        hidden = store_fn().hidden_shots(report_id)
        meta = store_fn().report_metadata().get(report_id, {})
        if shots.empty and hidden.empty and not meta:
            from ..api import _error_page
            return _error_page(f"No stored shots for report {report_id}.")
        stats = club_stats(shots)
        data_dir = _data_dir(request)
        mirrored = (data_dir / "mirror" / f"{report_id}.html").exists()
        from ..api import hidden_shot_rows
        hidden_rows, hidden_error = [], None
        if not hidden.empty:
            # show what was deleted: tombstones joined with the raw JSON
            try:
                hidden_rows = hidden_shot_rows(store_fn(), data_dir, report_id)
            except FileNotFoundError as exc:
                hidden_error = str(exc)
                hidden_rows = hidden.assign(restorable=False).to_dict(orient="records")
        return templates.TemplateResponse(request, "report.html.jinja", {
            "report_id": report_id,
            "shots_n": len(shots),
            "session_date": shots["session_date"].max() if not shots.empty
                            else meta.get('session_date') or '—',
            "stats": stats.to_dict(orient="records"),
            "fairway": _fairway(request, shots) if not shots.empty else None,
            "distance_fig": figures.distance_box(shots) if stats["carry_shots"].any() else None,
            "manage": {
                "shots": shots.to_dict(orient="records"),
                "hidden": hidden_rows,
                "hidden_error": hidden_error,
                "restorable": any(row["restorable"] for row in hidden_rows),
            },
            "link": _report_link(store_fn(), report_id, mirrored=mirrored),
            "active": "overview",
        })


def _report_link(store, report_id: str, mirrored: bool) -> dict:
    """What to offer for one session: the live link, its status, and the local copy.

    With no URL stored — a report scraped from a bare id, or rebuilt from raw JSON
    — rebuild one from the normalization settings we have, and say so.
    """
    meta = store.report_metadata().get(report_id, {})
    stored = meta.get("url") or ""
    url = stored
    inferred = False
    if not url:
        try:
            url = parse_share_url(report_id).share_url()
            inferred = True
        except ValueError:
            url = ""
    return {"url": url, "stored": stored, "inferred": inferred,
            "status": meta.get("link_status"), "first_seen": meta.get("first_seen_at"),
            "mirrored": mirrored}


def _display_shots(df: pd.DataFrame, columns: list[str]):
    if df.empty:
        return []
    out = df.copy()
    for col in columns:
        if col in TEXT_COLUMNS:
            continue
        numbers = pd.to_numeric(out[col], errors="coerce")
        if col in METRIC_SCALE:
            out[col] = [format_metric(n, col) for n in numbers]
        else:
            out[col] = numbers.round(2)
    records = out[columns].to_dict(orient="records")
    # the row-click sidebar addresses a shot by these, even when the user
    # has deselected those columns
    for rec, key in zip(records, zip(df["report_id"], df["shot_id"], strict=True),
                        strict=True):
        rec["report_id"], rec["shot_id"] = key
    return records


def _date_range(shots: pd.DataFrame) -> str:
    dates = sorted(d for d in shots["session_date"].unique() if d)
    if not dates:
        return ""
    return dates[0] if len(dates) == 1 else f"{dates[0]} → {dates[-1]}"

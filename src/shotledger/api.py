"""FastAPI application: JSON API + server-rendered dashboard pages."""

import json as _json
from pathlib import Path
from typing import Annotated

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .ingest import IngestError, IngestResult
from .mirror import (mirror_all, mirror_page_url, mirrored_report_ids,
                     report_payload_path)
from .stats import club_history, club_stats
from .store import Store

SCOPES = ("all", "latest")


class ScrapeRequest(BaseModel):
    url: str = Field(min_length=1)


class ShotSelection(BaseModel):
    shot_ids: list[str] = Field(min_length=1)


def create_app(data_dir: Path, ingest_fn=None) -> FastAPI:
    """Build the app. `ingest_fn(url) -> IngestResult` is injectable for tests;
    defaults to the shared ingest flow against `data_dir`.

    SHOTLEDGER_ARCHIVE_DIR, if set, additionally archives every scraped report's
    raw JSON to that directory.
    """
    data_dir = Path(data_dir)
    if ingest_fn is None:
        from .ingest import ingest

        def ingest_fn(url, **kwargs):
            return ingest(url, data_dir=data_dir, **kwargs)

    app = FastAPI(title="ShotLedger", docs_url="/api/docs",
                  openapi_url="/api/openapi.json")
    app.state.data_dir = data_dir

    # Same-origin local artwork/renderer assets. Mount before the root report
    # catch-all so /static/... can never be interpreted as a mirrored report.
    from fastapi.staticfiles import StaticFiles
    static_dir = Path(__file__).parent / "web" / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    # Raster club-face art for the impact view: rendered once here (fast,
    # ~1 s) and served from /static/faces/.  A read-only install simply
    # keeps the vector face, so this must never take the app down.
    try:
        from .faceart import ensure_assets
        from .impact import register_face_art
        register_face_art(ensure_assets(static_dir))
    except Exception:  # pragma: no cover - presentation only
        pass

    @app.get("/api/version")
    def api_version():
        from .build_info import version_info
        v = version_info()
        return {"version": v.version, "sha": v.sha, "build_time": v.build_time}
    # None unless SHOTLEDGER_ARCHIVE_DIR is set; scrape routes pass it to ingest.
    from .config import archive_dir_from_env
    app.state.archive_dir = archive_dir_from_env()

    def store() -> Store:
        return Store(data_dir / "shotledger.db")

    def load_shots_data(scope="all", since=None, date_from=None, date_to=None,
                        club=None) -> pd.DataFrame:
        if scope not in SCOPES:
            raise HTTPException(400, f"scope must be one of {SCOPES}")
        try:
            return store().load_shots(
                scope=scope, since=since, date_from=date_from,
                date_to=date_to, club=club)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    def load_shots(request: Request, *, club_override=None) -> pd.DataFrame:
        """Direct-callable filter used by both JSON APIs and page routes.

        ``load_shots_data`` converts store validation errors to HTTP 400 responses
        for both kinds of caller.
        """
        params = request.query_params
        return load_shots_data(
            scope=params.get("scope", "all"), since=params.get("since") or None,
            date_from=params.get("from") or None, date_to=params.get("to") or None,
            club=club_override or params.get("club") or None)

    def documented_filters(
        scope: str = Query(default="all", description="All visible shots or the latest visible practice date"),
        since: str | None = Query(
            default=None,
            description="Legacy inclusive lower date bound; accepts YYYY-MM-DD or 90d/6m/2y"),
        date_from: str | None = Query(
            default=None, alias="from", description="Inclusive start date (YYYY-MM-DD)"),
        date_to: str | None = Query(
            default=None, alias="to", description="Inclusive end date (YYYY-MM-DD)"),
        club: str | None = Query(default=None, description="Exact club name (on /api/gapping this filters the view to one club)"),
    ):
        """FastAPI dependency documenting the shared shot-filter parameters."""
        return scope, since, date_from, date_to, club

    ShotFilters = Annotated[
        tuple[str, str | None, str | None, str | None, str | None],
        Depends(documented_filters),
    ]

    # ------------------------------------------------------------------
    # JSON API
    # ------------------------------------------------------------------

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/api/shots")
    def api_shots(filters: ShotFilters):
        return _records(load_shots_data(*filters))

    @app.get("/api/impact")
    def api_impact(
        filters: ShotFilters,
        mode: str = Query(default="centre",
                          description="centre strikes (default) or all shots"),
    ):
        """Club-face strike view: points, density grid and summary statistics.

        The optional club is an exact filter, matching the other shot APIs.
        ``mode=centre|all`` selects the primary strike set; the density grid
        is always computed from the club's centre strikes.
        """
        from .impact import MODES, build_impact_view

        if mode not in MODES:
            raise HTTPException(400, f"mode must be one of {MODES}")
        shots = load_shots_data(*filters)
        bag = load_shots_data(*filters[:4], club=None)["club"].unique()
        result = build_impact_view(shots, selected_club=filters[4],
                                   all_clubs=bag, mode=mode)
        _json.dumps(result, allow_nan=False)
        return result

    @app.get("/api/gapping")
    def api_gapping(
        request: Request, filters: ShotFilters,
        mode: str = Query(default="centre", description="centre strikes (default) or all shots"),
    ):
        """Club-lane gapping: what good contact normally produces per club.

        ``mode=centre|all`` is the All shots / Centre strikes toggle.  On this
        endpoint ``club`` filters the view to one lane; gaps come from the
        adjacent lane visible in the full-bag order.
        """
        from .gapping import MODES, build_gapping_view
        if mode not in MODES:
            raise HTTPException(400, f"mode must be one of {MODES}")
        scoped = load_shots_data(*filters[:4], club=None)
        result = build_gapping_view(scoped, mode=mode,
                                    selected_club=filters[4])
        _json.dumps(result, allow_nan=False)
        return result

    @app.get("/api/trends")
    def api_trends(
        filters: ShotFilters,
        period_a_from: str | None = Query(default=None),
        period_a_to: str | None = Query(default=None),
        period_b_from: str | None = Query(default=None),
        period_b_to: str | None = Query(default=None),
    ):
        """Descriptive rolling inputs and optional disjoint-period comparison."""
        from .trends import (build_trend_view, compare_periods,
                             validate_disjoint_periods)
        values = [period_a_from, period_a_to, period_b_from, period_b_to]
        requested = any(values)
        try:
            shots = load_shots_data(*filters)
            roll, summary = build_trend_view(shots)
            result = {
                "rolling": roll.to_dict(orient="records"),
                "clubs": summary.to_dict(orient="records"),
                "comparison_requested": requested,
                "comparison": None,
            }
            if requested:
                if not all(values):
                    raise ValueError("Choose both start and end dates for Period A and Period B")
                period_a, period_b = validate_disjoint_periods(values[:2], values[2:])
                club = filters[4]
                a_shots = load_shots_data("all", None, period_a[0], period_a[1], club)
                b_shots = load_shots_data("all", None, period_b[0], period_b[1], club)
                result["period_a"] = period_a
                result["period_b"] = period_b
                result["comparison"] = compare_periods(a_shots, b_shots).to_dict(orient="records")
            # Verify the nested payload is strict JSON before FastAPI encodes it;
            # the single-table _records helper is not suitable for this shape.
            _json.dumps(result, default=str, allow_nan=False)
            return result
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/stats")
    def api_stats(filters: ShotFilters):
        """Per-club statistics. avg_side trims 20% per tail; side_stdev uses all
        finite side measurements. carry_shots and side_shots are measured counts."""
        return _records(club_stats(load_shots_data(*filters)))

    @app.get("/api/dispersion")
    def api_dispersion(
        filters: ShotFilters,
        mode: str = Query(default="all",
                          description="All shots (default) or centre strikes"
                                      " (16 mm radial, shared with gapping/impact)"),
    ):
        """Per-club dispersion. ``mode=all`` is the historical, unfiltered
        behaviour; ``mode=centre`` scopes every statistic to centre strikes
        before computing — the same rows the Dispersion page's toggle shows."""
        from .dispersion import dispersion_stats, select_mode
        if mode not in ("all", "centre"):
            raise HTTPException(400, "mode must be one of ('all', 'centre')")
        return _records(dispersion_stats(select_mode(load_shots_data(*filters), mode)))

    @app.get("/api/dispersion/history")
    def api_dispersion_history(filters: ShotFilters):
        from .dispersion import dispersion_history
        return _records(dispersion_history(load_shots_data(*filters)))

    @app.get("/api/dispersion/aim")
    def api_dispersion_aim(filters: ShotFilters):
        """Per-axis sample spread. Legacy 68/95 keys denote 1σ/2σ, not joint
        coverage. The worst_case keys describe 2σ distances, not limits on a miss."""
        from .dispersion import aim_zone
        return _records(aim_zone(load_shots_data(*filters)))

    @app.get("/api/dispersion/window")
    def api_dispersion_window(filters: ShotFilters):
        """The yard box each club actually covers, from the real shot extremes."""
        from .dispersion import aim_window
        return _records(aim_window(load_shots_data(*filters)))

    @app.get("/api/history")
    def api_history(filters: ShotFilters):
        """Per club and practice date; avg_side is the arithmetic mean of
        measured side distances. A sample standard deviation needs two values."""
        return _records(club_history(load_shots_data(*filters)))

    @app.get("/api/reports")
    def api_reports():
        rows = _records(store().list_reports())
        pages = set(mirrored_report_ids(data_dir / "mirror"))
        for row in rows:
            report_id = row.get("report_id")
            # Only a report with a mirror page can actually be opened offline.
            row["mirror"] = mirror_page_url(report_id) if report_id in pages else None
        return rows

    @app.post("/api/reports/mirror")
    def api_mirror_all(request: Request):
        """Build the offline report pages for everything already archived."""
        _check_origin(request)
        try:
            pages = mirror_all(data_dir, only_missing=True)
        except RuntimeError as exc:
            raise HTTPException(502, str(exc))
        return {"mirrored": len(pages), "reports": [p.stem for p in pages]}

    @app.post("/api/reports", status_code=201)
    def api_scrape(req: ScrapeRequest, request: Request):
        _check_origin(request)
        url = req.url.strip()
        if not url:
            raise HTTPException(400, "No URL provided.")
        try:
            result: IngestResult = ingest_fn(url, archive_dir=app.state.archive_dir)
        except IngestError as exc:
            raise HTTPException(400, str(exc))
        _refresh_link_archive(data_dir)
        return {"report_id": result.report_id, "shot_count": result.shot_count,
                "session_date": result.session_date, "clubs": result.clubs,
                # Only when the page really was written: a scrape against a mock, or
                # with mirroring off, has nothing to link to.
                "mirror": mirror_page_url(result.report_id) if result.mirror_path else None}

    @app.get("/api/shots/{report_id}/{shot_id}")
    def api_shot(report_id: str, shot_id: str):
        """One stored shot's full row (the dispersion-map sidebar's payload).

        `labels` is an ordered [key, display-name] list — the sidebar renders it
        straight, so what the details view shows is decided here (and later, in
        one place).
        """
        row = store().shot_row(report_id, shot_id)
        if row is None:
            raise HTTPException(404, f"No stored shot {shot_id} in report {report_id}.")
        from .columns import LABELS
        skip = {"report_id", "shot_id", "session_date", "shot_time", "club"}
        labels = [[key, label] for key, label in LABELS.items()
                  if key not in skip and key in row]
        return {**jsonable([row])[0], "labels": labels}

    @app.get("/api/reports/{report_id}/shots")
    def api_report_shots(report_id: str):
        return _records(store().load_shots(club=None).query("report_id == @report_id"))

    @app.get("/api/reports/{report_id}/shots/hidden")
    def api_hidden_shots(report_id: str):
        """Hidden shots with their full metric data: tombstones joined with the
        raw JSON, so you can read exactly what you deleted before deciding."""
        try:
            return jsonable(hidden_shot_rows(store(), data_dir, report_id))
        except FileNotFoundError as exc:
            raise HTTPException(409, str(exc))

    @app.post("/api/reports/{report_id}/shots/hide")
    def api_hide_shots(report_id: str, req: ShotSelection, request: Request):
        _check_origin(request)
        s = store()
        if report_id not in s.report_metadata():
            raise HTTPException(404, f"Unknown report {report_id}.")
        try:
            hidden = s.hide_shots(report_id, req.shot_ids)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"hidden": hidden, "remaining": s.visible_shot_count(report_id)}

    @app.post("/api/reports/{report_id}/shots/unhide")
    def api_unhide_shots(report_id: str, req: ShotSelection, request: Request):
        _check_origin(request)
        s = store()
        if report_id not in s.report_metadata():
            raise HTTPException(404, f"Unknown report {report_id}.")
        try:
            restored = s.unhide_shots(report_id, req.shot_ids, data_dir)
        except FileNotFoundError as exc:
            raise HTTPException(409, str(exc))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"restored": restored, "visible": s.visible_shot_count(report_id)}

    @app.post("/api/reports/rebuild")
    def api_rebuild(request: Request):
        """Re-derive every shot from data/raw/*.json. Hidden shots stay hidden."""
        _check_origin(request)
        raw_dir = data_dir / "raw"
        if not raw_dir.exists():
            raise HTTPException(404, f"No raw reports found in {raw_dir}.")
        try:
            count = store().rebuild_from_raw(raw_dir)
        except ValueError as exc:
            raise HTTPException(409, f"Cannot rebuild from the raw archive: {exc}") from exc
        return {"rebuilt": count}

    @app.post("/api/mirror/rebuild")
    def api_mirror_rebuild(request: Request):
        """Rewrite every mirror page, not just the missing ones."""
        _check_origin(request)
        try:
            pages = mirror_all(data_dir, only_missing=False)
        except RuntimeError as exc:
            raise HTTPException(502, str(exc))
        return {"mirrored": len(pages), "reports": [p.stem for p in pages]}

    # ------------------------------------------------------------------
    # System
    # ------------------------------------------------------------------

    from . import system as system_mod

    def _sigterm_self():
        import os
        import signal
        os.kill(os.getpid(), signal.SIGTERM)

    # injectable so tests never kill the pytest process
    app.state.shutdown_fn = _sigterm_self

    @app.post("/api/system/restart")
    def api_system_restart(request: Request):
        """Exit so the supervisor brings us back — on systemd with
        Restart=always and Pull=always, that means the newest image.

        SIGTERM, not os._exit: uvicorn's handler finishes in-flight requests,
        and the exit still counts as a clean stop. The response goes out first;
        the kill happens after this tick of the event loop.
        """
        _check_origin(request)
        import threading
        threading.Timer(0.4, app.state.shutdown_fn).start()
        return {"restarting": True,
                "note": "Process is exiting; systemd should restart it in seconds."}

    @app.post("/api/system/backup")
    def api_system_backup(request: Request):
        _check_origin(request)
        try:
            return system_mod.create_backup(data_dir)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc))

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------

    # The mirror's routes: the copied app, the API tree it talks to, and the
    # /mirrors page. Nothing here is a catch-all — the mirror prefixes are fixed —
    # so nothing shadows a ShotLedger route wherever it is registered.
    from .web.mirror import register_mirror
    register_mirror(app, lambda: data_dir)

    from .web.pages import register_pages
    register_pages(app, store, load_shots)

    # ------------------------------------------------------------------
    # Mirrored report pages live at the root, one per report id, exactly like
    # TrackMan's own `/?r=<id>`: the copied app reads its report id from the URL
    # path and query, and a path segment can't contain "/" so ids are safe here.
    # Registered last: it can never cover a ShotLedger route.
    # ------------------------------------------------------------------
    @app.get("/{report_id}", response_class=HTMLResponse, include_in_schema=False)
    def mirrored_report_page(report_id: str):
        if report_payload_path(data_dir, report_id) is None:
            return _error_page(f"No mirrored report “{report_id}”. Use "
                               f"<b>Rebuild all pages</b> on the "
                               f"<a href='/mirrors'>Mirrors page</a> to build the "
                               f"pages from your archived JSON.", 404)
        from .mirror import report_file
        page = report_file(data_dir / "mirror", report_id)
        if not page.exists():
            return _error_page(f"Report {report_id} is archived, but its mirror page "
                               f"is not. Use <b>Rebuild all pages</b> on the "
                               f"<a href='/mirrors'>Mirrors page</a>.", 404)
        return HTMLResponse(page.read_text())

    return app


def _refresh_link_archive(data_dir: Path):
    """Rewrite `links.csv` / `links.jsonl` after a scrape.

    Cheap and offline, and it means the link history is on disk after every
    scrape. A failure here is reported as a header by the
    dashboard's own error handling, never a lost scrape.
    """
    from .archive import archive_links
    archive_links(Store(data_dir / "shotledger.db"), data_dir)


def _records(df: pd.DataFrame):
    if df.empty:
        return []
    return jsonable(df.to_dict(orient="records"))


def jsonable(records):
    """Coerce numpy/timestamp values into JSON-safe types."""
    return _json.loads(pd.DataFrame(records).to_json(orient="records", date_format="iso"))


def hidden_shot_rows(store, data_dir, report_id) -> list[dict]:
    """Tombstones for a report, each carrying the full shot row from raw JSON.

    The shared view behind the hidden-shots API and the report page's manage
    panel, so both show exactly what a hide cost you. Raises FileNotFoundError
    when the raw JSON is gone: the shots exist only as tombstones then.
    """
    from .mirror import report_payload_path
    from .parser import parse_report
    tombstones = store.hidden_shots(report_id)
    if tombstones.empty:
        return []
    path = report_payload_path(Path(data_dir), report_id)
    if path is None:
        raise FileNotFoundError(
            f"No archived raw JSON for report {report_id}; the shots are "
            f"hidden but their data cannot be shown or restored.")
    meta = store.report_metadata().get(report_id, {})
    rows = parse_report(_json.loads(path.read_text()),
                        ball_type=meta.get("ball_type"),
                        altitude=meta.get("altitude"),
                        temperature=meta.get("temperature"))
    by_id = {r["shot_id"]: r for r in rows}
    out = []
    for t in tombstones.to_dict(orient="records"):
        out.append({**by_id.get(t["shot_id"], {}),
                    "report_id": report_id, "shot_id": t["shot_id"],
                    "restorable": t["shot_id"] in by_id,
                    "hidden_at": t["hidden_at"]})
    return out


def _check_origin(request: Request):
    """CSRF guard: a browser POST must come from this app's own origin."""
    origin = request.headers.get("origin")
    if origin is None:
        return  # non-browser clients (curl, tests) send no Origin
    if origin.rstrip("/") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Cross-origin requests are not allowed.")


def _csv_response(df: pd.DataFrame, filename: str):
    return PlainTextResponse(
        df.to_csv(index=False),
        media_type="text/csv",
        headers={"content-disposition": f'attachment; filename="{filename}"'},
    )


def _error_page(message: str, status_code: int = 404) -> HTMLResponse:
    return HTMLResponse(
        f"<!doctype html><html><body style='font-family:sans-serif;padding:3rem'>"
        f"<h1>{status_code}</h1><p>{message}</p><p><a href='/'>Back to dashboard</a></p>"
        f"</body></html>", status_code=status_code)

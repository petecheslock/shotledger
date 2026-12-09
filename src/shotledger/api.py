"""FastAPI application: JSON API + server-rendered dashboard pages."""

import json as _json
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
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


def create_app(data_dir: Path, ingest_fn=None) -> FastAPI:
    """Build the app. `ingest_fn(url) -> IngestResult` is injectable for tests;
    defaults to the shared ingest flow against `data_dir`.

    SHOTLEDGER_ARCHIVE_DIR, if set, additionally archives every scraped report's
    raw JSON to that directory. A CLI `scrape --archive-dir` overrides it there.
    """
    data_dir = Path(data_dir)
    if ingest_fn is None:
        from .ingest import ingest

        def ingest_fn(url, **kwargs):
            return ingest(url, data_dir=data_dir, **kwargs)

    app = FastAPI(title="ShotLedger", docs_url="/api/docs")
    app.state.data_dir = data_dir
    # None unless SHOTLEDGER_ARCHIVE_DIR is set; scrape routes pass it to ingest.
    from .config import archive_dir_from_env
    app.state.archive_dir = archive_dir_from_env()

    def store() -> Store:
        return Store(data_dir / "shotledger.db")

    def load_shots(request: Request) -> pd.DataFrame:
        scope = request.query_params.get("scope", "all")
        since = request.query_params.get("since") or None
        club = request.query_params.get("club") or None
        if scope not in SCOPES:
            raise HTTPException(400, f"scope must be one of {SCOPES}")
        try:
            return store().load_shots(
                scope="since" if since else scope, since=since, club=club)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    # ------------------------------------------------------------------
    # JSON API
    # ------------------------------------------------------------------

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/api/shots")
    def api_shots(request: Request):
        return _records(load_shots(request))

    @app.get("/api/stats")
    def api_stats(request: Request):
        return _records(club_stats(load_shots(request)))

    @app.get("/api/dispersion")
    def api_dispersion(request: Request):
        from .dispersion import dispersion_stats
        return _records(dispersion_stats(load_shots(request)))

    @app.get("/api/dispersion/history")
    def api_dispersion_history(request: Request):
        from .dispersion import dispersion_history
        return _records(dispersion_history(load_shots(request)))

    @app.get("/api/dispersion/aim")
    def api_dispersion_aim(request: Request):
        from .dispersion import aim_zone
        return _records(aim_zone(load_shots(request)))

    @app.get("/api/dispersion/window")
    def api_dispersion_window(request: Request):
        """The yard box each club actually covers, from the real shot extremes."""
        from .dispersion import aim_window
        return _records(aim_window(load_shots(request)))

    @app.get("/api/history")
    def api_history(request: Request):
        return _records(club_history(load_shots(request)))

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
            return _error_page(f"No mirrored report “{report_id}”. Run "
                               f"<code>shotledger mirror</code> to build the pages "
                               f"from your archived JSON.", 404)
        from .mirror import report_file
        page = report_file(data_dir / "mirror", report_id)
        if not page.exists():
            return _error_page(f"Report {report_id} is archived, but its mirror page "
                               f"is not. Run <code>shotledger mirror</code>.", 404)
        return HTMLResponse(page.read_text())

    return app


def _refresh_link_archive(data_dir: Path):
    """Rewrite `links.csv` / `links.jsonl` after a scrape.

    Cheap and offline, and it means the link history is on disk even when you
    only ever scrape from the CLI. A failure here is reported as a header by the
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

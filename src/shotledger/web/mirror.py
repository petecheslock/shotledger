"""Serving mirrored TrackMan report pages.

Two things are served here:

- the copied TrackMan app, mounted at `/_mirror_app` — a self-contained ASGI app
  rather than Starlette's `StaticFiles`, because `/_mirror_app/static/…` cannot
  be a FastAPI path parameter (the `/` in the middle) and the app's bundles live
  under that directory;
- the mirror's own API tree (`/_trackman-api`, …) that the copied app talks to:
  `…/api/reports/getreport` always answers from your archived JSON, and anything
  else is proxied to TrackMan while the link still lives.

Report pages themselves are served by the dynamic root route (`/<report-id>`),
registered last so it can never cover a ShotLedger page.
"""

import json
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from starlette.applications import Starlette
from starlette.responses import FileResponse
from starlette.routing import Route

from ..archive import archived_json_by_report
from ..mirror import (REMOTE_ORIGINS, app_dir, mirror_page_url,
                      mirrored_report_ids, report_payload_path)

APP_MOUNT = "/_mirror_app"
REPORT_TREE = "/_mirror-report"
# Where each local API prefix forwards to, and the only paths it may forward:
# the mirror is a copy of a report page, not an open proxy.
REMOTE_BY_PREFIX = {prefix: origin for origin, prefix in REMOTE_ORIGINS.items()}
PROXY_ALLOW = ("/api/", "/parameters/")
_MEDIA_TYPES = {
    ".js": "application/javascript", ".css": "text/css", ".html": "text/html",
    ".json": "application/json", ".ico": "image/x-icon", ".png": "image/png",
    ".svg": "image/svg+xml", ".woff": "font/woff", ".woff2": "font/woff2",
}


def register_mirror(app: FastAPI, data_dir_fn):
    """Attach the mirror routes. Call before the dashboard pages are registered."""

    mirror_dir = lambda: Path(data_dir_fn()) / "mirror"

    # ------------------------------------------------------------------
    # The copied app: /_mirror_app/<any depth>
    # ------------------------------------------------------------------
    async def serve_asset(request):
        relative = request.path_params.get("path", "")
        candidate = _safe_under(app_dir(mirror_dir()), relative or "index.html")
        if candidate is None:
            return PlainTextResponse("not mirrored", status_code=404)
        return FileResponse(candidate,
                            media_type=_MEDIA_TYPES.get(candidate.suffix, "text/plain"))

    # A Route (not a Mount): Starlette's `{path:path}` converter matches slashes
    # inside one route, which is what the app's `static/js/…` bundles need.
    app.mount(APP_MOUNT, Starlette(routes=[Route("/{path:path}", serve_asset)]))

    # ------------------------------------------------------------------
    # Dashboard surface
    # ------------------------------------------------------------------
    from fastapi.templating import Jinja2Templates
    templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

    @app.get("/mirrors", response_class=HTMLResponse)
    def mirrors_page(request: Request):
        """Everything the local mirror can open, whether or not the link survives.

        A report needs its raw JSON to be openable; a page without JSON is listed
        as a leftover so you can see what is stale, never as a link that works.
        """
        data_dir = Path(data_dir_fn())
        archived = archived_json_by_report(data_dir)
        pages = set(mirrored_report_ids(data_dir / "mirror"))
        mirrors = []
        for report_id in sorted(set(archived) | pages):
            mirrored = report_id in pages
            mirrors.append({"report_id": report_id,
                            "url": mirror_page_url(report_id) if mirrored else "",
                            "mirrored": mirrored,
                            "has_json": report_id in archived})
        return templates.TemplateResponse(request, "mirrors.html.jinja", {
            "mirrors": mirrors,
            "app_copied": (app_dir(data_dir / "mirror") / "index.html").exists(),
            "active": "mirrors",
        })

    @app.get("/mirror/{report_id}", include_in_schema=False)
    def mirror_redirect(report_id: str):
        """The obvious URL for a mirrored report; the page itself is its own path."""
        if report_payload_path(data_dir_fn(), report_id) is None:
            raise HTTPException(404, f"No archived JSON for report {report_id}.")
        return RedirectResponse(f"/{report_id}")

    # ------------------------------------------------------------------
    # The mirror API: what the copied app calls instead of TrackMan.
    #
    # An ASGI sub-app, not FastAPI routes, because `/{prefix}/{path}` matches any
    # two-segment dashboard URL (`/club/PW` …) wherever it is registered: FastAPI
    # tests a `{…:path}` route before the specific ones registered after it. A
    # Mount only ever sees requests under its own three prefixes, so a mistyped
    # ShotLedger URL still gets ShotLedger's own 404.
    # ------------------------------------------------------------------
    def mirror_api_for(prefix: str):
        """One handler per mirrored prefix, so it knows where it was mounted."""
        remote_origin = REMOTE_BY_PREFIX.get(prefix)

        async def mirror_report(report_id: str):
            """One archived report, or TrackMan's answer while its link still lives."""
            archived = report_payload_path(data_dir_fn(), report_id) if report_id else None
            if archived is not None:
                return _serve_payload(archived)
            live = _live_report(report_id)
            if live is not None:
                return Response(content=live, media_type="application/json")
            return _serve_payload(None)

        async def mirror_api(scope, receive, send):
            # A Mount keeps `path` absolute and moves its own prefix into
            # `root_path`, so the endpoint we're being asked for is what's left.
            remainder = scope["path"][len(scope.get("root_path", "")):] or "/"
            request = Request(scope, receive)
            body = await request.body()

            if prefix == REPORT_TREE:
                # Local report ids. A nested `…/_trackman-api/…` is the app's own
                # call, resolved against this page by the loader; serve that instead.
                nested = next((p for p in REMOTE_BY_PREFIX if p in remainder), None)
                if nested is not None:
                    return await mirror_api_for(nested)(scope, receive, send)
                response = await mirror_report(remainder.strip("/"))
                return await response(scope, receive, send)

            # The reports endpoint — TrackMan's `<prefix>/api/reports/getreport` is
            # the same report, and your archive is the only copy that outlives a link.
            # Activities (`a=<id>`) are fetched by the sibling `getactivityreport`;
            # match either so a mirrored activity page answers from your archive too.
            if "getreport" in remainder or "getactivityreport" in remainder:
                response = await mirror_report(_report_id(request, body) or "")
                return await response(scope, receive, send)

            if remote_origin is None or not remainder.startswith(PROXY_ALLOW):
                return await PlainTextResponse(
                    f"The mirror holds nothing at {prefix}{remainder}.",
                    status_code=404)(scope, receive, send)
            response = _proxy(remote_origin, remainder.lstrip("/"), request, body)
            return await response(scope, receive, send)

        return mirror_api

    for prefix in set(list(REMOTE_BY_PREFIX) + [REPORT_TREE]):
        app.mount(prefix, mirror_api_for(prefix))


def _serve_payload(path: Path | None):
    """The archived report JSON, or a message that says what to do about it."""
    if path is None:
        return PlainTextResponse(
            "This report is not in your archive, so the mirror cannot show it — "
            "scrape the link while it still works.", status_code=404)
    return Response(content=path.read_bytes(), media_type="application/json")


def _safe_under(root: Path, relative: str) -> Path | None:
    """`root/relative`, or None if it escapes the root (`..` in a URL path)."""
    root = Path(root).resolve()
    candidate = (root / relative).resolve()
    if candidate != root and root in candidate.parents and candidate.is_file():
        return candidate
    return None


def _live_report(report_id: str) -> bytes | None:
    """Fetch a report from TrackMan for the mirror, or None if it won't come back.

    The mirror prefers the JSON you archived; this is only for a report page whose
    link still works. It refuses unless the configured reports host really is
    TrackMan's, so a test or a mocked setup can never reach the network here.
    """
    from ..config import api_url_from_env, mirrors_real_trackman
    from ..scraper import fetch_report
    from ..urlutil import parse_share_url, ReportRef

    api_url = api_url_from_env()
    if not mirrors_real_trackman(api_url):
        return None
    # A bare id doesn't say which service served it, so try a shared report and,
    # if that comes back empty, one of your own activities. Parsing is part of the
    # same guard: an id that isn't one (a stray path segment) is "no", not a 500.
    try:
        ref = parse_share_url(report_id)
    except Exception:  # noqa: BLE001 - not a report id: the mirror holds nothing
        return None
    for kind in ("share", "activity"):
        try:
            candidate = ReportRef(report_id=ref.report_id, kind=kind)
            payload = fetch_report(candidate, api_url=api_url)
        except Exception:  # noqa: BLE001 - expired, offline, malformed: all mean "no"
            continue
        return json.dumps(payload).encode("utf-8")
    return None


def _report_id(request: Request, body: bytes) -> str | None:
    """The report id the app asked for: its POST body first, then the page's query.

    Shared reports are requested with ``ReportId`` / ``?r=``; your own historical
    activities with ``ActivityId`` / ``?a=``. The archived copy is keyed by id
    alone, so either way the id it comes under is fine.
    """
    if body:
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict):
            for key in ("ReportId", "ActivityId"):
                if parsed.get(key):
                    return str(parsed[key])
    return request.query_params.get("r") or request.query_params.get("a")


def _proxy(remote_origin: str, path: str, request: Request, body: bytes) -> Response:
    """Forward a request the mirror doesn't hold, so nothing else breaks yet."""
    url = f"{remote_origin}/{path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    try:
        resp = requests.request(request.method, url, data=body, timeout=30,
                                headers={"user-agent": "shotledger/0.1"})
    except requests.RequestException as exc:
        raise HTTPException(502, f"The mirror could not reach {url}: {exc}")
    return Response(content=resp.content, status_code=resp.status_code,
                    media_type=resp.headers.get("content-type", "application/octet-stream"))

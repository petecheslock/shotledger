"""Offline mirror of the TrackMan report page.

A share report is a React app: open `web-dynamic-reports.trackmangolf.com/?r=<id>`
and it POSTs the report id to TrackMan's reports API and renders what comes back.
When the link expires, the page opens but shows nothing — your shots are gone from
the browser even though they are sitting in `data/raw/`.

The mirror fixes that. `shotledger mirror` copies the remote report page and its
JS/CSS once into `data/mirror/app` and writes one page per report into
`data/mirror/<report-id>.html`. Then:

- the dashboard serves those pages too — `/mirror` lists them, `/<report-id>`
  opens one, and the app's API calls are answered from your local raw JSON;
- `shotledger mirror --serve` serves the folder for the same thing without the
  dashboard, and you can also just open the file;
- either way the report renders from data on your own disk, with no network.

The remote API's absolute URLs are rewritten to same-origin prefixes the
dashboard serves, and the app's own origin gets a `<base>` tag so anything the
mirror does not copy (analytics, help links) still goes to TrackMan.

The mirror is generated state, like `output/`: it never holds information that
`data/raw/` doesn't, so it is safe to delete and rebuild, and it is not archived.
"""

import json
import re
from pathlib import Path

from .scraper import fetch_json
from .urlutil import ReportRef

REPORT_ORIGIN = "https://web-dynamic-reports.trackmangolf.com"
REPORT_PAGE = f"{REPORT_ORIGIN}/"
# Every TrackMan API the app calls, rewritten to a prefix ShotLedger serves (or,
# for endpoints nothing was archived for, proxied while the link still lives).
# The report page's own origin is not in here: the app is copied, and that origin
# stays the page's `<base>` so anything else still resolves there.
# The one host whose presence proves the copy can be wired to your archive: it
# serves the report JSON. Named here so the check and the rewrite agree.
REMOTE_API_ORIGIN = "https://golf-player-activities.trackmangolf.com"
REMOTE_ORIGINS = {
    REMOTE_API_ORIGIN: "/_trackman-api",
    "https://portal.trackmangolf.com": "/_trackman-portal",
    "https://golf-person-service.azurewebsites.net": "/_trackman-person",
}

_ASSET_RE = re.compile(r'(?:src|href)="(\./[^"]+\.(?:js|css|json|ico|png))"')
_BASE_RE = re.compile(r"<base\b[^>]*>", re.I)
_APP_DIR = "app"


def app_dir(mirror_dir: Path) -> Path:
    return Path(mirror_dir) / _APP_DIR


def report_file(mirror_dir: Path, report_id: str) -> Path:
    return Path(mirror_dir) / f"{report_id}.html"


def mirror_page_url(report_id: str) -> str:
    """Where the dashboard serves the mirrored copy of a report.

    The page is its own path, like TrackMan's own `/?r=<id>`: the copied app is a
    single-page app that reads only the query string, so the id in the path costs
    nothing and keeps every report one click from the root.
    """
    return f"/{report_id}"


def mirror_report(report_id: str, payload: dict, data_dir: Path,
                  get=None, refresh_app: bool = True) -> Path:
    """Write a self-contained mirror page for one report; returns its path.

    The page works two ways: opened straight from disk (assets and report JSON
    relative to `data/mirror`) and served by the dashboard (absolute prefixes).
    `get` is injectable for tests and is only used to fetch the app shell.
    """
    data_dir = Path(data_dir)
    mirror_dir = data_dir / "mirror"
    payload_json = json.dumps(payload, separators=(",", ":"))
    if refresh_app:
        try:
            mirror_app(mirror_dir, get=get)
        except Exception as exc:  # noqa: BLE001 - the report is the point, not the shell
            print(f"warning: could not refresh the mirrored TrackMan app: {exc}",
                  flush=True)
    index = app_dir(mirror_dir) / "index.html"
    if not index.exists():
        print(f"warning: no mirrored app in {app_dir(mirror_dir)}; the saved page "
              "will not render the report until the app is mirrored", flush=True)
        return report_file(mirror_dir, report_id)
    target = report_file(mirror_dir, report_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(page_html(report_id, payload_json, index.read_text()))
    return target


def mirror_app(mirror_dir: Path, get=None) -> list[str]:
    """Copy the remote report app (HTML + JS + CSS) locally, rewriting its API host.

    Returns the relative asset paths that were written. Idempotent: re-running
    with the same remote version is a no-op except for rewriting identical bytes.
    """
    shell = fetch_json(REPORT_PAGE, get=get).decode("utf-8", "replace")
    asset_paths = sorted(set(_ASSET_RE.findall(shell)))
    mirror_dir = Path(mirror_dir)
    target_dir = app_dir(mirror_dir)

    written = {}
    for asset in asset_paths:
        rel = asset[2:] if asset.startswith("./") else asset
        try:
            content = fetch_json(f"{REPORT_ORIGIN}/{rel}", get=get)
        except Exception as exc:  # noqa: BLE001 - one missing icon must not cost the mirror
            print(f"warning: could not copy {REPORT_ORIGIN}/{rel}: {exc}", flush=True)
            continue
        written[rel] = content
    html = _rewrite_shell(shell)
    # Nothing is written until the copy is known to load its data locally. The
    # reports API host is how the app gets its numbers; if a new version of the
    # app names it differently, a mirror that still calls TrackMan looks fine
    # today and is empty the day the link expires — the one failure mode this
    # exists to prevent.
    text_assets = {rel: _decode(content) for rel, content in written.items()}
    if not any(REMOTE_API_ORIGIN in (text or "") for text in text_assets.values()):
        raise RuntimeError(
            "the mirrored app no longer names the TrackMan reports API, so the copy "
            "could not be wired to your archive. Not mirroring.")
    for rel, content in written.items():
        text = text_assets[rel]
        if text is not None:
            content = _rewrite_assets(text).encode("utf-8")
        out = target_dir / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(content)
    # The entry point last, so nothing points at a half-copied app.
    (target_dir / "index.html").write_text(html)
    write_loader(mirror_dir)
    return sorted(written)


def serve_as_file(mirror_dir: Path, host: str = "127.0.0.1", port: int = 8322):
    """Serve `data/mirror` over HTTP so saved pages can run their XHR.

    A `file://` page cannot fetch its report JSON or its rewritten chunks, so the
    export needs a static server — this one, or any other that serves the folder.
    """
    import http.server
    import functools

    mirror_dir = Path(mirror_dir).resolve()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(mirror_dir))
    with http.server.ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"Mirrored TrackMan reports on http://{host}:{port}/")
        for page in sorted(mirror_dir.glob("*.html")):
            print(f"  http://{host}:{port}/{page.name}")
        httpd.serve_forever()


def page_html(report_id: str, payload_json: str, shell: str,
              title: str | None = None) -> str:
    """A saved report page: the real TrackMan app shell, wired to your archive.

    `shell` is the HTML `mirror_app` copied (the app's own markup, with every
    TrackMan API host rewritten to a local prefix and its `<base>` replaced by
    ours). Four things are added, and they are the only differences from the
    live page:

    - the payload is embedded in the page, so it renders with no network at all;
    - `<base>` is set to the local `app/` copy (absolute `/_mirror_app/` when the
      dashboard serves it, relative when the file is opened from disk), so the
      app's own `./static/…` tags and its inline webpack map resolve locally;
    - the mirror's loader shim is loaded before the app bundle, so the app's
      report fetch is answered from that payload instead of from TrackMan;
    - the page's URL is forced to carry `?r=<report id>` — that query is how the
      app decides which report to ask for.

    Every tag in the page, the app's copied ones and ours alike, is app-relative,
    so one `<base>` covers them all in either location. Videos are the exception:
    TrackMan never served them without auth, so the mirror has the numbers, not
    the impact videos.
    """
    html = _swap_base(shell)
    html = html.replace("</head>", f'{_banner(report_id)}</head>', 1)
    # Everything here is app-relative, like the copied tags: the `<base>` above is
    # what makes it land in `app/` from disk and `/_mirror_app/` from the server.
    # The shim goes in ahead of the app's FIRST bundle tag, not at the end of the
    # body — TrackMan's markup loads its bundles last, and a shim installed after
    # one has run has nothing left to rewrite.
    loader = f"""<script>
window.__SHOTLEDGER_MIRROR__ = {{reportId: {json.dumps(report_id)},
  report: {payload_json}}};
</script>
{_force_report_id()}
<script src="./_mirror-loader.js"></script>"""
    bundles = _js_bundles(shell)
    first_bundle = f'<script src="./{bundles[0]}"' if bundles else None
    if first_bundle and first_bundle in html:
        return html.replace(first_bundle, f"{loader}\n{first_bundle}", 1)
    return html.replace("</body>", f"{loader}\n</body>", 1)


def _swap_base(shell: str) -> str:
    """Replace the copied page's `<base>` with ours, wherever it sits in the head.

    The copy's own base is right for the app folder and wrong for a report page,
    which sits at a different depth. Two bases is not "the later one wins": the
    first takes effect, so a leftover base leaves the page loading its assets from
    somewhere else — and offline is exactly when you would notice.
    """
    ours = _base_tag()
    if not _BASE_RE.search(shell):
        return shell.replace("<head>", f"<head>{ours}", 1) if "<head>" in shell \
            else ours + shell
    return _BASE_RE.sub(ours, shell, count=1)


def _js_bundles(shell: str) -> list[str]:
    """The app's own bundle paths, in the order the shell loads them."""
    return [path[2:] for path in re.findall(r'<script src="(\./[^"]+\.js)"', shell)]


def _base_tag() -> str:
    """Where the app's own relative paths come from, in either location.

    A page served by the dashboard reads them from the `/_mirror_app/` mount. A
    page opened straight from disk reads them from the `app/` folder beside it.
    Everything in a mirror page — the app's copied `./static/…` tags and our own
    loader and bundle tags alike — is app-relative, so one base covers it all and
    nothing resolves against TrackMan by accident.
    """
    return ('<script>document.write(\'<base href="\''
            '+ (location.protocol === "http:" || location.protocol === "https:"'
            ' ? "/_mirror_app/" : "app/") + \'">\');</script>')


def _banner(report_id: str) -> str:
    return f"""<style>
#shotledger-mirror-banner {{ background:#14314a; color:#fff; padding:.5rem 1rem;
  font:13px/1.5 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
#shotledger-mirror-banner code {{ color:#bcd6ea; }}
#shotledger-mirror-banner a {{ color:#bcd6ea; }}
</style>
<div id="shotledger-mirror-banner">Mirrored TrackMan report <code>{report_id}</code>
read from your own archive — no network needed.</div>"""


def _force_report_id() -> str:
    """A script giving the page its `?r=`: the app reads the report id from the query.

    It runs inline where it is placed — immediately after the payload and before
    any bundle — because the app reads `location.search` once, when it starts, and
    a listener would have fired too late to matter.
    """
    return ("<script>(function(){try{var u=new URL(location.href);"
            "if(!u.searchParams.get('r'))"
            "u.searchParams.set('r',window.__SHOTLEDGER_MIRROR__.reportId);"
            "history.replaceState({},document.title,u);}catch(e){}})();</script>")


_LOADER_JS = r"""/* ShotLedger mirror loader: answer the app's report fetch from the saved JSON.

The mirrored TrackMan app calls its API with absolute URLs that mirror.py rewrote
to same-origin prefixes (`/_trackman-api/...`). The report itself always comes
from the payload embedded in the page; anything else the app asks for is fetched
from the mirror's own routes, which proxy TrackMan while the link still lives.
*/
(function () {
  const mirror = window.__SHOTLEDGER_MIRROR__ || {};
  const originalOpen = XMLHttpRequest.prototype.open;
  const originalSend = XMLHttpRequest.prototype.send;
  const originalFetch = window.fetch
    ? window.fetch.bind(window) : null;

  function resolveMirrorPath(rawUrl, body) {
    const prefixes = %API_PREFIXES%;
    let url;
    try { url = new URL(rawUrl, document.baseURI); } catch (e) { return null; }
    // The app builds these URLs from what mirror.py rewrote: an absolute
    // `/_trackman-api/…` out of a bundle, a dotted one out of the page, which
    // `new URL()` drops somewhere below wherever `<base>` says it is. Either way
    // the prefix names the endpoint and everything after it is the path, so take
    // the path from the prefix onwards and hang it back off the host root.
    const path = url.pathname;
    let mirrored = null;
    for (let i = 0; i < prefixes.length; i++) {
      const name = prefixes[i].slice(1);              // "/_trackman-api" → "_trackman-api"
      const at = path.indexOf('/' + name + '/');
      if (at !== -1) {
        mirrored = prefixes[i] + path.slice(at + name.length + 1);
        break;
      }
    }
    if (mirrored === null)
      return null;      // anything else — analytics, fonts, TrackMan's real pages
    if (/getreport(\/|$|\?)/i.test(mirrored)) {
      // The report itself always comes from the payload embedded in this page.
      const reportId = (body && body.ReportId) || mirror.reportId
        || new URLSearchParams(location.search).get('r');
      return '/_mirror-report/' + encodeURIComponent(reportId || '');
    }
    return mirrored;
  }

  function targetUrl(rawUrl, body) {
    return resolveMirrorPath(rawUrl, body);
  }

  function answer(request, status, text, contentType) {
    Object.defineProperty(request, 'readyState', {get: () => 4});
    Object.defineProperty(request, 'status', {get: () => status});
    Object.defineProperty(request, 'responseText', {get: () => text});
    Object.defineProperty(request, 'response', {get: () => text});
    request.getAllResponseHeaders = () => contentType
      ? 'content-type: ' + contentType + '\r\n' : '';
    request.getResponseHeader = (name) =>
      String(name).toLowerCase() === 'content-type' ? contentType : null;
    if (typeof request.onreadystatechange === 'function') request.onreadystatechange();
    if (typeof request.onload === 'function') request.onload();
    if (typeof request.onloadend === 'function') request.onloadend();
  }

  function parse(text) {
    try { return JSON.parse(text); } catch (e) { return null; }
  }

  XMLHttpRequest.prototype.open = function (method, url) {
    this.__mirror = {method: method || 'GET', url: url};
    return originalOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function (body) {
    const request = this;
    const target = targetUrl(this.__mirror ? this.__mirror.url : '',
      typeof body === 'string' ? parse(body) : body);
    if (target === null) return originalSend.apply(this, arguments);
    if (target.indexOf('/_mirror-report/') === 0) {
      const text = typeof mirror.report === 'string'
        ? mirror.report : JSON.stringify(mirror.report);
      if (mirror.report) { answer(request, 200, text, 'application/json'); return; }
    }
    // Everything else: a real request to the mirror's own routes.
    const forward = new XMLHttpRequest();
    forward.open(this.__mirror.method, target, true);
    forward.onload = () => answer(request, forward.status, forward.responseText,
      forward.getResponseHeader('content-type'));
    forward.onerror = () => answer(request, 0, '', null);
    forward.send(body);
  };

  if (originalFetch) {
    window.fetch = function (input, init) {
      const rawUrl = typeof input === 'string' ? input
        : (input && input.url) || '';
      const body = init && init.body
        ? (typeof init.body === 'string' ? parse(init.body) : init.body) : null;
      const target = targetUrl(rawUrl, body);
      if (target === null) return originalFetch(input, init);
      if (target.indexOf('/_mirror-report/') === 0 && mirror.report) {
        const text = typeof mirror.report === 'string'
          ? mirror.report : JSON.stringify(mirror.report);
        return Promise.resolve(new Response(text,
          {status: 200, headers: {'content-type': 'application/json'}}));
      }
      return originalFetch(target, init);
    };
  }
})();
"""


def loader_js() -> str:
    """The fetch shim written next to the mirrored app (see `_LOADER_JS`)."""
    return _LOADER_JS.replace("%API_PREFIXES%",
                              json.dumps(sorted(REMOTE_ORIGINS.values())))


def write_loader(mirror_dir: Path) -> Path:
    target = app_dir(mirror_dir) / "_mirror-loader.js"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(loader_js())
    return target


def mirror_all(data_dir: Path, only_missing: bool = True, get=None) -> list[Path]:
    """Mirror every archived report in `data_dir/raw`; returns the pages written.

    The app shell is copied once, then each page is built from the raw JSON you
    already have — so after the first run this needs no network, which is the
    point of running it after `shotledger rebuild` and not only as you go.
    """
    data_dir = Path(data_dir)
    raw_dir = data_dir / "raw"
    if not raw_dir.exists():
        return []
    payloads = {}
    for path in sorted(raw_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(f"warning: skipping unreadable {path.name}: {exc}", flush=True)
            continue
        payloads[str(payload.get("Id") or path.stem)] = payload
    pending = [rid for rid in sorted(payloads)
               if not (only_missing and report_file(data_dir / "mirror", rid).exists())]
    if not pending:
        return []
    try:
        mirror_app(data_dir / "mirror", get=get)
    except Exception as exc:  # noqa: BLE001 - reported once, not per report
        raise RuntimeError(f"could not copy the TrackMan report app: {exc}") from exc
    shell = (app_dir(data_dir / "mirror") / "index.html").read_text()
    pages = []
    for report_id in pending:
        target = report_file(data_dir / "mirror", report_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page_html(report_id, json.dumps(payloads[report_id],
                                                          separators=(",", ":")), shell))
        pages.append(target)
    return pages


def report_payload_path(data_dir: Path, report_id: str) -> Path | None:
    """The archived raw JSON for a report id, trying the share-link id too.

    A share link can carry a different id from the report inside it, so look at
    both before saying a report isn't archived.
    """
    raw_dir = Path(data_dir) / "raw"
    direct = raw_dir / f"{report_id}.json"
    if direct.exists():
        return direct
    for path in sorted(raw_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if str(payload.get("Id") or "") == report_id:
            return path
    return None


def ref_from_payload(ref: ReportRef, payload: dict) -> ReportRef:
    """The report's own id and settings win over the ones in the link."""
    environment = (payload or {}).get("Environment") or {}
    return ReportRef(
        report_id=str((payload or {}).get("Id") or ref.report_id),
        ball_type=ref.ball_type,
        altitude=_first(environment.get("Altitude"), ref.altitude),
        temperature=_first(environment.get("Temperature"), ref.temperature),
    )


def mirrored_report_ids(mirror_dir: Path) -> list[str]:
    """Report ids with a saved mirror page."""
    return sorted(p.stem for p in Path(mirror_dir).glob("*.html"))


def _rewrite_shell(shell: str) -> str:
    """Make the copied app self-contained: its API hosts become local prefixes.

    `<base>` is a mirror of this folder's `app/`, so the app's own `./static/…`
    tags and its inline webpack map land on the copy — nothing in a mirrored page
    resolves against TrackMan, which is what makes it work after the link dies.
    The mirror pages and the app entry point set their own `<base>` (they sit at
    different depths); this one is for `/_mirror_app/index.html` opened directly.

    The local prefix names are prefixed with a dot (`./_trackman-api`) so they
    survive whatever `<base>` says: an absolute path would resolve against the
    server root, and a page opened from disk has none. The loader shim resolves
    them back to the real routes.
    """
    html = shell
    if _BASE_RE.search(html):
        html = _BASE_RE.sub(f'<base href="./">', html, count=1)
    elif "<head>" in html:
        html = html.replace("<head>", '<head><base href="./">', 1)
    for origin, prefix in REMOTE_ORIGINS.items():
        html = html.replace(origin, f".{prefix}")
    return html


def _rewrite_assets(text: str) -> str:
    """Point the app's bundles at the local API tree.

    A bundle builds its URLs by concatenation (`"".concat("/_trackman-api",
    "/api/reports")`), which is already absolute: the browser resolves it at the
    host root, where the dashboard serves it. Only the report page, which sits at
    `/<report-id>` and `<base>`s its own depth, needs the dotted form.
    """
    for origin, prefix in REMOTE_ORIGINS.items():
        text = text.replace(origin, prefix)
    return text


def _decode(content: bytes) -> str | None:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text


def _first(*values):
    for value in values:
        if value is not None:
            return value
    return None

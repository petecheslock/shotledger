"""Parsing of TrackMan report URLs (shared reports and historical activities)."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlparse

_REPORT_ID_RE = re.compile(r"^[0-9a-fA-F-]{8,}$")

REPORT_PAGE_URL = "https://web-dynamic-reports.trackmangolf.com/"


@dataclass(frozen=True)
class ReportRef:
    report_id: str
    ball_type: str | None = None
    altitude: float | None = None
    temperature: float | None = None
    # A report can reach you two ways: a link someone shared to you carries a
    # report id in `r`; a link to one of your own sessions, kept in your account
    # history, carries an activity id in `a`. TrackMan serves those from two
    # different API paths, so keep which one this came from.
    kind: str = "share"

    @property
    def is_activity(self) -> bool:
        return self.kind == "activity"

    def _query(self) -> dict:
        query = {"a" if self.is_activity else "r": self.report_id}
        if self.ball_type:
            query["nd_ballType"] = self.ball_type
        if self.altitude is not None:
            query["nd_altitude"] = _trim(self.altitude)
        if self.temperature is not None:
            query["nd_temperature"] = _trim(self.temperature)
        return query

    def share_url(self) -> str:
        """Rebuild a clickable URL from the parsed pieces.

        Reports scraped from a bare id (no original URL) still get a link worth
        keeping: the report id plus the normalization settings we fetched it with.
        The id goes back the way it came (`r` for a share, `a` for an activity),
        because a rebuilt link is only clickable if the app reads the same
        parameter it read the first time.
        """
        return f"{REPORT_PAGE_URL}?{urlencode(self._query())}"


def live_share_url(url: str, payload: dict) -> str:
    """The URL TrackMan's own report payload says this report has.

    A payload carries a canonical ``Id`` that can differ from the id in the link
    you were given (a re-shared or re-issued report). Trust the payload for the
    *live* link you re-open in a browser, and keep the id you scraped as the
    archive key.

    The payload's ``Id`` is the report's own id in either case — for an activity
    it is the activity id TrackMan will reload the session from. So the canonical
    id goes back into whichever id parameter opened this URL.
    """
    report_id = (payload or {}).get("Id")
    if not report_id or "://" not in url:
        return url
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    key = "a" if (query.get("a") or []) else "r"
    if str(report_id) == (query.get(key) or [None])[0]:
        return url
    query[key] = [str(report_id)]
    return f"{parsed._replace(query=urlencode(query, doseq=True)).geturl()}"


def report_id_in(url: str) -> str | None:
    """The report/activity id in a URL (``r=`` for a share, ``a=`` for an
    activity), or None for a bare id / bad URL."""
    if "://" not in url:
        return None
    query = parse_qs(urlparse(url).query)
    for key in ("r", "a"):
        ids = query.get(key) or []
        if ids:
            return ids[0]
    return None


def parse_share_url(url: str) -> ReportRef:
    """Extract the report id and normalization settings from a report URL.

    Accepts a full web-dynamic-reports URL (or a bare report id) and reads the id
    plus ``nd_ballType`` / ``nd_altitude`` / ``nd_temperature`` params. A shared
    report carries its id in ``r``; a historical activity link — one you reach from
    your own session history rather than a share — carries it in ``a``. Both are
    the same shape of payload once fetched, only from a different API path, so the
    difference is kept on the ref's `kind`.
    """
    url = url.strip()
    if "://" not in url:
        candidate = url
    else:
        query = parse_qs(urlparse(url).query)
        ids = query.get("r") or []
        kind = "share"
        if not ids:
            ids = query.get("a") or []
            kind = "activity"
        if not ids:
            raise ValueError(
                "No report id found: expected an 'r=<id>' (shared report) or "
                "'a=<id>' (your own activity) query parameter in the TrackMan URL."
            )
        candidate = ids[0]
        return ReportRef(
            report_id=candidate,
            ball_type=(query.get("nd_ballType") or [None])[0],
            altitude=_to_float((query.get("nd_altitude") or [None])[0]),
            temperature=_to_float((query.get("nd_temperature") or [None])[0]),
            kind=kind,
        )
    if not _REPORT_ID_RE.match(candidate):
        raise ValueError(f"Could not find a TrackMan report id in: {url!r}")
    return ReportRef(report_id=candidate)


def _to_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _trim(value: float) -> str:
    """42.0 → '42' so rebuilt links look like the ones people paste."""
    return str(int(value)) if float(value).is_integer() else str(value)

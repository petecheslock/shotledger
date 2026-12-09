"""Parsing of TrackMan share-report URLs."""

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

    def share_url(self) -> str:
        """Rebuild a clickable share URL from the parsed pieces.

        Reports scraped from a bare id (no original URL) still get a link worth
        keeping: the report id plus the normalization settings we fetched it with.
        """
        query = {"r": self.report_id}
        if self.ball_type:
            query["nd_ballType"] = self.ball_type
        if self.altitude is not None:
            query["nd_altitude"] = _trim(self.altitude)
        if self.temperature is not None:
            query["nd_temperature"] = _trim(self.temperature)
        return f"{REPORT_PAGE_URL}?{urlencode(query)}"


def live_share_url(url: str, payload: dict) -> str:
    """The share URL TrackMan's own report payload says this report has.

    A payload carries a canonical ``Id`` that can differ from the id in the link
    you were given (a re-shared or re-issued report). Trust the payload for the
    *live* link you re-open in a browser, and keep the id you scraped as the
    archive key.
    """
    report_id = (payload or {}).get("Id")
    if not report_id or str(report_id) == report_id_in(url) or "://" not in url:
        return url
    query = parse_qs(urlparse(url).query)
    query["r"] = [str(report_id)]
    return f"{urlparse(url)._replace(query=urlencode(query, doseq=True)).geturl()}"


def report_id_in(url: str) -> str | None:
    """The ``r=`` report id in a share URL, or None for a bare id / bad URL."""
    if "://" not in url:
        return None
    ids = parse_qs(urlparse(url).query).get("r") or []
    return ids[0] if ids else None


def parse_share_url(url: str) -> ReportRef:
    """Extract the report id and normalization settings from a share URL.

    Accepts a full web-dynamic-reports URL (or a bare report id) and reads the
    ``r`` plus ``nd_ballType`` / ``nd_altitude`` / ``nd_temperature`` params.
    """
    url = url.strip()
    if "://" not in url:
        candidate = url
    else:
        query = parse_qs(urlparse(url).query)
        ids = query.get("r") or []
        if not ids:
            raise ValueError(
                "No report id found: expected an 'r=<id>' query parameter "
                "in the TrackMan share URL."
            )
        candidate = ids[0]
        return ReportRef(
            report_id=candidate,
            ball_type=(query.get("nd_ballType") or [None])[0],
            altitude=_to_float((query.get("nd_altitude") or [None])[0]),
            temperature=_to_float((query.get("nd_temperature") or [None])[0]),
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

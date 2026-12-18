"""Fetch report JSON from the TrackMan reports API (no login required)."""

import requests

from .urlutil import ReportRef


class ReportFetchError(Exception):
    """Raised when a report cannot be fetched or is empty/expired."""


def _default_post(url, json, timeout, headers):
    resp = requests.post(url, json=json, timeout=timeout, headers=headers)
    resp.raise_for_status()

    class _R:
        status_code = resp.status_code

        def raise_for_status(self):
            pass

        @staticmethod
        def json():
            return resp.json()
    return _R()


def fetch_report(ref: ReportRef, post=None, api_url: str | None = None, timeout: float = 30.0):
    """POST to the reports API and return the raw report payload.

    A shared report and one of your own historical activities are fetched from the
    same service but different paths, and keyed differently: a share posts its id
    as ``ReportId`` to `getreport`, an activity posts its id as ``ActivityId`` to
    `getactivityreport`. Everything after the fetch — normalization, payload shape,
    parsing — is identical, so only the request differs here.
    """
    post = post or _default_post
    from .config import api_url_for
    api_url = api_url_for(ref.kind, api_url)
    id_key = "ActivityId" if ref.is_activity else "ReportId"
    body = {
        id_key: ref.report_id,
        "Altitude": ref.altitude,
        "Temperature": ref.temperature,
        "BallType": ref.ball_type,
    }
    headers = {
        "origin": "https://web-dynamic-reports.trackmangolf.com",
        "referer": "https://web-dynamic-reports.trackmangolf.com/",
        "user-agent": "shotledger/0.1",
    }
    try:
        resp = post(api_url, json=body, timeout=timeout, headers=headers)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001 - normalize all transport errors
        raise ReportFetchError(
            f"Could not fetch report {ref.report_id}: {exc}. "
            "The report link may have expired or the network may be unavailable."
        ) from exc
    if not isinstance(payload, dict) or not payload.get("StrokeGroups"):
        raise ReportFetchError(
            f"Report {ref.report_id} came back empty. The link may have expired, "
            "or no shots were included in it."
        )
    return payload


def _default_get(url, timeout, headers):
    resp = requests.get(url, timeout=timeout, headers=headers)
    resp.raise_for_status()

    class _R:
        status_code = resp.status_code

        @staticmethod
        def content():
            return resp.content

        @staticmethod
        def json():
            return resp.json()
    return _R()


def fetch_json(url: str, get=None, timeout: float = 30.0):
    """GET a URL and return its raw bytes.

    Used by the report mirror to copy the remote report page and its JS/CSS.
    Raises whatever the transport raises; callers decide how loud to be.
    """
    get = get or _default_get
    return get(url, timeout=timeout, headers={"user-agent": "shotledger/0.1"}).content()


def report_link_alive(ref: ReportRef, post=None, api_url: str | None = None,
                      timeout: float = 30.0) -> bool:
    """Whether a report link still resolves — fetched and discarded.

    Works for either kind on the ref (a share or one of your own activities),
    because `fetch_report` picks the endpoint from `ref.kind`. True only when the
    API returns a non-empty payload; an expired link answers 200 with nothing in
    it, so a status code alone is not the answer.
    """
    try:
        payload = fetch_report(ref, post=post, api_url=api_url, timeout=timeout)
    except ReportFetchError:
        return False
    return bool(payload.get("StrokeGroups"))

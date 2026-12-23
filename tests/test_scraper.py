import pytest

from shotledger.scraper import fetch_report, ReportFetchError
from shotledger.urlutil import parse_share_url
from conftest import SHARE_URL, REPORT_ID, ACTIVITY_URL, ACTIVITY_ID


def make_fake_post(payload, status=200, calls=None):
    def fake_post(url, json=None, timeout=None, headers=None):
        if calls is not None:
            calls.append((url, json))

        class Resp:
            def __init__(self):
                self.status_code = status
            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f"HTTP {self.status_code}")
            def json(self):
                return payload
        return Resp()
    return fake_post


def test_fetch_report_posts_report_id_and_normalization(primary_report):
    calls = []
    ref = parse_share_url(SHARE_URL)
    payload = fetch_report(ref, post=make_fake_post(primary_report, calls=calls))
    url, body = calls[0]
    assert url == "https://golf-player-activities.trackmangolf.com/api/reports/getreport"
    assert body["ReportId"] == REPORT_ID
    assert body["BallType"] == "Premium"
    assert body["Altitude"] == 0.0
    assert body["Temperature"] == 25.0
    assert payload["Id"] == REPORT_ID


def test_fetch_report_allows_none_normalization(primary_report):
    calls = []
    ref = parse_share_url("https://web-dynamic-reports.trackmangolf.com/?r=xyz")
    fetch_report(ref, post=make_fake_post(primary_report, calls=calls))
    _, body = calls[0]
    assert body == {"ReportId": "xyz", "Altitude": None, "Temperature": None, "BallType": None}


def test_fetch_report_http_error_raises_clean_error():
    ref = parse_share_url(SHARE_URL)
    with pytest.raises(ReportFetchError):
        fetch_report(ref, post=make_fake_post({}, status=404))


def test_fetch_report_empty_body_raises_clean_error():
    ref = parse_share_url(SHARE_URL)
    with pytest.raises(ReportFetchError):
        fetch_report(ref, post=make_fake_post({}, status=200))


def test_activity_url_posts_activity_id_to_activity_endpoint(primary_report):
    # A link to one of your own sessions is fetched by ActivityId from the sibling
    # getactivityreport path, not by ReportId from getreport. The id under test is
    # a real activity in the archive, and the mock API answers with the report
    # that activity resolves to.
    calls = []
    ref = parse_share_url(ACTIVITY_URL)
    fetch_report(ref, post=make_fake_post(primary_report, calls=calls))
    url, body = calls[0]
    assert url == ("https://golf-player-activities.trackmangolf.com"
                   "/api/reports/getactivityreport")
    assert body == {"ActivityId": ACTIVITY_ID, "Altitude": 0.0,
                    "Temperature": 25.0, "BallType": "Premium"}


def test_activity_endpoint_follows_a_mock_api_override(primary_report):
    # Pointing SHOTLEDGER_API_URL (here, api_url) at a double moves the activity
    # endpoint under the same double, so tests never reach the real host.
    calls = []
    ref = parse_share_url("https://x.test/?a=zzz")
    fetch_report(ref, api_url="http://mock.local/getreport",
                 post=make_fake_post(primary_report, calls=calls))
    assert calls[0][0] == "http://mock.local/getactivityreport"


def test_bare_id_still_fetches_as_a_shared_report(primary_report):
    # A bare id carries no kind, so it keeps the old share behaviour unchanged.
    calls = []
    fetch_report(parse_share_url(REPORT_ID),
                 post=make_fake_post(primary_report, calls=calls))
    assert calls[0][0].endswith("/api/reports/getreport")
    assert calls[0][1] == {"ReportId": REPORT_ID, "Altitude": None,
                           "Temperature": None, "BallType": None}

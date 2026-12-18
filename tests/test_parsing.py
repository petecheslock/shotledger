import pytest

from shotledger.units import mps_to_mph, m_to_yd
from shotledger.urlutil import parse_share_url, ReportRef
from conftest import SHARE_URL, ACTIVITY_URL, ACTIVITY_ID


def test_meters_to_yards():
    # 108.33912719506742 m = 118.48111... yd (1 yd = exactly 0.9144 m)
    assert m_to_yd(108.33912719506742) == pytest.approx(118.48111, abs=1e-4)
    assert m_to_yd(0) == 0.0
    assert m_to_yd(-9.665863866086307) == pytest.approx(-10.5707, abs=1e-3)


def test_mps_to_mph():
    assert mps_to_mph(32.451) == pytest.approx(72.592, abs=1e-2)
    assert mps_to_mph(0) == 0.0


def test_parse_share_url_extracts_id_and_normalization():
    ref = parse_share_url(SHARE_URL)
    assert isinstance(ref, ReportRef)
    assert ref.report_id == "00000000-0000-4000-8000-000000000000"
    assert ref.ball_type == "Premium"
    assert ref.altitude == 0.0
    assert ref.temperature == 25.0


def test_parse_share_url_defaults_when_no_normalization_params():
    ref = parse_share_url("https://web-dynamic-reports.trackmangolf.com/?r=abc-123")
    assert ref.report_id == "abc-123"
    assert ref.ball_type is None
    assert ref.altitude is None
    assert ref.temperature is None


def test_parse_share_url_rejects_url_without_report_id():
    with pytest.raises(ValueError):
        parse_share_url("https://web-dynamic-reports.trackmangolf.com/?x=1")


def test_parse_share_url_rejects_garbage():
    with pytest.raises(ValueError):
        parse_share_url("not a url at all")


def test_parse_share_url_reads_activity_id_and_kind():
    ref = parse_share_url(ACTIVITY_URL)
    assert ref.report_id == ACTIVITY_ID
    assert ref.kind == "activity" and ref.is_activity
    assert ref.ball_type == "Premium"
    assert ref.altitude == 0.0 and ref.temperature == 25.0


def test_parse_share_url_share_kind_is_share():
    assert parse_share_url(SHARE_URL).kind == "share"


def test_activity_ref_rebuilds_url_with_activity_param():
    # A rebuilt link must use `a=`, or the app would read it as a (nonexistent)
    # shared report.
    url = parse_share_url(ACTIVITY_URL).share_url()
    assert f"a={ACTIVITY_ID}" in url and "r=" not in url


def test_parse_share_url_error_names_both_id_parameters():
    with pytest.raises(ValueError) as exc:
        parse_share_url("https://web-dynamic-reports.trackmangolf.com/?dm=c")
    assert "r=<id>" in str(exc.value) and "a=<id>" in str(exc.value)

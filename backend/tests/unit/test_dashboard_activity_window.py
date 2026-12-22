"""Activity-chart window anchoring: normally trailing 14 days ending today;
when no audit falls in that window, anchor to the most recent audit date so
the chart shows the last 14 days of actual activity instead of a flat zero.
"""
from datetime import date, timedelta

from app.routers.dashboard import _activity_window


def test_window_ends_today_when_recent_audits_exist():
    today = date(2026, 12, 22)
    window, anchored = _activity_window(today, [date(2026, 12, 13), date(2026, 11, 20)])
    assert anchored is False
    assert window[-1] == today
    assert window[0] == today - timedelta(days=13)
    assert len(window) == 14


def test_window_anchors_to_latest_when_no_recent_audits():
    today = date(2026, 12, 22)
    window, anchored = _activity_window(today, [date(2026, 11, 20), date(2026, 11, 25)])
    assert anchored is True
    assert window[-1] == date(2026, 11, 25)
    assert window[0] == date(2026, 11, 12)


def test_window_anchors_when_latest_is_today_boundary():
    today = date(2026, 12, 22)
    # Exactly 13 days ago is inside the trailing window.
    window, anchored = _activity_window(today, [today - timedelta(days=13)])
    assert anchored is False
    assert window[-1] == today


def test_window_empty_org_ends_today():
    today = date(2026, 12, 22)
    window, anchored = _activity_window(today, [])
    assert anchored is False
    assert window[-1] == today
    assert len(window) == 14

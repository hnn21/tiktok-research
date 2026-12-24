from datetime import timedelta

import pytest

from tests.helpers import CHANNELS, NOW, SETTINGS, FakeApify, item
from tiktok_research.collect import SchemaChanged, collect
from tiktok_research.db import connect


def test_collect_keeps_history_and_reports_empty_channel():
    conn = connect(":memory:")
    gateway = FakeApify([item("1", views=None)], [item("1", views=9)], [item("2", "own")])
    failures = collect(conn, gateway, SETTINGS, CHANNELS, NOW)
    assert list(failures) == ["own"]
    assert conn.execute("SELECT views FROM snapshots").fetchone()[0] is None
    assert gateway.inputs[0]["resultsPerPage"] == 20
    collect(conn, gateway, SETTINGS, CHANNELS, NOW + timedelta(days=7))
    assert conn.execute("SELECT COUNT(*) FROM snapshots WHERE video_id='1'").fetchone()[0] == 2


def test_rerun_in_same_week_only_scans_failed_channels():
    conn = connect(":memory:")
    gateway = FakeApify([item("1")], [item("2", "own")])
    collect(conn, gateway, SETTINGS, CHANNELS, NOW)
    collect(conn, gateway, SETTINGS, CHANNELS, NOW + timedelta(hours=1))
    assert gateway.inputs[1]["profiles"] == ["own"]


def test_missing_required_field_writes_nothing():
    conn = connect(":memory:")
    bad = item("2")
    del bad["webVideoUrl"]
    with pytest.raises(SchemaChanged):
        collect(conn, FakeApify([item("1"), bad]), SETTINGS, CHANNELS, NOW)
    assert conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0


def test_flags_possible_gap_when_every_video_is_new():
    conn = connect(":memory:")
    one = CHANNELS[:1]
    later = NOW + timedelta(days=7)
    new = [item(str(i), days=-1) for i in range(10, 20)]
    gateway = FakeApify([item("1")], new)
    collect(conn, gateway, SETTINGS, one, NOW)
    collect(conn, gateway, SETTINGS, one, later)
    gaps = [r[0] for r in conn.execute("SELECT gap FROM channel_scans ORDER BY scanned_at")]
    assert gaps == [0, 1]

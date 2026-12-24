import os
from datetime import timedelta

from tests.helpers import NOW, SETTINGS, WEEK, FakeApify
from tests.test_score import seeded
from tiktok_research.budget import record
from tiktok_research.download import affordable, download_week, purge
from tiktok_research.score import fill_selection


def ready():
    conn = seeded()
    fill_selection(conn, WEEK, NOW, SETTINGS.select)
    return conn


def test_downloads_once_and_marks_failures(tmp_path):
    conn, gateway = ready(), FakeApify(broken={"90"})
    result = download_week(conn, gateway, SETTINGS, WEEK, 2, tmp_path, NOW)
    assert result == {"downloaded": 3, "failed": 1, "skipped": 0}
    assert len(gateway.inputs) == 2  # video lỗi được thử lại đúng một lần
    status = conn.execute("SELECT status FROM selections WHERE video_id='90'").fetchone()[0]
    assert status == "failed"
    download_week(conn, gateway, SETTINGS, WEEK, 2, tmp_path, NOW)
    assert len(gateway.inputs) == 2


def test_manual_file_is_accepted_without_paying(tmp_path):
    conn, gateway = ready(), FakeApify()
    for row in conn.execute("SELECT video_id FROM selections"):
        (tmp_path / f"{row[0]}.mp4").write_bytes(b"x")
    assert download_week(conn, gateway, SETTINGS, WEEK, 2, tmp_path, NOW)["downloaded"] == 0
    assert gateway.inputs == []


def test_keeps_money_for_remaining_scans(tmp_path):
    conn = ready()
    # Còn 2 lần quét trong tháng x 15 kênh x 10 video x 0,005 = 1,5 USD phải giữ lại.
    record(conn, "x", "apify", NOW, 0, 3.4)
    assert affordable(conn, SETTINGS, 15, NOW) == 0
    result = download_week(conn, FakeApify(), SETTINGS, WEEK, 15, tmp_path, NOW)
    assert result == {"downloaded": 0, "failed": 0, "skipped": 4}


def test_purge_removes_only_old_videos(tmp_path):
    for name, days in (("old", 31), ("new", 29)):
        path = tmp_path / f"{name}.mp4"
        path.write_bytes(b"x")
        stamp = (NOW - timedelta(days=days)).timestamp()
        os.utime(path, (stamp, stamp))
    assert purge(tmp_path, 30, NOW) == 1
    assert [p.stem for p in tmp_path.iterdir()] == ["new"]

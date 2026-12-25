import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.helpers import NOW, SETTINGS
from tiktok_research.budget import BudgetExceeded, reserve, run_actor, settle, spent
from tiktok_research.db import SCHEMA, backup_weekly, connect


def old_database(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO channels VALUES('a','brand','tay_trang',1)")
    conn.execute("INSERT INTO runs VALUES(1,'collect','apify','2027-01-13T00:00:00',5,1.5,NULL)")
    conn.commit()
    conn.close()


def test_upgrade_backs_up_and_keeps_data(tmp_path):
    path = tmp_path / "research.db"
    old_database(path)
    conn = connect(path)
    assert conn.execute("SELECT username, per_scan FROM channels").fetchone()[:] == ("a", None)
    assert spent(conn, "apify", NOW) == 1.5
    backups = list((tmp_path / "backups").glob("*.db"))
    assert len(backups) == 1
    assert sqlite3.connect(backups[0]).execute("SELECT COUNT(*) FROM channels").fetchone()[0] == 1
    connect(path)
    assert len(list((tmp_path / "backups").glob("*.db"))) == 1


def test_two_programs_can_open_a_new_or_old_database_at_once(tmp_path):
    old_database(tmp_path / "old.db")
    for name in ("old.db", "new.db"):
        with ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda _: connect(tmp_path / name).close(), range(6)))
        columns = connect(tmp_path / name).execute("PRAGMA table_info(channels)").fetchall()
        assert [c["name"] for c in columns].count("per_scan") == 1


def test_killed_call_keeps_its_reservation():
    class Killed:
        def run(self, *args, **kwargs):
            raise KeyboardInterrupt

    conn = connect(":memory:")
    with pytest.raises(KeyboardInterrupt):
        run_actor(conn, Killed(), SETTINGS, "collect", "x", {}, 100, 0.005, NOW)
    assert spent(conn, "apify", NOW) == 0.5
    assert conn.execute("SELECT state FROM runs").fetchone()[0] == "reserved"


def test_settling_replaces_the_reservation():
    conn = connect(":memory:")
    run_id = reserve(conn, "analyze", "gemini", 0.4, 0.5, NOW)
    with pytest.raises(BudgetExceeded):
        reserve(conn, "analyze", "gemini", 0.2, 0.5, NOW)
    settle(conn, run_id, 1, 0.1)
    assert spent(conn, "gemini", NOW) == 0.1


def test_upgrade_frees_videos_from_channels_and_keeps_every_measure(tmp_path):
    path = tmp_path / "research.db"
    old_database(path)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO videos VALUES('1','a','u','c','[]','2027-01-01',30,'m',1,0,0)")
    conn.execute("INSERT INTO snapshots VALUES('1','2027-01-02',5,1,1,1,1)")
    conn.commit()
    conn.close()
    conn = connect(path)
    assert conn.execute("SELECT username, platform FROM videos").fetchone()[:] == ("a", "tiktok")
    assert conn.execute("SELECT views FROM snapshots").fetchone()[0] == 5
    conn.execute("INSERT INTO videos(id, username, url, created_at) VALUES('2','la','u','x')")
    with pytest.raises(sqlite3.IntegrityError):  # số đo vẫn phải thuộc một video có thật
        conn.execute("INSERT INTO snapshots(video_id, scanned_at) VALUES('khong','x')")
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_weekly_backup_runs_once_and_keeps_eight(tmp_path):
    path = tmp_path / "research.db"
    connect(path).close()
    folder = tmp_path / "backups"
    folder.mkdir(exist_ok=True)
    for i in range(10):
        old = folder / f"research-2020010{i}.db"
        old.write_bytes(b"x")
        os.utime(old, (1000 + i, 1000 + i))
    assert backup_weekly(path)
    assert not backup_weekly(path)
    names = {p.name for p in folder.glob("*.db")}
    assert len(names) == 8 and "research-20200102.db" not in names


def test_upgrade_puts_old_videos_into_the_right_part(tmp_path):
    path = tmp_path / "research.db"
    conn = connect(path)
    for sql in ("ALTER TABLE videos DROP COLUMN author_id", "ALTER TABLE videos DROP COLUMN author_name",
                "ALTER TABLE videos DROP COLUMN has_shop", "ALTER TABLE videos DROP COLUMN part",
                "ALTER TABLE queue DROP COLUMN part", "DROP TABLE samples", "PRAGMA user_version = 2",
                "INSERT INTO channels(username, grp, product) VALUES('a','brand','')"):
        conn.execute(sql)
    for video_id, name in (("1", "a"), ("2", "la")):
        conn.execute("INSERT INTO videos(id, username, url, created_at) VALUES(?,?,'u','x')", (video_id, name))
        conn.execute("INSERT INTO queue(video_id, url, added_at) VALUES(?,'u','x')", (video_id,))
    conn.commit()
    conn.close()
    conn = connect(path)
    for table, key in (("videos", "id"), ("queue", "video_id")):
        rows = conn.execute(f"SELECT {key}, part FROM {table} ORDER BY 1").fetchall()
        assert [tuple(r) for r in rows] == [("1", "kenh"), ("2", "link")], table

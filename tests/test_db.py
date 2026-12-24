import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.helpers import NOW, SETTINGS
from tiktok_research.budget import BudgetExceeded, reserve, run_actor, settle, spent
from tiktok_research.db import SCHEMA, connect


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

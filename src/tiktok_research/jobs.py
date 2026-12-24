"""Một lượt chạy tại một thời điểm, dùng chung cho web, lệnh ttr và lịch tự động."""

import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tiktok_research.db import connect, iso

STALE = timedelta(minutes=2)


class JobBusy(RuntimeError):
    pass


class JobStopped(RuntimeError):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sweep(conn: sqlite3.Connection, now: datetime | None = None) -> None:
    """Đánh dấu lượt đã mất tín hiệu, ví dụ vì máy tắt."""
    now = now or utcnow()
    with conn:
        conn.execute(
            "UPDATE jobs SET status='interrupted', finished_at=?,"
            " error='App hoặc máy đã tắt khi đang chạy'"
            " WHERE status='running' AND heartbeat_at<?",
            (iso(now), iso(now - STALE)),
        )


def start(conn: sqlite3.Connection, week: str, source: str) -> int:
    sweep(conn)
    now = iso(utcnow())
    try:
        with conn:
            return conn.execute(
                "INSERT INTO jobs(week, source, started_at, heartbeat_at)"
                " VALUES(?,?,?,?)",
                (week, source, now, now),
            ).lastrowid
    except sqlite3.IntegrityError:
        raise JobBusy("Đang có một lượt quét khác. Hãy chờ lượt đó xong.") from None


def update(conn: sqlite3.Connection, job_id: int, step: str, done: int, total: int) -> None:
    with conn:
        changed = conn.execute(
            "UPDATE jobs SET step=?, done=?, total=? WHERE id=? AND status='running'",
            (step, done, total, job_id),
        ).rowcount
    if not changed:
        raise JobStopped("Lượt chạy này đã bị đóng")


def request_stop(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("UPDATE jobs SET stop_requested=1 WHERE status='running'")


def check_stop(conn: sqlite3.Connection, job_id: int) -> None:
    row = conn.execute(
        "SELECT status, stop_requested FROM jobs WHERE id=?", (job_id,)
    ).fetchone()
    if row["stop_requested"] or row["status"] != "running":
        raise JobStopped("Đã dừng theo yêu cầu")


def finish(
    conn: sqlite3.Connection, job_id: int, status: str, notes: list[str],
    error: str | None = None,
) -> None:
    with conn:
        conn.execute(
            "UPDATE jobs SET status=?, notes=?, error=?, finished_at=?"
            " WHERE id=? AND status='running'",
            (status, json.dumps(notes, ensure_ascii=False), error, iso(utcnow()), job_id),
        )


def current(conn: sqlite3.Connection) -> sqlite3.Row | None:
    sweep(conn)
    return conn.execute("SELECT * FROM jobs WHERE status='running'").fetchone()


def recent(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        """SELECT j.*,
             (SELECT COALESCE(SUM(cost_usd),0) FROM runs WHERE job_id=j.id) AS cost
           FROM jobs j ORDER BY j.id DESC LIMIT ?""", (limit,),
    )
    return [{**dict(r), "notes": json.loads(r["notes"])} for r in rows]


class Heartbeat:
    """Luồng riêng báo còn sống, vì một lời gọi dịch vụ có thể kéo dài nhiều phút."""

    def __init__(self, path: Path, job_id: int, every: float = 20):
        self._path, self._job_id, self._every = path, job_id, every
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._beat, daemon=True)

    def _beat(self) -> None:
        conn = connect(self._path)
        try:
            while not self._stop.wait(self._every):
                try:
                    with conn:
                        conn.execute(
                            "UPDATE jobs SET heartbeat_at=? WHERE id=? AND status='running'",
                            (iso(utcnow()), self._job_id),
                        )
                except sqlite3.OperationalError:
                    continue  # Cơ sở dữ liệu đang bận, thử lại ở nhịp sau.
        finally:
            conn.close()

    def __enter__(self) -> "Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, *_) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


Progress = Callable[[int, int], None]

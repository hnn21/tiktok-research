"""Tự bóc kịch bản khi hàng chờ có video, miễn là app đang mở."""

import time

from fastapi import FastAPI

from tiktok_research import jobs
from tiktok_research.db import connect
from tiktok_research.pipeline import database_path, missing_keys
from tiktok_research.process import workable
from tiktok_research.web.routes.runs import launch

SWITCH = "auto_process"


def is_on(conn) -> bool:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (SWITCH,)).fetchone()
    return row is None or row[0] == "1"


def switch(conn, on: bool) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (SWITCH, str(int(on))))


def tick(app: FastAPI) -> bool:
    """Một lần xem hàng chờ; chỉ mở lượt chạy khi có việc làm được trong hạn mức."""
    root = app.state.root
    conn = connect(database_path(root))
    try:
        if not is_on(conn) or missing_keys(root, app.state.settings) or jobs.current(conn):
            return False
        if not workable(conn, app.state.settings, root / "data/videos", jobs.utcnow()):
            return False
        return launch(app, conn, ("process",), "auto")
    finally:
        conn.close()


def watch(app: FastAPI, every: float = 10) -> None:
    while True:
        time.sleep(every)
        try:
            tick(app)
        except Exception as exc:  # Luồng nền không được chết vì một lần bận cơ sở dữ liệu.
            print(f"Hàng chờ tạm lỗi: {type(exc).__name__}")

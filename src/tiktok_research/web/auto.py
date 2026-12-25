"""Tự bóc kịch bản khi hàng chờ có video, miễn là app đang mở."""

import time

from fastapi import FastAPI

from tiktok_research import jobs
from tiktok_research.db import connect
from tiktok_research.pipeline import PARTS, database_path, missing_keys
from tiktok_research.process import workable
from tiktok_research.web.routes.runs import is_auto, launch


def tick(app: FastAPI) -> bool:
    """Một lần xem hàng chờ; chỉ mở lượt chạy khi có việc làm được trong hạn mức."""
    root = app.state.root
    conn = connect(database_path(root))
    try:
        if not is_auto(conn) or missing_keys(root, app.state.settings) or jobs.current(conn):
            return False
        for part in PARTS:
            if workable(conn, app.state.settings, root / "data/videos", jobs.utcnow(), part):
                return launch(app, conn, ("process",), f"auto-{part}")
        return False
    finally:
        conn.close()


def watch(app: FastAPI, every: float = 10) -> None:
    while True:
        time.sleep(every)
        try:
            tick(app)
        except Exception as exc:  # Luồng nền không được chết vì một lần bận cơ sở dữ liệu.
            print(f"Hàng chờ tạm lỗi: {type(exc).__name__}")

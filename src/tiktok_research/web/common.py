"""Phần dùng chung cho các trang: kết nối, bảo vệ yêu cầu và dựng giao diện."""

import secrets
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlparse

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import ChoiceLoader, Environment, PackageLoader, StrictUndefined

from tiktok_research import jobs
from tiktok_research.budget import spent
from tiktok_research.db import connect
from tiktok_research.formats import FILTERS
from tiktok_research.pipeline import STEPS, database_path

HOSTS = {"127.0.0.1", "localhost"}
MESSAGES = {
    "kenh-them": "Đã thêm kênh", "kenh-luu": "Đã lưu kênh", "kenh-dung": "Đã tạm dừng kênh",
    "kenh-mo": "Đã theo dõi lại kênh", "chay-ban": "Đang có một lượt quét khác",
    "chay-dung": "Sẽ dừng khi xong phần đang làm", "tn-luu": "Đã lưu thử nghiệm",
    "tn-xoa": "Đã xóa thử nghiệm", "tn-them": "Đã thêm ý tưởng vào Thử nghiệm",
}

env = Environment(
    loader=ChoiceLoader([
        PackageLoader("tiktok_research.web"), PackageLoader("tiktok_research"),
    ]),
    autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
)
env.filters.update(FILTERS)
env.globals["steps"] = STEPS


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = connect(database_path(request.app.state.root))
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]


def csrf_token(conn: sqlite3.Connection) -> str:
    """Giữ nguyên qua các lần mở app để form đang mở dở vẫn gửi được."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO meta VALUES('csrf', ?)", (secrets.token_urlsafe(32),)
        )
    return conn.execute("SELECT value FROM meta WHERE key='csrf'").fetchone()[0]


async def read_form(request: Request, conn: Conn) -> dict[str, str]:
    origin = request.headers.get("origin")
    if origin is not None and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Yêu cầu không đến từ app này")
    form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
    if not secrets.compare_digest(form.pop("csrf", "").encode(), csrf_token(conn).encode()):
        raise HTTPException(403, "Trang đã cũ. Hãy tải lại trang rồi thử lại")
    return form


Form = Annotated[dict[str, str], Depends(read_form)]


def job_state(conn: sqlite3.Connection) -> dict | None:
    row = jobs.current(conn)
    if row is None:
        return None
    label = STEPS.get(row["step"], "Đang chuẩn bị")
    if row["total"]:
        label += f" {row['done']}/{row['total']}"
    return {
        "id": row["id"], "step": row["step"], "label": label,
        "stopping": bool(row["stop_requested"]),
    }


def page(
    request: Request, conn: sqlite3.Connection, template: str, active: str,
    status: int = 200, **data,
) -> HTMLResponse:
    now: datetime = jobs.utcnow()
    settings = request.app.state.settings
    context = {
        "active": active, "csrf": csrf_token(conn), "job": job_state(conn),
        "message": MESSAGES.get(request.query_params.get("tb", ""), ""),
        "month": {
            "apify": spent(conn, "apify", now), "apify_cap": settings.apify.monthly_cap_usd,
            "gemini": spent(conn, "gemini", now), "gemini_cap": settings.gemini.monthly_cap_usd,
        },
        **data,
    }
    return HTMLResponse(env.get_template(template).render(context), status)


def go(path: str, message: str = "", anchor: str = "") -> RedirectResponse:
    url = quote(path, safe="/?=&%") + (f"?tb={message}" if message else "")
    return RedirectResponse(url + (f"#{anchor}" if anchor else ""), 303)


def root_of(request: Request) -> Path:
    return request.app.state.root

"""Phần dùng chung cho các trang: kết nối, bảo vệ yêu cầu và dựng giao diện."""

import secrets
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlencode, urlparse

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Environment, PackageLoader, StrictUndefined

from tiktok_research import jobs, pipeline
from tiktok_research.budget import spent
from tiktok_research.db import connect
from tiktok_research.formats import FILTERS
from tiktok_research.pipeline import LABELS, STEPS, database_path
from tiktok_research.sources import SOURCES

HOSTS = {"127.0.0.1", "localhost"}
# Mỗi tab trả lời một câu hỏi. Mục con đầu tiên là nơi mở ra khi bấm tab.
NAV = [
    ("Xem thị trường", [
        ("Báo cáo", "Xu hướng và đối thủ", [("report", "/", "")]),
        ("Kho video", "Tìm, lọc, xem từng video", [("search", "/tra-cuu", "")]),
    ]),
    ("Sản xuất", [
        ("Kịch bản DHC", "Đề xuất và kết quả quay thử", [
            ("scripts", "/kich-ban", "Kịch bản đề xuất"),
            ("experiments", "/thu-nghiem", "Quay thử"),
        ]),
    ]),
    ("Vận hành", [
        ("Lấy dữ liệu", "Quét kênh, dán link, đo view", [
            ("runs", "/chay", "Quét kênh"), ("intake", "/nap", "Dán link TOP ngành"),
            ("measure", "/nap/do-lai", "Đo lại view"), ("queue", "/nap/hang-cho", "Hàng chờ"),
        ]),
        ("Thiết lập", "Đối thủ, category, nguồn", [
            ("tracking", "/theo-doi", "Đối thủ"),
            ("channels", "/kenh", "Kênh DHC và cách quét"),
            ("categories", "/theo-doi/category", "Category"),
            ("source", "/theo-doi/nguon", "Nguồn và lưu trữ"),
        ]),
    ]),
]
MESSAGES = {
    "kenh-them": "Đã thêm kênh", "kenh-luu": "Đã lưu kênh", "kenh-dung": "Đã tạm dừng kênh",
    "kenh-mo": "Đã theo dõi lại kênh", "chay-ban": "Đang có một lượt quét khác",
    "chay-dung": "Sẽ dừng khi xong phần đang làm", "tn-luu": "Đã lưu thử nghiệm",
    "tn-xoa": "Đã xóa thử nghiệm", "tn-them": "Đã thêm kịch bản vào Quay thử",
    "nguon-luu": "Đã đổi nguồn dữ liệu. Lần quét tới sẽ dùng nguồn này",
    "nguon-khoa": "Chưa đổi. Nguồn này chưa có khóa trong file .env",
    "dt-luu": "Đã lưu danh sách đối thủ", "cat-luu": "Đã lưu category",
    "nap-luu": "Đã lưu. Video mới nằm trong hàng chờ, app tự bóc lần lượt",
    "nap-lai": "Đã đưa video vào hàng chờ", "nap-file": "Đã nhận file, video vào lại hàng chờ",
    "nap-bat": "Đã bật tự động bóc kịch bản", "nap-tat": "Đã tắt tự động bóc kịch bản",
    "thieu-khoa": "Thiếu khóa dịch vụ. Xem hướng dẫn ở Lấy dữ liệu, mục Quét kênh",
}

env = Environment(
    loader=PackageLoader("tiktok_research.web"),
    autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
)
env.filters.update(FILTERS)


def link(path: str, **params) -> str:
    """Địa chỉ kèm bộ lọc; bỏ giá trị trống để link ngắn và lưu dấu trang được."""
    query = urlencode({k: v for k, v in params.items() if v not in ("", None)})
    return path + (f"?{query}" if query else "")


env.globals.update(steps=STEPS, link=link, zip=zip)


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
    label = LABELS.get(row["step"], "Đang chuẩn bị")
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
        "active": active, "nav": NAV,
        "waiting_count": conn.execute("SELECT COUNT(*) FROM queue").fetchone()[0],
        "csrf": csrf_token(conn), "job": job_state(conn),
        "message": MESSAGES.get(request.query_params.get("tb", ""), ""),
        "source": settings.data.label,
        "costs": [
            (getattr(settings, s).label, used, getattr(settings, s).monthly_cap_usd)
            for s in SOURCES if (used := spent(conn, s, now)) or s == settings.source
        ] + [("Gemini", spent(conn, "gemini", now), settings.gemini.monthly_cap_usd)],
        **data,
    }
    return HTMLResponse(env.get_template(template).render(context), status)


def go(path: str, message: str = "", anchor: str = "") -> RedirectResponse:
    url = quote(path, safe="/?=&%") + (f"?tb={message}" if message else "")
    return RedirectResponse(url + (f"#{anchor}" if anchor else ""), 303)


def missing_keys(request: Request) -> list[str]:
    return pipeline.missing_keys(root_of(request), request.app.state.settings)


def root_of(request: Request) -> Path:
    return request.app.state.root

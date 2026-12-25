"""Nhận link video do người dùng dán và đưa vào hàng chờ, mỗi mã video một lần."""

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urljoin, urlparse

import httpx

from tiktok_research.config import VN
from tiktok_research.db import iso
from tiktok_research.validation import is_tiktok_url

PERIODS = {
    7: "TOP 7 ngày, Beauty & Care, Việt Nam", 30: "TOP 30 ngày, Beauty & Care, Việt Nam",
    0: "Video lẻ, không xếp hạng",
}
MAX_LINKS = 50


@dataclass(frozen=True)
class Item:
    rank: int
    video_id: str
    url: str


@dataclass
class Check:
    items: list[Item] = field(default_factory=list)
    new: list[Item] = field(default_factory=list)
    known: int = 0
    bad: list[str] = field(default_factory=list)
    repeated: int = 0


def video_link(url: str) -> tuple[str, str] | None:
    """Trả về (mã video, link chuẩn). Mọi dạng link của một video cho cùng một mã."""
    if "://" not in url:
        url = "https://" + url
    if not is_tiktok_url(url):
        return None
    match = re.match(r"/@([\w.-]*)/(?:video|photo)/(\d{10,25})(?:/|$)", urlparse(url).path)
    if not match:
        return None
    name, video_id = match.groups()
    return video_id, f"https://www.tiktok.com/@{name or 'user'}/video/{video_id}"


def is_short(url: str) -> bool:
    parsed = urlparse(url)
    return is_tiktok_url(url) and (
        parsed.hostname in ("vt.tiktok.com", "vm.tiktok.com") or parsed.path.startswith("/t/")
    )


def resolve_short(url: str) -> str | None:
    """Đọc địa chỉ đích của link rút gọn. Chỉ đi theo địa chỉ thuộc tiktok.com."""
    try:
        for _ in range(4):
            if video_link(url):
                return url
            if not is_short(url):
                return None
            response = httpx.get(url, follow_redirects=False, timeout=10)
            url = urljoin(url, response.headers.get("location", ""))
    except (httpx.HTTPError, ValueError):
        pass
    return None


def check_links(
    conn: sqlite3.Connection, text: str, resolve: Callable[[str], str | None] = resolve_short
) -> Check:
    """Hạng là số thứ tự dòng, nên một dòng sai không làm lệch hạng của dòng sau."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > MAX_LINKS:
        raise ValueError(f"Mỗi lần dán tối đa {MAX_LINKS} link")
    saved = {
        r[0] for r in conn.execute("SELECT video_id FROM analyses UNION SELECT video_id FROM queue")
    }
    check, seen = Check(), set()
    for rank, line in enumerate(lines, start=1):
        found = video_link((resolve(line) or "") if is_short(line) else line)
        if not found:
            check.bad.append(line)
        elif found[0] in seen:
            check.repeated += 1
        else:
            seen.add(found[0])
            item = Item(rank, *found)
            check.items.append(item)
            if item.video_id in saved:
                check.known += 1
            else:
                check.new.append(item)
    return check


def enqueue(conn: sqlite3.Connection, video_id: str, url: str, now: datetime) -> None:
    """Video đã có kịch bản hoặc đang chờ thì bỏ qua, để không trả tiền hai lần."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO queue(video_id, url, added_at) SELECT ?,?,?"
            " WHERE NOT EXISTS(SELECT 1 FROM analyses WHERE video_id=?)",
            (video_id, url, iso(now), video_id),
        )


def redo(conn: sqlite3.Connection, video_id: str, now: datetime) -> None:
    """Người dùng yêu cầu bóc lại hoặc thử lại; bản cũ được giữ khi có bản mới."""
    with conn:
        conn.execute(
            "INSERT INTO queue(video_id, url, added_at)"
            " SELECT video_id, url, ? FROM (SELECT video_id, url FROM queue WHERE video_id=?"
            " UNION ALL SELECT id, url FROM videos WHERE id=?) LIMIT 1"
            " ON CONFLICT(video_id) DO UPDATE SET status='waiting', reason='', attempts=0,"
            " next_try_at=NULL", (iso(now), video_id, video_id),
        )


def save_links(conn: sqlite3.Connection, check: Check, period: int, now: datetime) -> None:
    if period:
        today = now.astimezone(VN).date().isoformat()
        with conn:
            conn.executemany(
                "INSERT OR REPLACE INTO rankings VALUES(?,?,?,?)",
                [(today, period, i.rank, i.video_id) for i in check.items],
            )
    for item in check.new:
        enqueue(conn, item.video_id, item.url, now)

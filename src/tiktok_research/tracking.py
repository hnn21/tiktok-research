"""Màn hình Theo dõi: category và danh sách đối thủ hai cột."""

import re
import sqlite3
from urllib.parse import urlparse

from tiktok_research.channels import mark_imported, parse_username
from tiktok_research.validation import FormError


def categories(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM categories ORDER BY id")]


def active_categories(conn: sqlite3.Connection) -> list[str]:
    return [c["name"] for c in categories(conn) if c["active"]]


def save_categories(conn: sqlite3.Connection, chosen: set[int], new: str = "") -> None:
    rows, name = categories(conn), " ".join(new.split())
    if name.casefold() in {c["name"].casefold() for c in rows} | {"khác", "chưa phân loại"}:
        raise FormError({"new": f"Category {name} đã có"})
    if len(name) > 60:
        raise FormError({"new": "Tên category tối đa 60 ký tự"})
    with conn:
        conn.executemany(
            "UPDATE categories SET active=? WHERE id=?",
            [(int(c["id"] in chosen and not c["locked"]), c["id"]) for c in rows],
        )
        if name:
            conn.execute("INSERT INTO categories(name) VALUES(?)", (name,))


def competitors(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    return [
        (r["name"] or f"@{r['username']}", f"https://www.tiktok.com/@{r['username']}")
        for r in conn.execute(
            "SELECT username, name FROM channels WHERE active=1 AND grp!='dhc'"
            " AND platform='tiktok' ORDER BY COALESCE(NULLIF(name,''), username)"
        )
    ]


def _channel(link: str) -> str:
    if re.search(r"(^|[/.])douyin\.com$", urlparse(link if "//" in link else f"//{link}").netloc):
        raise ValueError("Đây là link Douyin. App chưa mở Douyin")
    if "/" not in link:
        raise ValueError("Dùng link trang cá nhân, ví dụ https://www.tiktok.com/@ten_kenh")
    return parse_username(link)


def save_competitors(conn: sqlite3.Connection, rows: list[tuple[str, str]]) -> int:
    """Lưu cả danh sách. Kênh không còn trong danh sách chỉ tạm dừng, dữ liệu cũ vẫn giữ."""
    own = {r[0] for r in conn.execute("SELECT username FROM channels WHERE grp='dhc'")}
    found: dict[str, str] = {}
    errors: dict[str, str] = {}
    for i, (name, link) in enumerate((n.strip(), v.strip()) for n, v in rows):
        if not name and not link:
            continue
        if not name:
            errors[f"name-{i}"] = "Nhập tên"
        try:
            username = _channel(link)
        except ValueError as exc:
            errors[f"link-{i}"] = str(exc)
            continue
        if username in own:
            errors[f"link-{i}"] = "Kênh này đã khai báo là kênh DHC"
        elif username in found:
            errors[f"link-{i}"] = "Kênh này bị lặp"
        found[username] = name
    if errors:
        raise FormError(errors)
    with conn:
        conn.execute("UPDATE channels SET active=0 WHERE grp!='dhc' AND platform='tiktok'")
        conn.executemany(
            "INSERT INTO channels(username, grp, product, name) VALUES(?,'brand','',?)"
            " ON CONFLICT(username) DO UPDATE SET name=excluded.name, active=1",
            list(found.items()),
        )
        mark_imported(conn)
    return len(found)

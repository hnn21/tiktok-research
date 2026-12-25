"""Màn hình Thiết lập: category, danh sách đối thủ và danh sách kênh DHC."""

import re
import sqlite3
from collections.abc import Collection
from urllib.parse import urlparse

from tiktok_research.channels import list_channels, mark_imported, parse_username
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


def channel_list(conn: sqlite3.Connection, own: bool = False) -> list[dict]:
    """Danh sách đối thủ, hoặc kênh DHC khi own=True; gồm cả kênh đang tắt quét."""
    rows = [
        {**dict(r), "name": r["name"] or f"@{r['username']}",
         "link": f"https://www.tiktok.com/@{r['username']}"}
        for r in list_channels(conn)
        if (r["grp"] == "dhc") == own and r["platform"] == "tiktok"
    ]
    return sorted(rows, key=lambda r: r["name"].casefold())


def _channel(link: str) -> str:
    if re.search(r"(^|[/.])douyin\.com$", urlparse(link if "//" in link else f"//{link}").netloc):
        raise ValueError("Đây là link Douyin. App chưa mở Douyin")
    if "/" not in link:
        raise ValueError("Dùng link trang cá nhân, ví dụ https://www.tiktok.com/@ten_kenh")
    return parse_username(link)


def save_list(
    conn: sqlite3.Connection, rows: list[tuple[str, str, bool]], own: bool = False,
    known: Collection[str] = (),
) -> None:
    """Lưu các dòng (tên, link, bật quét). known là kênh có trên màn hình lúc mở: kênh nào
    không còn dòng thì ra khỏi danh sách, video của kênh vẫn giữ."""
    other = {c["username"] for c in channel_list(conn, not own)}
    found: dict[str, tuple[str, bool]] = {}
    errors: dict[str, str] = {}
    for i, (name, link, on) in enumerate((n.strip(), v.strip(), on) for n, v, on in rows):
        if not name and not link:
            continue
        if not name:
            errors[f"name-{i}"] = "Nhập tên"
        try:
            username = _channel(link)
        except ValueError as exc:
            errors[f"link-{i}"] = str(exc)
            continue
        if username in other:
            errors[f"link-{i}"] = f"Kênh này đang nằm trong danh sách {'đối thủ' if own else 'kênh DHC'}"
        elif username in found:
            errors[f"link-{i}"] = "Kênh này bị lặp"
        found[username] = (name, on)
    if errors:
        raise FormError(errors)
    mine = {c["username"] for c in channel_list(conn, own)}
    with conn:
        conn.executemany(
            "DELETE FROM channels WHERE username=?",
            [(u,) for u in mine.intersection(known) - found.keys()],
        )
        conn.executemany(
            "INSERT INTO channels(username, grp, product, name, active) VALUES(?,?,'',?,?)"
            " ON CONFLICT(username) DO UPDATE SET name=excluded.name, active=excluded.active",
            [(u, "dhc" if own else "brand", name, int(on)) for u, (name, on) in found.items()],
        )
        mark_imported(conn)

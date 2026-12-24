"""Danh sách kênh trong SQLite, dùng chung cho web và lệnh ttr."""

import re
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

from tiktok_research.config import Channel, load_channels
from tiktok_research.validation import FormError, is_tiktok_url

GROUPS = {"brand": "Thương hiệu", "creator": "Creator", "dhc": "DHC"}
IMPORTED = "channels_imported"


def parse_username(value: str) -> str:
    text = value.strip()
    if "/" in text:
        if "://" not in text:
            text = "https://" + text
        name = urlparse(text).path.strip("/").split("/")[0]
        if not is_tiktok_url(text) or not name.startswith("@"):
            raise ValueError("Dùng link trang cá nhân, ví dụ https://www.tiktok.com/@ten_kenh")
        text = name
    name = text.removeprefix("@").lower()
    if not re.fullmatch(r"[a-z0-9_.]{2,24}", name):
        raise ValueError("Tên kênh chỉ gồm chữ không dấu, số, dấu chấm hoặc gạch dưới")
    return name


def _details(group: str, product: str, per_scan: str) -> tuple[tuple, dict[str, str]]:
    errors = {}
    if group not in GROUPS:
        errors["group"] = "Chọn một nhóm"
    if not product.strip():
        errors["product"] = "Nhập nhóm sản phẩm"
    limit = None
    if per_scan.strip():
        if per_scan.strip().isascii() and per_scan.strip().isdigit():
            limit = int(per_scan)
        if limit is None or not 1 <= limit <= 100:
            errors["per_scan"] = "Nhập số từ 1 đến 100, hoặc để trống"
    return (group, product.strip(), limit), errors


def _mark_imported(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT OR IGNORE INTO meta VALUES(?, '1')", (IMPORTED,))


def add_channel(
    conn: sqlite3.Connection, raw: str, group: str, product: str, per_scan: str = ""
) -> str:
    values, errors = _details(group, product, per_scan)
    name = ""
    try:
        name = parse_username(raw)
    except ValueError as exc:
        errors["username"] = str(exc)
    row = conn.execute("SELECT active FROM channels WHERE username=?", (name,)).fetchone()
    if row:
        errors["username"] = (
            f"@{name} đã có trong danh sách" + ("" if row["active"] else " và đang tạm dừng")
        )
    if errors:
        raise FormError(errors)
    with conn:
        conn.execute(
            "INSERT INTO channels(username, grp, product, per_scan, active) VALUES(?,?,?,?,1)",
            (name, *values),
        )
        _mark_imported(conn)
    return name


def update_channel(
    conn: sqlite3.Connection, username: str, group: str, product: str, per_scan: str
) -> None:
    values, errors = _details(group, product, per_scan)
    if errors:
        raise FormError(errors)
    with conn:
        conn.execute(
            "UPDATE channels SET grp=?, product=?, per_scan=? WHERE username=?",
            (*values, username),
        )


def set_active(conn: sqlite3.Connection, username: str, active: bool) -> None:
    with conn:
        conn.execute("UPDATE channels SET active=? WHERE username=?", (int(active), username))


def active_channels(conn: sqlite3.Connection) -> list[Channel]:
    return [
        Channel(username=r["username"], group=r["grp"], product=r["product"], limit=r["per_scan"])
        for r in conn.execute("SELECT * FROM channels WHERE active=1 ORDER BY username")
    ]


def list_channels(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT c.*, s.scanned_at, s.ok, s.items, s.gap, s.error FROM channels c
           LEFT JOIN channel_scans s ON s.username=c.username AND s.scanned_at=(
             SELECT MAX(scanned_at) FROM channel_scans WHERE username=c.username)
           ORDER BY c.active DESC, c.grp='dhc', c.username"""
    ).fetchall()


def import_csv(conn: sqlite3.Connection, path: Path) -> int:
    """Nhập channels.csv đúng một lần; sau đó SQLite là nguồn duy nhất."""
    if conn.execute("SELECT 1 FROM meta WHERE key=?", (IMPORTED,)).fetchone():
        return 0
    if not path.exists():
        return 0
    channels = load_channels(path)
    with conn:
        conn.executemany(
            "INSERT INTO channels(username, grp, product, per_scan, active) VALUES(?,?,?,?,1)"
            " ON CONFLICT(username) DO UPDATE SET grp=excluded.grp,"
            " product=excluded.product, per_scan=excluded.per_scan, active=1",
            [(c.username, c.group, c.product, c.limit) for c in channels],
        )
        _mark_imported(conn)
    return len(channels)

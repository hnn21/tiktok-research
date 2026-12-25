"""Thử nghiệm nội bộ. Dữ liệu ở đây không được đưa vào nội dung gửi dịch vụ ngoài."""

import hashlib
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from tiktok_research.config import VN
from tiktok_research.db import iso
from tiktok_research.jobs import utcnow
from tiktok_research.validation import FormError, is_tiktok_url, iso_date, whole_number

STATUSES = ["Ý tưởng", "Đang quay", "Đã đăng", "Đã đo", "Bỏ"]
TEXT = ("name", "hook", "scene", "message", "cta", "note")
SHEET = "Thử nghiệm"
IMPORTED = "experiments_imported"
FIELDS = (
    *TEXT, "status", "posted_on", "video_url", "legal_ok_on", "measured_on",
    "views", "clicks", "orders",
)


def ratio(top: int | None, bottom: int | None) -> float | None:
    return top / bottom if top is not None and bottom else None


def _row(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["reference_urls"] = json.loads(row["reference_urls"])
    item["click_rate"] = ratio(row["clicks"], row["views"])
    item["order_rate"] = ratio(row["orders"], row["clicks"])
    item["needs_legal"] = row["status"] in ("Đã đăng", "Đã đo") and not row["legal_ok_on"]
    return item


def list_experiments(conn: sqlite3.Connection, status: str = "") -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM experiments WHERE ?='' OR status=? ORDER BY updated_at DESC, id DESC",
        (status, status),
    )
    return [_row(r) for r in rows]


def get_experiment(conn: sqlite3.Connection, item_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM experiments WHERE id=?", (item_id,)).fetchone()
    return _row(row) if row else None


def parse_form(form: dict[str, str], previous_legal: str | None = None) -> dict:
    values: dict = {k: form.get(k, "").strip() for k in TEXT}
    errors: dict[str, str] = {}
    if not values["name"]:
        errors["name"] = "Nhập tên ý tưởng"
    values["status"] = form.get("status", STATUSES[0])
    if values["status"] not in STATUSES:
        errors["status"] = "Chọn một trạng thái"
    for names, parse in (
        (("views", "clicks", "orders"), whole_number),
        (("posted_on", "measured_on"), iso_date),
    ):
        for name in names:
            try:
                values[name] = parse(form.get(name, ""))
            except ValueError as exc:
                errors[name] = str(exc)
    url = form.get("video_url", "").strip()
    values["video_url"] = url or None
    if url and not is_tiktok_url(url):
        errors["video_url"] = "Dùng link TikTok bắt đầu bằng https://"
    today = datetime.now(VN).date().isoformat()
    values["legal_ok_on"] = (previous_legal or today) if form.get("legal_ok") else None
    if errors:
        raise FormError(errors)
    return values


def save_experiment(
    conn: sqlite3.Connection, form: dict[str, str], item_id: int | None = None
) -> int:
    previous = get_experiment(conn, item_id) if item_id else None
    values = parse_form(form, previous["legal_ok_on"] if previous else None)
    now = iso(utcnow())
    data = [values[f] for f in FIELDS]
    with conn:
        if item_id:
            sets = ", ".join(f"{f}=?" for f in FIELDS)
            conn.execute(
                f"UPDATE experiments SET {sets}, updated_at=? WHERE id=?", (*data, now, item_id)
            )
            return item_id
        marks = ",".join("?" * (len(FIELDS) + 2))
        return conn.execute(
            f"INSERT INTO experiments({', '.join(FIELDS)}, created_at, updated_at)"
            f" VALUES({marks})", (*data, now, now),
        ).lastrowid


def delete_experiment(conn: sqlite3.Connection, item_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM experiments WHERE id=?", (item_id,))


def idea_key(week: str, idea: dict) -> str:
    text = json.dumps([week, idea["hook"], idea["scene"], idea["message"]], ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def add_from_idea(conn: sqlite3.Connection, week: str, idea: dict, urls: dict[str, str]) -> int:
    key, now = idea_key(week, idea), iso(utcnow())
    links = [urls[i] for i in idea["reference_video_ids"] if i in urls]
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO experiments(source_key, name, hook, scene, message, cta,"
            " week, reference_urls, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (key, (idea.get("title") or idea["hook"])[:80], idea["hook"], idea["scene"], idea["message"], idea["cta"],
             week, json.dumps(links), now, now),
        )
    return conn.execute("SELECT id FROM experiments WHERE source_key=?", (key,)).fetchone()[0]


def added_ideas(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        r["source_key"]: r["id"]
        for r in conn.execute("SELECT id, source_key FROM experiments WHERE source_key NOT NULL")
    }


def _old_row(row: dict) -> dict | None:
    """Chuyển một dòng Excel cũ; giá trị không hợp lệ được giữ trong ghi chú."""
    if not any(v not in (None, "") for v in row.values()):
        return None
    lost: list[str] = []

    def take(name: str, parse):
        value = row.get(name)
        if value in (None, ""):
            return None
        if isinstance(value, (date, datetime)):
            value = value.strftime("%Y-%m-%d")
        elif isinstance(value, float) and value.is_integer():
            value = int(value)
        try:
            return parse(str(value))
        except ValueError:
            lost.append(f"{name}: {value}")
            return None

    def link(value: str) -> str:
        if not is_tiktok_url(value.strip()):
            raise ValueError
        return value.strip()

    posted, url = take("Ngày", iso_date), take("Link video", link)
    views, clicks, orders = (take(n, whole_number) for n in ("View", "Click", "Đơn hàng"))
    note = "; ".join([str(row.get("Ghi chú") or ""), *lost]).strip("; ")
    measured = any(v is not None for v in (views, clicks, orders))
    return {
        "name": str(row.get("Ý tưởng") or "Ý tưởng nhập từ Excel"), "posted_on": posted,
        "video_url": url, "views": views, "clicks": clicks, "orders": orders, "note": note,
        "status": "Đã đo" if measured else "Đã đăng" if url else "Ý tưởng",
    }


def import_excel(conn: sqlite3.Connection, folder: Path) -> int:
    """Nhập sheet Thử nghiệm mới nhất đúng một lần."""
    if conn.execute("SELECT 1 FROM meta WHERE key=?", (IMPORTED,)).fetchone():
        return 0
    files = sorted(folder.glob("tiktok-*.xlsx"))
    items = []
    if files:
        book = load_workbook(files[-1], read_only=True, data_only=True)
        try:
            if SHEET in book.sheetnames:
                rows = list(book[SHEET].iter_rows(values_only=True))
                header = [str(h) for h in rows[0]] if rows else []
                items = [i for r in rows[1:] if (i := _old_row(dict(zip(header, r))))]
        finally:
            book.close()
    now = iso(utcnow())
    with conn:
        for item in items:
            conn.execute(
                f"INSERT INTO experiments({', '.join(item)}, created_at, updated_at)"
                f" VALUES({','.join('?' * (len(item) + 2))})", (*item.values(), now, now),
            )
        conn.execute("INSERT OR IGNORE INTO meta VALUES(?, ?)", (IMPORTED, str(len(items))))
    return len(items)

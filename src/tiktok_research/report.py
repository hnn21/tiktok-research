import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from statistics import median

from jinja2 import Environment, PackageLoader
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from tiktok_research.budget import spent
from tiktok_research.compare import Finding
from tiktok_research.config import Settings
from tiktok_research.db import iso
from tiktok_research.experiments import list_experiments
from tiktok_research.formats import FILTERS
from tiktok_research.schema import WeeklyBrief
from tiktok_research.score import load_stats

TREND_SHEET = "Xu hướng"
TREND_HEADER = ["Ngày", "Xu hướng trên Creative Center", "Link", "Ghi chú"]
LIMITS = [
    "Kết quả là giả thuyết để quay thử, không chứng minh nguyên nhân viral.",
    "Video chạy quảng cáo nhưng không được TikTok gắn cờ vẫn có thể lọt vào.",
    "Không có số bán hàng của đối thủ.",
    "Cờ tuân thủ chỉ là lọc sơ bộ; pháp lý cần duyệt kịch bản trước khi đăng.",
]


def daily_growth(conn: sqlite3.Connection, video_id: str, created_at: str) -> float | None:
    rows = conn.execute(
        "SELECT scanned_at, views FROM snapshots WHERE video_id=? AND views IS NOT NULL"
        " ORDER BY scanned_at DESC LIMIT 2", (video_id,),
    ).fetchall()
    if not rows:
        return None
    start, base = (rows[1]["scanned_at"], rows[1]["views"]) if len(rows) == 2 else (created_at, 0)
    span = datetime.fromisoformat(rows[0]["scanned_at"]) - datetime.fromisoformat(start)
    days = span.total_seconds() / 86400
    return (rows[0]["views"] - base) / days if days > 0 else None


def selected_videos(conn: sqlite3.Connection, week: str) -> list[dict]:
    rows = conn.execute(
        """SELECT s.*, v.username, v.url, v.caption, v.created_at, v.duration,
                  a.status AS analysis_status, a.result_json,
                  n.views, n.likes, n.comments, n.shares, n.saves
           FROM selections s JOIN videos v ON v.id=s.video_id
           LEFT JOIN analyses a ON a.video_id=s.video_id
           LEFT JOIN snapshots n ON n.video_id=s.video_id AND n.scanned_at=(
             SELECT MAX(scanned_at) FROM snapshots
             WHERE video_id=s.video_id AND views IS NOT NULL)
           WHERE s.week=? AND s.status='active' ORDER BY s.role DESC, s.score DESC""",
        (week,),
    ).fetchall()
    videos = []
    for r in rows:
        item = dict(r)
        for key in ("shares", "saves", "comments"):
            item[f"{key}_rate"] = (
                r[key] / r["views"] if r["views"] and r[key] is not None else None
            )
        item["growth"] = daily_growth(conn, r["video_id"], r["created_at"])
        text = item.pop("result_json")
        item["analysis"] = json.loads(text) if text else None
        videos.append(item)
    return videos


def build_context(
    conn: sqlite3.Connection, settings: Settings, week: str, now: datetime,
    findings: list[Finding], brief: WeeklyBrief | None, notes: list[str],
) -> dict:
    videos = selected_videos(conn, week)
    scans = conn.execute(
        """SELECT c.* FROM channel_scans c WHERE week=? AND scanned_at=(
             SELECT MAX(scanned_at) FROM channel_scans
             WHERE week=c.week AND username=c.username)""", (week,),
    ).fetchall()
    active = conn.execute("SELECT COUNT(*) FROM channels WHERE active=1").fetchone()[0]
    good = sum(r["ok"] for r in scans)
    warnings = list(notes)
    if active and good / active < 0.8:
        warnings.insert(0, f"Chỉ quét được {good}/{active} kênh. Kết quả tuần này thiếu dữ liệu.")
    warnings += [f"@{r['username']}: {r['error']}" for r in scans if not r["ok"]]
    warnings += [
        f"@{r['username']}: có thể đã sót video. Hãy tăng cột limit của kênh này."
        for r in scans if r["gap"]
    ]
    missing = sum(v["analysis_status"] is None for v in videos)
    invalid = sum(v["analysis_status"] == "invalid" for v in videos)
    if missing:
        warnings.append(f"{missing} video đã chọn chưa được phân tích.")
    if invalid:
        warnings.append(f"{invalid} video có kết quả AI sai mẫu và không được so sánh.")
    stats = load_stats(conn, settings.select, now)
    own = []
    for name in sorted({s.username for s in stats if s.group == "dhc"}):
        views = [s.views for s in stats if s.username == name]
        own.append({"username": name, "videos": len(views), "median": median(views)})
    return {
        "week": week, "created_at": iso(now), "warnings": warnings, "limits": LIMITS,
        "brief": brief.model_dump() if brief else None,
        "outliers": [v for v in videos if v["role"] == "outlier"], "videos": videos,
        "findings": [asdict(f) | {"difference": f.difference} for f in findings], "own": own,
        "reasons": {w.video_id: w.reason for w in brief.watch_reasons} if brief else {},
        "urls": {v["video_id"]: v["url"] for v in videos},
        "cost": {"apify": spent(conn, "apify", now), "gemini": spent(conn, "gemini", now)},
    }


def save_report(conn: sqlite3.Connection, context: dict) -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO reports VALUES(?,?,?)",
            (context["week"], context["created_at"], json.dumps(context, ensure_ascii=False)),
        )


def load_report(conn: sqlite3.Connection, week: str) -> dict | None:
    row = conn.execute("SELECT data_json FROM reports WHERE week=?", (week,)).fetchone()
    return json.loads(row["data_json"]) if row else None


def report_weeks(conn: sqlite3.Connection) -> list[str]:
    return [r["week"] for r in conn.execute("SELECT week FROM reports ORDER BY week DESC")]


def render_html(context: dict) -> str:
    env = Environment(loader=PackageLoader("tiktok_research"), autoescape=True)
    env.filters.update(FILTERS)
    return env.get_template("report.html").render(context)


def write_html(context: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(context), encoding="utf-8")


def add_rows(sheet, header: list[str], rows: list[list]) -> None:
    for r, row in enumerate([header, *rows], start=1):
        for c, value in enumerate(row, start=1):
            cell = sheet.cell(r, c, value)
            if isinstance(value, str):
                cell.data_type = "s"  # Caption bắt đầu bằng "=" không thành công thức.
            if r == 1:
                cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"


def trend_rows(folder: Path) -> list[list]:
    """Sheet Xu hướng vẫn nhập tay trong Excel nên phải chép sang file mới."""
    files = sorted(folder.glob("tiktok-*.xlsx"))
    if not files:
        return []
    book = load_workbook(files[-1])
    if TREND_SHEET not in book.sheetnames:
        return []
    return [list(r) for r in book[TREND_SHEET].iter_rows(min_row=2, values_only=True)]


def build_workbook(context: dict, experiments: list[dict], trends: list[list]) -> Workbook:
    book = Workbook()
    videos = book.active
    videos.title = "Video"
    add_rows(
        videos,
        ["ID", "Kênh", "Nhóm", "Điểm", "Tin cậy thấp", "View", "View/ngày", "Tỷ lệ share",
         "Tỷ lệ lưu", "Tỷ lệ bình luận", "Link", "Caption"],
        [[v["video_id"], v["username"], v["role"], round(v["score"], 2),
          "Có" if v["low_confidence"] else "", v["views"], v["growth"], v["shares_rate"],
          v["saves_rate"], v["comments_rate"], v["url"], v["caption"]]
         for v in context["videos"]],
    )
    add_rows(
        book.create_sheet("Phân tích"),
        ["ID", "Hook", "Lời hook", "Chữ hook", "Hình hook", "Định dạng", "CTA", "Cấu trúc",
         "Sản phẩm", "Lợi ích", "Ưu đãi", "Phản đối", "Cờ tuân thủ", "Mức chắc chắn", "Chưa rõ"],
        [[v["video_id"], a["hook_type"], a["hook_speech"], a["hook_text"], a["hook_visual"],
          a["format"], a["cta"],
          "\n".join(
              f"{s['start_second']:g}-{s['end_second']:g}s {s['kind']}: {s['summary']}"
              for s in a["segments"]
          ),
          ", ".join(a["products"]), ", ".join(a["main_benefits"]), a["offer"],
          ", ".join(a["objections"]),
          "\n".join(f"{r['content']} ({r['reason']})" for r in a["risks"]),
          a["confidence"], a["unclear"]]
         for v in context["videos"] if (a := v["analysis"])],
    )
    add_rows(
        book.create_sheet("So sánh"),
        ["Đặc điểm", "Nổi bật", "Đối chứng", "Số cặp", "Số kênh", "Chênh lệch", "Kết luận"],
        [[f["feature"], f["outliers"], f["controls"], f["pairs"], f["channels"],
          f["difference"], "Đáng thử" if f["worth_trying"] else "Quan sát ban đầu"]
         for f in context["findings"]],
    )
    add_rows(
        book.create_sheet("Thử nghiệm"),
        ["Ý tưởng", "Trạng thái", "Ngày đăng", "Link video", "Pháp lý duyệt ngày", "Ngày đo",
         "View", "Click", "Đơn hàng", "Tỷ lệ click", "Tỷ lệ đơn", "Ghi chú",
         "Bản xuất từ app. Sửa ở đây không cập nhật app."],
        [[e["name"], e["status"], e["posted_on"], e["video_url"], e["legal_ok_on"],
          e["measured_on"], e["views"], e["clicks"], e["orders"], e["click_rate"],
          e["order_rate"], e["note"]] for e in experiments],
    )
    add_rows(book.create_sheet(TREND_SHEET), TREND_HEADER, trends)
    return book


def write_excel(conn: sqlite3.Connection, context: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    book = build_workbook(context, list_experiments(conn), trend_rows(path.parent))
    temp = path.with_suffix(".tmp")
    book.save(temp)
    try:
        temp.replace(path)
    except PermissionError as exc:
        temp.unlink()
        raise RuntimeError(f"Hãy đóng {path.name} trong Excel rồi chạy lại") from exc

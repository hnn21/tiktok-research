"""Hàng chờ: tải rồi bóc kịch bản từng video, thử lại khi dịch vụ quá tải."""

import sqlite3
from calendar import monthrange
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from google.genai import errors

from tiktok_research.analyze import analyze, save_analysis
from tiktok_research.budget import AccountProblem, BudgetExceeded, SourceError, run_actor, spent
from tiktok_research.collect import REQUIRED, store
from tiktok_research.config import Settings
from tiktok_research.db import iso
from tiktok_research.gateways import TemporaryAIError
from tiktok_research.jobs import Progress
from tiktok_research.tikhub import play_links
from tiktok_research.tracking import active_categories

RETRY = timedelta(minutes=30)
MAX_TRIES = 5


def stuck(conn: sqlite3.Connection, video_id: str, status: str, reason: str) -> None:
    with conn:
        conn.execute(
            "UPDATE queue SET status=?, reason=?, next_try_at=NULL WHERE video_id=?",
            (status, reason, video_id),
        )


def try_later(conn: sqlite3.Connection, video_id: str, reason: str, now: datetime) -> None:
    tries = conn.execute(
        "SELECT attempts FROM queue WHERE video_id=?", (video_id,)
    ).fetchone()[0] + 1
    with conn:
        conn.execute(
            "UPDATE queue SET attempts=?, reason=?, next_try_at=? WHERE video_id=?",
            (tries, reason, iso(now + RETRY), video_id),
        )
    if tries >= MAX_TRIES:
        stuck(conn, video_id, "error", f"{reason}. Đã thử {MAX_TRIES} lần")


def postpone(conn: sqlite3.Connection, now: datetime) -> None:
    """Lượt chạy bị dừng hoặc lỗi chung: chờ 30 phút, không tính là một lần thử."""
    with conn:
        conn.execute(
            "UPDATE queue SET next_try_at=? WHERE status='waiting'"
            " AND (next_try_at IS NULL OR next_try_at<?)", (iso(now + RETRY), iso(now + RETRY)),
        )


def analysed_this_month(conn: sqlite3.Connection, now: datetime) -> int:
    month = iso(now)[:7] + "%"
    return conn.execute(
        "SELECT (SELECT COUNT(*) FROM analyses WHERE created_at LIKE ?)"
        " + (SELECT COUNT(*) FROM analysis_history WHERE created_at LIKE ?)", (month, month),
    ).fetchone()[0]


def ai_room(conn: sqlite3.Connection, settings: Settings, now: datetime) -> int:
    g = settings.gemini
    money = g.monthly_cap_usd - spent(conn, "gemini", now)
    return max(0, min(
        int(money / g.video_cost() + 1e-9),
        g.max_videos_per_month - analysed_this_month(conn, now),
    ))


def affordable(conn: sqlite3.Connection, settings: Settings, now: datetime) -> int:
    """Số video được tải sau khi giữ lại tiền cho các lần quét kênh còn lại trong tháng."""
    a = settings.data
    weeks_left = (monthrange(now.year, now.month)[1] - now.day) // 7
    results = conn.execute(
        "SELECT COALESCE(SUM(COALESCE(per_scan, ?)), 0) FROM channels WHERE active=1",
        (a.results_per_channel,),
    ).fetchone()[0]
    money = a.monthly_cap_usd - spent(conn, settings.source, now) - weeks_left * results * a.usd_per_result
    return max(0, int(money / a.usd_per_download + 1e-9))


def has_file(videos_dir: Path, video_id: str) -> bool:
    return (videos_dir / f"{video_id}.mp4").exists()


def workable(
    conn: sqlite3.Connection, settings: Settings, videos_dir: Path, now: datetime,
    part: str | None = None,
) -> list[sqlite3.Row]:
    """Video đang chờ, tới giờ và còn đủ hạn mức tháng để làm ngay. Không nêu part thì lấy cả ba phần."""
    room, downloads = ai_room(conn, settings, now), affordable(conn, settings, now)
    result = []
    for row in conn.execute(
        "SELECT video_id, url FROM queue WHERE status='waiting'"
        " AND (next_try_at IS NULL OR next_try_at<=?) AND part=COALESCE(?, part)"
        " ORDER BY added_at, rowid", (iso(now), part),
    ).fetchall():
        if len(result) >= room:
            break
        if not has_file(videos_dir, row["video_id"]):
            if downloads <= 0:
                continue
            downloads -= 1
        result.append(row)
    return result


def _shop_links(conn, gateway, settings: Settings, video_id: str, now: datetime) -> list[str]:
    """Link file của video gắn giỏ hàng: bản web TikTok không có, bản app điện thoại thì có."""
    if not settings.data.shop_actor:
        return []
    # shortcut: gọi từng video, mỗi lần 7-16 giây; gộp lô nếu mỗi tuần có hàng chục video Shop.
    result = run_actor(
        conn, gateway, settings, "shop", settings.data.shop_actor,
        {"post_awemeId": video_id, "post_region": "VN"},
        expected=1, unit_usd=settings.data.usd_per_shop_video, now=now,
    )
    detail = (result.items[0].get("aweme_detail") if result.items else None) or {}
    if str(detail.get("aweme_id")) != video_id:
        return []
    return play_links(detail)


def _fetch_first(gateway, links: list[str], target: Path) -> bool:
    for link in links:
        try:
            gateway.fetch_file(link, target)
            return True
        except (httpx.HTTPError, ValueError, OSError):
            continue
    return False


def _receive(conn, gateway, settings: Settings, item: dict | None, video_id: str,
             complete: bool, videos_dir: Path, now: datetime) -> None:
    if item is None or any(not item.get(k) for k in REQUIRED):
        if complete:
            stuck(conn, video_id, "no_file",
                  "TikTok không trả về video này. Có thể video đã xóa hoặc để riêng tư")
        else:
            try_later(conn, video_id, f"{settings.data.label} chưa trả đủ kết quả", now)
        return
    with conn:
        store(conn, str(item["authorMeta"].get("name") or "user").lower(), item, iso(now))
    meta = item.get("videoMeta") or {}
    links = meta.get("downloadLinks") or [x for x in [meta.get("downloadAddr")] if x]
    if item.get("isSlideshow"):
        stuck(conn, video_id, "no_file", "Bài đăng dạng ảnh, không có video")
        return
    reason = "TikTok không cho tải video này"
    if not links and str(item.get("errorCode") or "").startswith("SHOP"):
        reason = "Video gắn giỏ hàng, chưa lấy được file"
        try:
            links = _shop_links(conn, gateway, settings, video_id, now)
        except (SourceError, BudgetExceeded):
            try_later(conn, video_id, f"Không gọi được {settings.data.label}", now)
            return
    if not links:
        stuck(conn, video_id, "no_file", reason)
    elif not _fetch_first(gateway, links, videos_dir / f"{video_id}.mp4"):
        try_later(conn, video_id, "Tải file video bị lỗi", now)


def download(
    conn: sqlite3.Connection, gateway, settings: Settings, rows: list[sqlite3.Row],
    videos_dir: Path, now: datetime,
) -> None:
    if not rows:
        return
    try:
        result = run_actor(
            conn, gateway, settings, "download", settings.data.video_actor,
            {"postURLs": [r["url"] for r in rows], "shouldDownloadVideos": True},
            expected=len(rows), unit_usd=settings.data.usd_per_download, now=now,
        )
    except (SourceError, BudgetExceeded) as exc:
        if isinstance(exc.__cause__, AccountProblem):
            raise
        for row in rows:
            try_later(conn, row["video_id"], f"Không gọi được {settings.data.label}", now)
        return
    found = {str(i.get("id")): i for i in result.items}
    for row in rows:
        _receive(conn, gateway, settings, found.get(row["video_id"]), row["video_id"],
                 result.status == "SUCCEEDED", videos_dir, now)


def process(
    conn: sqlite3.Connection, source, gemini, settings: Settings,
    terms: list[tuple[str, str]], videos_dir: Path, now: datetime,
    progress: Progress = lambda done, total: None, part: str | None = None,
) -> dict[str, int]:
    rows = workable(conn, settings, videos_dir, now, part)
    ids = [r["video_id"] for r in rows]
    progress(0, len(rows))
    download(conn, source, settings, [r for r in rows if not has_file(videos_dir, r["video_id"])],
             videos_dir, now)
    names = active_categories(conn)
    for index, video_id in enumerate(ids):
        progress(index, len(rows))
        row = conn.execute("SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        if row is None or not has_file(videos_dir, video_id):
            continue
        try:
            result = analyze(
                conn, gemini, settings, terms, names, row, videos_dir / f"{video_id}.mp4", now
            )
        except BudgetExceeded:
            break
        except TemporaryAIError as exc:
            try_later(conn, video_id, f"Gemini quá tải ({exc})", now)
            continue
        except (errors.APIError, ValueError) as exc:
            if getattr(exc, "code", 0) in (401, 403) or "API key" in str(exc):
                raise RuntimeError("Google từ chối GEMINI_API_KEY. IT kiểm tra lại khóa") from exc
            stuck(conn, video_id, "error", "Gemini không đọc được video này")
            continue
        if result is None:
            stuck(conn, video_id, "error", "Gemini trả kết quả sai mẫu hai lần")
        else:
            save_analysis(conn, video_id, result, settings, now)
    progress(len(rows), len(rows))
    left = {
        r["video_id"]: r["status"] for r in conn.execute("SELECT video_id, status FROM queue")
        if r["video_id"] in ids
    }
    waiting = sum(s == "waiting" for s in left.values())
    return {"ok": len(ids) - len(left), "waiting": waiting, "stuck": len(left) - waiting}


def purge(videos_dir: Path, days: int, now: datetime) -> int:
    limit = (now - timedelta(days=days)).timestamp()
    old = [p for p in videos_dir.glob("*.mp4") if p.stat().st_mtime < limit]
    for path in old:
        path.unlink()
    return len(old)

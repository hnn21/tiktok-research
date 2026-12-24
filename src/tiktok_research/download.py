import sqlite3
from calendar import monthrange
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from tiktok_research.budget import run_actor, spent
from tiktok_research.config import Settings
from tiktok_research.db import iso
from tiktok_research.jobs import Progress


def pending(conn: sqlite3.Connection, week: str, videos_dir: Path) -> list[sqlite3.Row]:
    rows = conn.execute(
        """SELECT s.video_id, v.url FROM selections s JOIN videos v ON v.id=s.video_id
           LEFT JOIN selections o ON o.video_id=s.pair_id
           WHERE s.week=? AND s.status='active'
             AND s.video_id NOT IN (SELECT video_id FROM analyses)
           ORDER BY COALESCE(o.score, s.score) DESC, s.role DESC""",
        (week,),
    ).fetchall()
    return [r for r in rows if not (videos_dir / f"{r['video_id']}.mp4").exists()]


def affordable(
    conn: sqlite3.Connection, settings: Settings, channel_count: int, now: datetime
) -> int:
    """Số video được tải sau khi giữ lại tiền cho các lần quét còn lại trong tháng."""
    a = settings.apify
    weeks_left = (monthrange(now.year, now.month)[1] - now.day) // 7
    reserve = weeks_left * channel_count * a.results_per_channel * a.usd_per_result
    money = a.monthly_cap_usd - spent(conn, "apify", now) - reserve
    analysed = conn.execute(
        "SELECT COUNT(*) FROM analyses WHERE created_at LIKE ?", (iso(now)[:7] + "%",)
    ).fetchone()[0]
    return max(
        0,
        min(
            int(money / a.usd_per_download + 1e-9),
            settings.gemini.max_videos_per_month - analysed,
        ),
    )


def download_week(
    conn: sqlite3.Connection, gateway, settings: Settings, week: str,
    channel_count: int, videos_dir: Path, now: datetime,
    progress: Progress = lambda done, total: None,
) -> dict[str, int]:
    waiting = pending(conn, week, videos_dir)
    todo = waiting[: affordable(conn, settings, channel_count, now)]
    skipped = len(waiting) - len(todo)
    total = len(todo)
    progress(0, total)
    for _ in range(2):
        todo = todo[: affordable(conn, settings, channel_count, now)]
        if not todo:
            break
        result = run_actor(
            conn, gateway, settings, "download", settings.apify.video_actor,
            {"postURLs": [r["url"] for r in todo], "shouldDownloadVideos": True},
            expected=len(todo), unit_usd=settings.apify.usd_per_download, now=now,
        )
        wanted = {r["video_id"] for r in todo}
        for item in result.items:
            video_id = str(item.get("id"))
            link = (item.get("videoMeta") or {}).get("downloadAddr")
            if video_id not in wanted or not link:
                continue
            try:
                gateway.fetch_file(link, videos_dir / f"{video_id}.mp4")
            except (httpx.HTTPError, ValueError, OSError) as exc:
                print(f"Tải lỗi {video_id}: {type(exc).__name__}")
            progress(total - sum(
                not (videos_dir / f"{r['video_id']}.mp4").exists() for r in todo
            ), total)
        todo = [r for r in todo if not (videos_dir / f"{r['video_id']}.mp4").exists()]
    with conn:
        conn.executemany(
            "UPDATE selections SET status='failed' WHERE video_id=?",
            [(r["video_id"],) for r in todo],
        )
    return {"downloaded": total - len(todo), "failed": len(todo), "skipped": skipped}


def purge(videos_dir: Path, days: int, now: datetime) -> int:
    limit = (now - timedelta(days=days)).timestamp()
    old = [p for p in videos_dir.glob("*.mp4") if p.stat().st_mtime < limit]
    for path in old:
        path.unlink()
    return len(old)

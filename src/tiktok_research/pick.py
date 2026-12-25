"""Chọn video của đối thủ và DHC để bóc kịch bản, đo lại view, xóa dữ liệu không dùng."""

import sqlite3
from collections import Counter
from datetime import datetime, timedelta

from tiktok_research.budget import run_actor
from tiktok_research.collect import REQUIRED, store
from tiktok_research.config import Settings, week_of
from tiktok_research.db import iso
from tiktok_research.intake import enqueue
from tiktok_research.market import load, ordered

TRACK_LIMIT, TRACK_DAYS = 40, 45  # dài hơn 30 ngày để có đủ số đo đầu và cuối kỳ


def quota(conn: sqlite3.Connection, settings: Settings, now: datetime) -> tuple[int, int]:
    """Số video còn được chọn tuần này: (đối thủ, DHC)."""
    cfg, week = settings.select, week_of(now)
    picked = Counter(
        (r["grp"] == "dhc", r["picked_week"] == week) for r in conn.execute(
            "SELECT c.grp, v.picked_week FROM videos v JOIN channels c ON c.username=v.username"
            " WHERE v.picked_week IS NOT NULL"
        )
    )
    dhc = cfg.dhc_per_week if picked[True, False] else cfg.dhc_first
    return (max(0, cfg.competitors_per_week - picked[False, True]),
            max(0, dhc - picked[True, True]))


def pick(conn: sqlite3.Connection, settings: Settings, now: datetime) -> int:
    """Lấy video vượt trội nhất so với chính kênh đó; mỗi đối thủ tối đa 2 video một tuần."""
    cfg, week = settings.select, week_of(now)
    active = {r["username"] for r in conn.execute("SELECT username FROM channels WHERE active=1")}
    videos = [v for v in load(conn, hidden=True) if v["username"] in active]
    per_channel = Counter(v["username"] for v in videos if v["picked_week"] == week)
    # Kênh chưa đủ video để so thì đứng sau, xếp theo view tăng/ngày.
    options = ordered(ordered([
        v for v in videos
        if not v["analysis"] and not v["queue"] and not v["picked_week"] and not v["slideshow"]
        and v["measured"] >= now - timedelta(days=7)
        and v["created"] >= now - timedelta(days=cfg.max_age_days)
    ], "per_day"), "lift")
    options.sort(key=lambda v: v["is_ad"])  # view mua không chứng minh kịch bản hay
    chosen = []
    for own, left in zip((False, True), quota(conn, settings, now)):
        for v in options:
            if left <= 0:
                break
            if ("DHC" in v["sources"]) != own:
                continue
            if not own and per_channel[v["username"]] >= cfg.max_per_channel:
                continue
            chosen.append(v)
            per_channel[v["username"]] += 1
            left -= 1
    for v in chosen:
        enqueue(conn, v["id"], v["url"], now, "kenh")
    with conn:
        conn.executemany(
            "UPDATE videos SET picked_week=? WHERE id=?", [(week, v["id"]) for v in chosen]
        )
    return len(chosen)


def tracked(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """Video đã nạp hoặc đã bóc, theo dõi 45 ngày kể từ lần đo đầu, chưa đo trong 12 giờ."""
    return ordered([
        v for v in load(conn)
        if (v["analysis"] or v["rank"] or v["queue"])
        and v["first"] >= now - timedelta(days=TRACK_DAYS)
        and v["measured"] <= now - timedelta(hours=12)
    ], "per_day")[:TRACK_LIMIT]


def measure(conn: sqlite3.Connection, gateway, settings: Settings, now: datetime) -> int:
    videos = {v["id"]: v for v in tracked(conn, now)}
    if not videos:
        return 0
    result = run_actor(
        conn, gateway, settings, "measure", settings.data.video_actor,
        {"postURLs": [v["url"] for v in videos.values()], "shouldDownloadVideos": False},
        expected=len(videos), unit_usd=settings.data.usd_per_lookup, now=now,
    )
    good = [i for i in result.items if str(i.get("id")) in videos and all(i.get(k) for k in REQUIRED)]
    with conn:
        for item in good:
            store(conn, videos[str(item["id"])]["username"], item, iso(now))
    return len(good)


def forget_unused(conn: sqlite3.Connection, days: int, now: datetime) -> int:
    """Xóa video chưa bóc của kênh ngoài danh sách, theo mục 10 của thiết kế."""
    old = [
        (r[0],) for r in conn.execute(
            "SELECT v.id FROM videos v WHERE v.username NOT IN (SELECT username FROM channels)"
            " AND v.id NOT IN (SELECT video_id FROM analyses)"
            " AND (SELECT MIN(scanned_at) FROM snapshots WHERE video_id=v.id)<?",
            (iso(now - timedelta(days=days)),),
        )
    ]
    with conn:
        for table in ("snapshots", "rankings", "queue"):
            conn.executemany(f"DELETE FROM {table} WHERE video_id=?", old)
        conn.executemany("DELETE FROM videos WHERE id=?", old)
    return len(old)

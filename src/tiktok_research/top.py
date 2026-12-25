"""Bảng TOP video tuần, ngành Beauty & Care, Việt Nam của TikTok Creative Center, lấy qua TikHub."""

import sqlite3
from datetime import datetime, timedelta, timezone

from tiktok_research.budget import run_actor
from tiktok_research.collect import REQUIRED, store
from tiktok_research.config import VN, Settings, week_of
from tiktok_research.db import iso
from tiktok_research.intake import enqueue

SIZE, WEEKS_BACK = 20, 3
BOARD = {"period_dimension": 1, "country_code": "VN", "content_label_ids": "11002", "limit": SIZE}


def is_due(conn: sqlite3.Connection, now: datetime) -> bool:
    """Mỗi tuần lấy bảng TOP một lần."""
    row = conn.execute("SELECT value FROM meta WHERE key='top_week'").fetchone()
    return row is None or row[0] != week_of(now)


def _through_tikhub(settings: Settings) -> Settings:
    """Bảng TOP chỉ có ở TikHub, dù các phần khác đang dùng Apify."""
    return settings.model_copy(update={"source": "tikhub"})


def find_top(conn: sqlite3.Connection, gateway, settings: Settings, now: datetime) -> int:
    """Lưu thứ hạng của bảng tuần gần nhất đã công bố; TikTok chốt bảng vào chủ nhật, giờ UTC."""
    today = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    boards = [
        BOARD | {"period_end_timestamp": int((sunday - timedelta(weeks=i)).timestamp())}
        for i in range(WEEKS_BACK)
    ]
    settings = _through_tikhub(settings)
    result = run_actor(
        conn, gateway, settings, "top", settings.data.top_actor, {"rankings": boards},
        expected=SIZE, unit_usd=settings.data.usd_per_result, now=now,
    )
    if not result.items:
        raise RuntimeError("TikHub chưa có bảng TOP Việt Nam của 3 tuần gần nhất, hoặc đang lỗi."
                           " Hãy thử lại sau")
    day = now.astimezone(VN).date().isoformat()
    with conn:
        conn.execute("DELETE FROM rankings WHERE captured_on=? AND period=7", (day,))
        conn.executemany(
            "INSERT OR IGNORE INTO rankings VALUES(?,7,?,?)",
            [(day, rank, i["id"]) for rank, i in enumerate(result.items, start=1)],
        )
    return len(result.items)


def read_top(conn: sqlite3.Connection, gateway, settings: Settings, now: datetime) -> int:
    """Lưu số liệu của mọi video trong bảng, rồi chọn những video hạng cao chưa có kịch bản."""
    ids = [r[0] for r in conn.execute(
        "SELECT video_id FROM rankings WHERE captured_on=? AND period=7 ORDER BY rank",
        (now.astimezone(VN).date().isoformat(),),
    )]
    settings = _through_tikhub(settings)
    result = run_actor(
        conn, gateway, settings, "top_pick", settings.data.video_actor,
        {"postURLs": [f"https://www.tiktok.com/@user/video/{i}" for i in ids]},
        expected=len(ids), unit_usd=settings.data.usd_per_lookup, now=now,
    )
    good = [i for i in result.items if all(i.get(k) for k in REQUIRED)]
    if not good:
        raise RuntimeError("TikHub không trả về video nào trong bảng TOP. Hãy thử lại sau")
    known = {
        r[0] for r in conn.execute("SELECT video_id FROM analyses UNION SELECT video_id FROM queue")
    }
    with conn:
        for item in good:
            store(conn, item["authorMeta"]["name"].lower(), item, iso(now))
    chosen = [i for i in good if i["id"] not in known and not i["isSlideshow"]]
    chosen = sorted(chosen, key=lambda i: bool(i["isAd"]))[:settings.select.top_per_week]
    for item in chosen:
        enqueue(conn, item["id"], item["webVideoUrl"], now, "top")
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta VALUES('top_week',?)", (week_of(now),))
    return len(chosen)

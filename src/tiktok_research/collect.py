import json
import sqlite3
from collections import defaultdict
from datetime import datetime

from tiktok_research.budget import run_actor
from tiktok_research.config import Channel, Settings, week_of
from tiktok_research.db import iso


class SchemaChanged(RuntimeError):
    pass


REQUIRED = ("id", "webVideoUrl", "createTimeISO", "authorMeta")
METRICS = {
    "views": "playCount", "likes": "diggCount", "comments": "commentCount",
    "shares": "shareCount", "saves": "collectCount",
}


def check_schema(items: list[dict]) -> None:
    for item in items:
        missing = [k for k in REQUIRED if not item.get(k)]
        if missing:
            raise SchemaChanged(f"Nguồn dữ liệu thiếu trường bắt buộc: {', '.join(missing)}")
    if items and not any("playCount" in i for i in items):
        raise SchemaChanged("Nguồn dữ liệu không còn trả về lượt xem")


def flag(value) -> int | None:
    return None if value is None else int(bool(value))


def owner(item: dict, known: set[str]) -> str | None:
    for value in (item.get("input"), item["authorMeta"].get("name")):
        if isinstance(value, str) and value.lstrip("@").lower() in known:
            return value.lstrip("@").lower()
    return None


def store(conn: sqlite3.Connection, username: str, item: dict, scanned_at: str) -> None:
    meta = item.get("videoMeta") or {}
    tags = [t.get("name") for t in item.get("hashtags") or [] if t.get("name")]
    created = datetime.fromisoformat(item["createTimeISO"].replace("Z", "+00:00"))
    conn.execute(
        "INSERT INTO videos(id, username, url, caption, hashtags, created_at, duration, music,"
        " is_ad, is_pinned, is_slideshow, author_id, author_name, has_shop)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET"
        " author_id=COALESCE(excluded.author_id, author_id),"
        " author_name=COALESCE(excluded.author_name, author_name),"
        " has_shop=COALESCE(excluded.has_shop, has_shop),"
        " caption=excluded.caption, is_ad=COALESCE(excluded.is_ad, is_ad), is_pinned=excluded.is_pinned",
        (
            str(item["id"]), username, item["webVideoUrl"], item.get("text"),
            json.dumps(tags, ensure_ascii=False), iso(created), meta.get("duration"),
            (item.get("musicMeta") or {}).get("musicName"), flag(item.get("isAd")),
            flag(item.get("isPinned")), flag(item.get("isSlideshow")),
            item["authorMeta"].get("id"), item["authorMeta"].get("nickName"),
            flag(item.get("hasTikTokShopProduct")),
        ),
    )
    conn.execute(
        "INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?,?,?,?)",
        (str(item["id"]), scanned_at, *(item.get(k) for k in METRICS.values())),
    )


def scan_plan(
    conn: sqlite3.Connection, settings: Settings, channels: list[Channel], week: str,
    force: bool = False,
) -> dict[int, list[str]]:
    """Kênh còn phải quét trong tuần, gom theo số video mỗi kênh."""
    done = {
        r["username"]
        for r in conn.execute(
            "SELECT username FROM channel_scans WHERE week=? AND ok=1", (week,)
        )
    }
    seen = {r[0] for r in conn.execute("SELECT username FROM channel_scans WHERE ok=1")}
    groups: dict[int, list[str]] = defaultdict(list)
    for c in channels:
        if c.username in done and not force:
            continue
        default = (
            settings.data.results_per_channel
            if c.username in seen
            else settings.data.first_results_per_channel
        )
        groups[c.limit or default].append(c.username)
    return groups


def collect(
    conn: sqlite3.Connection, gateway, settings: Settings, channels: list[Channel],
    now: datetime, force: bool = False,
) -> dict[str, str]:
    """Quét các kênh chưa thành công trong tuần. Trả về {kênh lỗi: lý do}."""
    week = week_of(now)
    groups = scan_plan(conn, settings, channels, week, force)
    previous = {
        r["username"]: r["last"]
        for r in conn.execute(
            "SELECT username, MAX(scanned_at) AS last FROM channel_scans"
            " WHERE ok=1 GROUP BY username"
        )
    }

    failures: dict[str, str] = {}
    scanned_at = iso(now)
    for limit, names in groups.items():
        result = run_actor(
            conn, gateway, settings, "collect", settings.data.profile_actor,
            {
                "profiles": names, "resultsPerPage": limit,
                "profileSorting": "latest", "excludePinnedPosts": True,
                "shouldDownloadVideos": False,
            },
            expected=limit * len(names), unit_usd=settings.data.usd_per_result, now=now,
        )
        good = [i for i in result.items if not (i.get("errorCode") or i.get("error"))]
        check_schema(good)
        by_channel: dict[str, list[dict]] = defaultdict(list)
        for item in good:
            username = owner(item, set(names))
            if username:
                by_channel[username].append(item)
        with conn:
            for name in names:
                items = by_channel[name]
                error = None if items else "Không có video (kênh đổi tên, bị khóa hoặc rỗng)"
                if error:
                    failures[name] = error
                for item in items:
                    store(conn, name, item, scanned_at)
                newest_only = name in previous and len(items) >= limit and all(
                    iso(datetime.fromisoformat(i["createTimeISO"].replace("Z", "+00:00")))
                    > previous[name]
                    for i in items
                )
                conn.execute(
                    "INSERT OR REPLACE INTO channel_scans VALUES(?,?,?,?,?,?,?)",
                    (week, name, scanned_at, int(bool(items)), len(items),
                     int(newest_only), error),
                )
    return failures

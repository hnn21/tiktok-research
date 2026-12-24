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


def sync_channels(conn: sqlite3.Connection, channels: list[Channel]) -> None:
    with conn:
        conn.execute("UPDATE channels SET active=0")
        conn.executemany(
            "INSERT INTO channels(username, grp, product, active) VALUES(?,?,?,1)"
            " ON CONFLICT(username) DO UPDATE SET"
            " grp=excluded.grp, product=excluded.product, active=1",
            [(c.username, c.group, c.product) for c in channels],
        )


def check_schema(items: list[dict]) -> None:
    for item in items:
        missing = [k for k in REQUIRED if not item.get(k)]
        if missing:
            raise SchemaChanged(f"Apify thiếu trường bắt buộc: {', '.join(missing)}")
    if items and not any("playCount" in i for i in items):
        raise SchemaChanged("Apify không còn trả về playCount")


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
        "INSERT INTO videos VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET"
        " caption=excluded.caption, is_ad=excluded.is_ad, is_pinned=excluded.is_pinned",
        (
            str(item["id"]), username, item["webVideoUrl"], item.get("text"),
            json.dumps(tags, ensure_ascii=False), iso(created), meta.get("duration"),
            (item.get("musicMeta") or {}).get("musicName"), flag(item.get("isAd")),
            flag(item.get("isPinned")), flag(item.get("isSlideshow")),
        ),
    )
    conn.execute(
        "INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?,?,?,?)",
        (str(item["id"]), scanned_at, *(item.get(k) for k in METRICS.values())),
    )


def collect(
    conn: sqlite3.Connection, gateway, settings: Settings, channels: list[Channel],
    now: datetime, force: bool = False,
) -> dict[str, str]:
    """Quét các kênh chưa thành công trong tuần. Trả về {kênh lỗi: lý do}."""
    week = week_of(now)
    sync_channels(conn, channels)
    done = {
        r["username"]
        for r in conn.execute(
            "SELECT username FROM channel_scans WHERE week=? AND ok=1", (week,)
        )
    }
    previous = {
        r["username"]: r["last"]
        for r in conn.execute(
            "SELECT username, MAX(scanned_at) AS last FROM channel_scans"
            " WHERE ok=1 GROUP BY username"
        )
    }
    groups: dict[int, list[str]] = defaultdict(list)
    for c in channels:
        if c.username in done and not force:
            continue
        default = (
            settings.apify.results_per_channel
            if c.username in previous
            else settings.apify.first_results_per_channel
        )
        groups[c.limit or default].append(c.username)

    failures: dict[str, str] = {}
    scanned_at = iso(now)
    for limit, names in groups.items():
        result = run_actor(
            conn, gateway, settings, "collect", settings.apify.profile_actor,
            {
                "profiles": names, "resultsPerPage": limit,
                "profileSorting": "latest", "excludePinnedPosts": True,
                "shouldDownloadVideos": False,
            },
            expected=limit * len(names), unit_usd=settings.apify.usd_per_result, now=now,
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

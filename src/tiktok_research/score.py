import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from tiktok_research.config import SelectSettings
from tiktok_research.db import iso


@dataclass(frozen=True)
class VideoStat:
    id: str
    username: str
    group: str
    created_at: datetime
    scanned_at: datetime
    views: int
    duration: float

    @property
    def age_days(self) -> float:
        return (self.scanned_at - self.created_at).total_seconds() / 86400


@dataclass(frozen=True)
class Scored:
    stat: VideoStat
    score: float
    low_confidence: bool


def bucket(age_days: float) -> int:
    return 0 if age_days < 8 else 1 if age_days < 31 else 2


def load_stats(
    conn: sqlite3.Connection, cfg: SelectSettings, now: datetime
) -> list[VideoStat]:
    rows = conn.execute(
        """SELECT v.id, v.username, c.grp, v.created_at, s.scanned_at, s.views, v.duration
           FROM videos v JOIN channels c ON c.username=v.username AND c.active=1
           JOIN snapshots s ON s.video_id=v.id AND s.scanned_at=(
             SELECT MAX(scanned_at) FROM snapshots
             WHERE video_id=v.id AND views IS NOT NULL)
           WHERE COALESCE(v.is_ad,0)=0 AND COALESCE(v.is_pinned,0)=0
             AND COALESCE(v.is_slideshow,0)=0 AND v.created_at>=?""",
        (iso(now - timedelta(days=cfg.max_age_days)),),
    )
    stats = [
        VideoStat(
            r["id"], r["username"], r["grp"], datetime.fromisoformat(r["created_at"]),
            datetime.fromisoformat(r["scanned_at"]), r["views"], r["duration"] or 0,
        )
        for r in rows
    ]
    return [s for s in stats if s.age_days >= cfg.min_age_days]


def score_all(stats: list[VideoStat], cfg: SelectSettings) -> list[Scored]:
    result = []
    for stat in stats:
        peers = [s for s in stats if s.username == stat.username and s.id != stat.id]
        same_age = [s for s in peers if bucket(s.age_days) == bucket(stat.age_days)]
        low = len(same_age) < cfg.min_peers
        base = peers if low else same_age
        if len(base) < cfg.min_peers:
            continue
        middle = median(s.views for s in base)
        if middle > 0:
            result.append(Scored(stat, stat.views / middle, low))
    return result


def match_control(
    outlier: VideoStat, scored: list[Scored], used: set[str], cfg: SelectSettings
) -> Scored | None:
    options = [
        s for s in scored
        if s.stat.username == outlier.username and s.stat.id not in used
        and cfg.control_min <= s.score <= cfg.control_max
    ]
    return min(
        options,
        key=lambda s: (
            abs((s.stat.created_at - outlier.created_at).days),
            abs(s.stat.duration - outlier.duration),
        ),
        default=None,
    )


def fill_selection(
    conn: sqlite3.Connection, week: str, now: datetime, cfg: SelectSettings
) -> int:
    """Bổ sung video cho đủ hạn mức tuần; gọi lại sau khi tải lỗi để thay thế."""
    scored = [s for s in score_all(load_stats(conn, cfg, now), cfg) if s.stat.group != "dhc"]
    by_id = {s.stat.id: s for s in scored}
    used = {r["video_id"] for r in conn.execute("SELECT video_id FROM selections")}
    added = 0

    def add(item: Scored, role: str, pair_id: str | None) -> None:
        nonlocal added
        conn.execute(
            "INSERT INTO selections(week, video_id, role, score, low_confidence, pair_id)"
            " VALUES(?,?,?,?,?,?)",
            (week, item.stat.id, role, item.score, int(item.low_confidence), pair_id),
        )
        used.add(item.stat.id)
        added += 1

    with conn:
        conn.execute(
            """UPDATE selections SET status='dropped'
               WHERE week=? AND role='control' AND status='active' AND pair_id IN (
                 SELECT video_id FROM selections WHERE status='failed')""",
            (week,),
        )
        outliers = [
            r["video_id"] for r in conn.execute(
                "SELECT video_id FROM selections WHERE week=? AND role='outlier'"
                " AND status='active'", (week,),
            )
        ]
        per_channel = Counter(by_id[i].stat.username for i in outliers if i in by_id)
        fresh = now - timedelta(days=7)
        for item in sorted(scored, key=lambda s: -s.score):
            if item.score < cfg.outlier_score or len(outliers) >= cfg.max_outliers:
                break
            name = item.stat.username
            if (
                item.stat.id in used or item.stat.scanned_at < fresh
                or per_channel[name] >= cfg.max_per_channel
            ):
                continue
            add(item, "outlier", None)
            outliers.append(item.stat.id)
            per_channel[name] += 1
        paired = {
            r["pair_id"] for r in conn.execute(
                "SELECT pair_id FROM selections WHERE role='control' AND status='active'"
            )
        }
        for video_id in outliers:
            if video_id in paired or video_id not in by_id:
                continue
            control = match_control(by_id[video_id].stat, scored, used, cfg)
            if control:
                add(control, "control", video_id)
    return added

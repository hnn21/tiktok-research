"""Số liệu từng video. Báo cáo, Tra cứu và Excel cùng dùng hàm load nên luôn khớp nhau."""

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from itertools import groupby
from statistics import median

from tiktok_research.analyze import normal
from tiktok_research.config import VN
from tiktok_research.formats import num, seconds

RISING, COOLING, TREND_VIEWS = 1.2, 0.8, 5000
NEW_DAYS = 30
GAP = timedelta(hours=12)
ENOUGH = 3  # dưới 3 video thì chưa so sánh các kiểu hook với nhau
UNSORTED = "Chưa phân loại"
PACES = ["Đang tăng", "Mới", "Ổn định", "Hạ nhiệt", "Chưa đủ số đo"]
SOURCES = ["TOP ngành", "Đối thủ", "DHC", "Video lẻ"]
STATES = {"waiting": "Đang chờ", "no_file": "Không tải được", "error": "Lỗi, cần xem"}
SORTS = {
    "gain": "View trong khoảng", "per_day": "View tăng/ngày",
    "lift": "Vượt trội so với kênh", "views": "Tổng view",
    "saves": "Tỷ lệ lưu, chia sẻ", "engagement": "Tỷ lệ tương tác", "created": "Ngày đăng",
}
TREE = (("tru", "pillar"), ("goc", "angle_group"), ("hook", "hook"))  # tham số trên link, trường của video
FRESH_MEASURE = 7  # lần đo cuối cũ hơn thế này thì chưa biết hiện nay ra sao
LIFT_DAYS, LIFT_VIDEOS = 90, 5  # so với video khác của kênh đăng trong 90 ngày, cần ít nhất 5 video
MAX_GAP = 14  # hai lần đo xa hơn thế này thì không ước tính số ở giữa


def local_day(value: datetime) -> date:
    return value.astimezone(VN).date()


def spaced(points: list[dict]) -> list[dict]:
    """Hai lần đo cách nhau dưới 12 giờ thì chỉ lấy lần sau, để nhịp không bị nhiễu."""
    kept: list[dict] = []
    for point in reversed(points):
        if not kept or kept[-1]["at"] - point["at"] >= GAP:
            kept.append(point)
    return kept[::-1]


def pace(rate: float, previous: float | None, age: float) -> str:
    if previous is None:
        return "Mới" if age <= NEW_DAYS else "Chưa đủ số đo"
    if rate >= previous * RISING and rate > 0:
        return "Đang tăng"
    return "Hạ nhiệt" if rate <= previous * COOLING and previous > 0 else "Ổn định"


def timeline(points: list[dict], created: datetime) -> list[dict]:
    """Mỗi lần đo kèm view tăng/ngày và nhịp so với lần trước."""
    result: list[dict] = []
    for i, point in enumerate(spaced(points)):
        if i:
            before = result[-1]
            days = (point["at"] - before["at"]) / timedelta(days=1)
            gained = point["views"] - before["views"]
        else:
            days, gained = max(1.0, (point["at"] - created) / timedelta(days=1)), point["views"]
        rate = max(0, gained) / days
        previous = result[-1]["per_day"] if i else None
        result.append({**point, "per_day": rate, "previous": previous, "pace": pace(
            rate, previous, (point["at"] - created) / timedelta(days=1))})
    return result


def gained(points: list[dict], created: datetime, at: date, k: int) -> int | None:
    """View có thêm trong k ngày tính tới lần đo cuối của video; None khi không đủ lần đo."""
    last = local_day(points[-1]["at"])
    if (at - last).days >= FRESH_MEASURE:
        return None
    start = last - timedelta(days=k)
    if local_day(created) >= start:
        return points[-1]["views"]
    before = [p for p in points if local_day(p["at"]) <= start]
    if not before:
        return None
    a, b = before[-1], next(p for p in points if local_day(p["at"]) > start)
    first = local_day(a["at"])
    gap = (local_day(b["at"]) - first).days
    if first < start and gap > MAX_GAP:
        return None
    # Không có số đúng ngày đầu kỳ thì chia đều giữa hai lần đo hai bên.
    base = a["views"] + (b["views"] - a["views"]) * (start - first).days / gap
    return round(points[-1]["views"] - base)


def share(top: list[int | None], views: int) -> float | None:
    return sum(v or 0 for v in top) / views if views and any(v is not None for v in top) else None


def measured_days(conn: sqlite3.Connection, limit: int = 60) -> list[date]:
    times = conn.execute("SELECT DISTINCT scanned_at FROM snapshots WHERE views IS NOT NULL")
    return sorted({local_day(datetime.fromisoformat(r[0])) for r in times}, reverse=True)[:limit]


def load(
    conn: sqlite3.Connection, at: date | None = None, k: int = 7, hidden: bool = False
) -> list[dict]:
    """Mọi video có số đo tới hết ngày at. hidden: gồm cả category đã tắt."""
    # shortcut: tính lại mọi video ở mỗi lần mở trang, đổi sang bảng tính sẵn khi quá ~20.000 video
    at = at or next(iter(measured_days(conn, 1)), date.today())
    points: dict[str, list[dict]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM snapshots WHERE views IS NOT NULL ORDER BY scanned_at"):
        moment = datetime.fromisoformat(r["scanned_at"])
        if local_day(moment) <= at:
            points[r["video_id"]].append({**dict(r), "at": moment})
    channels = {r["username"]: r for r in conn.execute("SELECT * FROM channels")}
    waiting = {r["video_id"]: r for r in conn.execute("SELECT * FROM queue")}
    ranked = {
        r["video_id"]: r for r in conn.execute(
            "SELECT * FROM rankings WHERE captured_on<=? ORDER BY captured_on, period DESC",
            (at.isoformat(),),
        )
    }
    samples = {r["video_id"]: dict(r) for r in conn.execute("SELECT * FROM samples")}
    off = {r[0] for r in conn.execute("SELECT name FROM categories WHERE active=0")}
    videos, usual = [], defaultdict(dict)
    for r in conn.execute(
        "SELECT v.*, a.result_json, a.created_at AS analysed_at FROM videos v"
        " LEFT JOIN analyses a ON a.video_id=v.id AND a.status='ok'"
    ):
        if r["id"] not in points:
            continue
        created = datetime.fromisoformat(r["created_at"])
        if not r["is_ad"] and local_day(created) >= at - timedelta(days=LIFT_DAYS):
            usual[r["username"]][r["id"]] = points[r["id"]][-1]["views"]
        analysis = json.loads(r["result_json"]) if r["result_json"] else None
        category = analysis["category"] if analysis else UNSORTED
        if category in off and not hidden:
            continue
        own, rank, wait = channels.get(r["username"]), ranked.get(r["id"]), waiting.get(r["id"])
        history = timeline(points[r["id"]], created)
        last = history[-1]
        caption = " ".join((r["caption"] or "").split())
        sources = ["TOP ngành"] if rank else []
        if own:
            sources.append("DHC" if own["grp"] == "dhc" else "Đối thủ")
        videos.append({
            "id": r["id"], "url": r["url"], "username": r["username"], "caption": caption,
            "channel": (own["name"] if own else "") or f"@{r['username']}",
            "title": analysis["title"] if analysis else caption[:70] or f"Video {r['id']}",
            "author_id": r["author_id"], "author": (own["name"] if own else "") or r["author_name"]
            or f"@{r['username']}", "shop": None if r["has_shop"] is None else bool(r["has_shop"]),
            "products": analysis["products"] if analysis else [],
            # Kịch bản bóc bằng bản cũ có thể thiếu các trường này.
            "pillar": (analysis or {}).get("content_pillar"),
            "angle_group": (analysis or {}).get("content_angle_group"),
            "angle": (analysis or {}).get("content_angle"),
            "created": created, "fresh": local_day(created) >= at - timedelta(days=k),
            "duration": r["duration"], "is_ad": bool(r["is_ad"]),
            "slideshow": bool(r["is_slideshow"]), "picked_week": r["picked_week"],
            "sources": sources or ["Video lẻ"], "rank": rank["rank"] if rank else None,
            "rank_day": rank["captured_on"] if rank else None,
            "rank_period": rank["period"] if rank else None,
            "category": category, "goal": analysis["goal"] if analysis else None,
            "hook": analysis["hook_type"] if analysis else None, "analysis": analysis,
            "structure": " → ".join(role for role, _ in groupby(
                s["role"] for s in analysis["scenes"])) if analysis else "",
            "analysed_at": r["analysed_at"], "sample": samples.get(r["id"]), "queue": dict(wait) if wait else None,
            "state": STATES[wait["status"]] if wait else "Đã lưu" if analysis else "Chưa bóc",
            "views": last["views"], "per_day": last["per_day"], "previous": last["previous"],
            "pace": last["pace"], "measured": last["at"], "first": points[r["id"]][0]["at"],
            "trending": last["pace"] in ("Đang tăng", "Mới") and last["per_day"] >= TREND_VIEWS,
            "gain": gained(points[r["id"]], created, at, k), "history": history,
            "engagement": share([last["likes"], last["comments"]], last["views"]),
            "saves": share([last["saves"], last["shares"]], last["views"]),
        })
    for v in videos:
        v["lift"] = lift(v["views"], [n for i, n in usual[v["username"]].items() if i != v["id"]])
    return ordered(videos, "gain")


def lift(views: int, others: list[int]) -> float | None:
    """View gấp mấy lần mức thường (trung vị) của các video khác cùng kênh."""
    level = median(others) if len(others) >= LIFT_VIDEOS else 0
    return views / level if level else None


def ordered(videos: list[dict], key: str) -> list[dict]:
    """Giảm dần; video thiếu số luôn đứng cuối."""
    known = sorted((v for v in videos if v[key] is not None), key=lambda v: v[key], reverse=True)
    return known + [v for v in videos if v[key] is None]


def script_text(scenes: list[dict]) -> str:
    """Cả kịch bản thành chữ, mỗi cảnh một dòng, để đọc trong một ô Excel."""
    lines = []
    for s in scenes:
        parts = [f"{seconds(s['start_second'])}–{seconds(s['end_second'])} giây, {s['role']}"]
        for label, text in (("Hình", s["visual"]), ("Lời", s["speech"]), ("Chữ", s["on_screen_text"])):
            if text:
                parts.append(f"{label}: {text.strip().rstrip('.')}")
        lines.append(". ".join(parts))
    return "\n".join(lines)


def words(video: dict) -> str:
    a = video["analysis"] or {}
    parts = [video["title"], video["channel"], video["username"], video["caption"]]
    parts += [*a.get("products", []), a.get("content_angle", "")]
    for s in a.get("scenes", []):
        parts += [s["speech"], s["on_screen_text"], s["visual"]]
    return normal(" ".join(parts))


def search(videos: list[dict], f: dict[str, str]) -> list[dict]:
    text = normal(f.get("q", "").strip())

    def fits(v: dict) -> bool:
        wanted = {"kenh": "channel", "nhom": "category", "muc": "goal", **dict(TREE)}
        return (
            (not text or text in words(v))
            and all(not f.get(k) or (v[name] or UNSORTED) == f[k] for k, name in wanted.items())
            and (not f.get("sp") or normal(f["sp"]) in map(normal, v["products"]))
            and (f.get("moi") != "1" or v["fresh"])
            and (not f.get("nguon") or f["nguon"] in v["sources"])
            and (not f.get("nhip") or (
                v["trending"] if f["nhip"] == "trending" else v["pace"] == f["nhip"]))
            and (f.get("qc") not in ("0", "1") or v["is_ad"] == (f["qc"] == "1"))
        )

    key = f.get("xep", "")
    return ordered([v for v in videos if fits(v)], key if key in SORTS else "gain")


def middle(values: list[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return median(known) if known else None


def totals(videos: list[dict]) -> dict:
    known = [v["gain"] for v in videos if v["gain"] is not None]
    return {
        "videos": len(videos), "gain": sum(known) if known else None,
        "unknown": len(videos) - len(known), "middle": middle([v["gain"] for v in videos]),
        "engagement": middle([v["engagement"] for v in videos]),
        "saves": middle([v["saves"] for v in videos]),
        "best": ordered(videos, "gain")[0] if videos else None,
    }


def group(videos: list[dict], by: str) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for v in videos:
        groups[v[by] or UNSORTED].append(v)
    rows = [{"name": name, **totals(items)} for name, items in groups.items()]
    return sorted(rows, key=lambda g: -(g["gain"] or 0))


def tree(videos: list[dict], f: dict[str, str], depth: int = 0, above: dict | None = None) -> list[dict]:
    """Các dòng pillar, angle, hook theo thứ tự hiện ra; chỉ mở nhánh đang chọn."""
    key, field = TREE[depth]
    rows = []
    for row in group(videos, field):
        path = {**(above or {}), key: row["name"]}
        is_open = f.get(key) == row["name"]
        rows.append({**row, "depth": depth, "path": path, "open": is_open})
        if is_open and depth + 1 < len(TREE) and row["name"] != UNSORTED:
            inside = [v for v in videos if v[field] == row["name"]]
            rows += tree(inside, f, depth + 1, path)
    return rows


def common_hook(videos: list[dict]) -> tuple[str, int] | None:
    return next(iter(Counter(v["hook"] for v in videos if v["hook"]).most_common(1)), None)


def competitor_table(conn: sqlite3.Connection, videos: list[dict]) -> list[dict]:
    rows = []
    for c in conn.execute(
        "SELECT c.*, EXISTS(SELECT 1 FROM channel_scans s WHERE s.username=c.username AND s.ok=1)"
        " AS scanned FROM channels c WHERE c.grp!='dhc'"
        " ORDER BY COALESCE(NULLIF(c.name,''), c.username)"
    ):
        own = [v for v in videos if v["username"] == c["username"]]
        if not c["active"] and not own:
            continue
        hook = common_hook(own)
        rows.append({
            "username": c["username"], "channel": c["name"] or f"@{c['username']}",
            "active": bool(c["active"]), "scanned": bool(c["scanned"]), "fresh": sum(v["fresh"] for v in own),
            "ads": sum(v["is_ad"] for v in own), "hook": hook[0] if hook else None, **totals(own),
        })
    return rows


def headline(trending: list[dict]) -> str:
    if not trending:
        return ""
    top, hook = trending[0], common_hook(trending)
    text = f"{len(trending)} video đang trending. "
    if hook and hook[1] > 1:
        text += f"Hook gặp nhiều nhất: {hook[0]} ({hook[1]}/{len(trending)} video). "
    elif hook:
        text += "Chưa có kiểu hook nào lặp lại trong nhóm này. "
    return text + f"Dẫn đầu là “{top['title']}”."


def hook_table(videos: list[dict]) -> list[dict]:
    """Xếp theo view điển hình (trung vị) mỗi video; kiểu có quá ít video đứng sau."""
    rows = group([v for v in videos if v["hook"] and v["gain"] is not None], "hook")
    return sorted(rows, key=lambda r: (r["videos"] < ENOUGH, -r["middle"]))


def key_points(
    trending: list[dict], rivals: list[dict], hooks: list[dict], k: int
) -> list[tuple[str, str]]:
    """Vài câu mở đầu báo cáo, mỗi câu kèm mục để xem chi tiết."""
    points = [(headline(trending) or "Chưa có video nào đạt mức trending với bộ lọc này.", "trending")]
    solid = [h for h in hooks if h["videos"] >= ENOUGH]
    if len(solid) > 1:
        points.append((
            f"Trong {len(solid)} kiểu hook có từ {ENOUGH} video trở lên, “{solid[0]['name']}” có view"
            f" điển hình cao nhất: {num(solid[0]['middle'])} view mỗi video trong {k} ngày.", "hook"))
    elif hooks:
        points.append((
            f"Chưa đủ dữ liệu để so sánh các kiểu hook: cần ít nhất 2 kiểu, mỗi kiểu {ENOUGH} video"
            " đã bóc kịch bản.", "hook"))
    active = [r for r in rivals if r["gain"]]
    if active:
        lead = max(active, key=lambda r: r["gain"])
        points.append((
            f"{lead['channel']} thêm nhiều view nhất trong nhóm đối thủ: {num(lead['gain'])} view"
            f" và {lead['fresh']} video mới trong {k} ngày.", "doi-thu"))
    return points

import threading
from collections.abc import Sequence
from datetime import datetime, timedelta

from fastapi import APIRouter, FastAPI, HTTPException, Request

from tiktok_research import jobs
from tiktok_research.channels import active_channels
from tiktok_research.config import VN, week_of
from tiktok_research.db import connect, iso
from tiktok_research.intake import MAX_LINKS
from tiktok_research.pick import tracked
from tiktok_research.pipeline import PARTS, database_path, estimate
from tiktok_research.process import ai_room, workable
from tiktok_research.top import SIZE, is_due
from tiktok_research.web.common import Conn, Form, go, job_state, missing_keys, page, root_of

router = APIRouter(prefix="/chay")
JOBS = PARTS | {"do-lai": ("measure",)}  # nút trên trang -> các bước của lượt chạy
STATUS = {
    "running": "Đang chạy", "done": "Hoàn tất", "failed": "Lỗi", "stopped": "Đã dừng",
    "interrupted": "Bị ngắt",
}
IDLE = ("Chưa chạy", "")  # trạng thái và ghi chú của một bước chưa có gì


def is_auto(conn) -> bool:
    """App có tự bóc kịch bản khi có video chờ không; mặc định là có."""
    row = conn.execute("SELECT value FROM meta WHERE key='auto_process'").fetchone()
    return row is None or row[0] == "1"


def set_auto(conn, on: bool) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO meta VALUES('auto_process',?)", (str(int(on)),))


def flows(conn, plans: dict, room: int, job: dict | None, now: datetime) -> dict[str, list[dict]]:
    """Bốn bước của mỗi phần kèm trạng thái, tính từ số liệu trong tuần này."""
    week, today = week_of(now), now.astimezone(VN)
    since = iso(today.replace(hour=0, minute=0, second=0) - timedelta(days=today.weekday()))

    def count(sql: str, *values) -> int:
        return conn.execute("SELECT COUNT(DISTINCT " + sql, values).fetchone()[0]

    result = {}
    for part in PARTS:
        waiting = count("video_id) FROM queue WHERE part=? AND status='waiting'", part)
        stuck = count("video_id) FROM queue WHERE part=? AND status!='waiting'", part)
        saved = "a.video_id) FROM analyses a JOIN videos v ON v.id=a.video_id WHERE v.part=?"
        total, done = count(saved, part), count(saved + " AND a.created_at>=?", part, since)
        taken = waiting + stuck + done
        if part == "kenh":
            steps = _channel_steps(conn, count, plans[part].channels, week, since)
        elif part == "top":
            due = is_due(conn, now)
            state = "Chưa chạy" if due else "Xong"
            steps = [("top", "Quét bảng TOP", state, f"TOP {SIZE} video của tuần"),
                     ("top_pick", "Video", state, "" if due else f"Chọn {taken} để bóc")]
        else:
            read = done + count("id) FROM videos JOIN queue ON id=video_id WHERE queue.part=?", part)
            steps = [("", "Nhận link", *(("Xong", f"{taken} link tuần này") if taken else IDLE)),
                     ("", "Video", *(("Xong" if read == taken else "Đang chờ",
                                      f"Đã đọc {read}/{taken} video") if taken else IDLE))]
        if waiting:
            third = "Đang chờ", f"{waiting} video chờ" + ("" if room else ", đã hết hạn mức tháng")
        elif stuck:
            third = "Cần xem", f"{stuck} video lỗi, mở Video đang chờ"
        else:
            third = ("Xong", f"{done} video tuần này") if done else IDLE
        steps += [("process", "Bóc kịch bản", *third),
                  ("", "Ghi vào kho", *(("Xong", f"{total} kịch bản đã lưu") if total else IDLE))]
        result[part] = [
            {"name": name, "text": text, "state": "Đang chạy" if job and step
             and (job["part"], job["step"]) == (part, step) else state}
            for step, name, state, text in steps
        ]
    return result


def _channel_steps(conn, count, left: int, week: str, since: str) -> list[tuple]:
    active = len(active_channels(conn))
    failed = count(
        "s.username) FROM channel_scans s JOIN channels c USING(username) WHERE s.week=? AND s.ok=0"
        " AND c.active=1 AND s.username NOT IN"
        " (SELECT username FROM channel_scans WHERE week=? AND ok=1)", week, week)
    if failed:
        scan = "Cần xem", f"{failed} kênh lỗi, xem ở Thiết lập"
    elif left == active:
        scan = "Chưa chạy", f"{active} kênh chờ quét" if active else "Chưa bật kênh nào"
    else:
        scan = ("Đang chờ", f"Còn {left}/{active} kênh") if left else ("Xong", f"{active} kênh tuần này")
    found = count(
        "s.video_id) FROM snapshots s JOIN videos v ON v.id=s.video_id"
        " JOIN channels c ON c.username=v.username WHERE s.scanned_at>=?", since)
    picked = count("id) FROM videos WHERE picked_week=?", week)
    pick = ("Xong", f"{found} video, chọn {picked} để bóc") if found else IDLE
    return [("collect", "Quét kênh", *scan), ("pick", "Video", *pick)]


def situation(request: Request, conn) -> dict:
    """Số liệu của trang và lý do chưa chạy được từng việc; trống là chạy được."""
    now, settings = jobs.utcnow(), request.app.state.settings
    folder, again = root_of(request) / "data/videos", len(tracked(conn, now))
    missing = missing_keys(request)
    key, finished = "Thiếu khóa dịch vụ" if missing else "", "Tuần này đã chạy xong"
    plans = {part: estimate(conn, settings, week_of(now), now, part) for part in PARTS}
    ready = {part: len(workable(conn, settings, folder, now, part)) for part in PARTS}
    return {
        "plans": plans, "ready": ready, "again": again, "missing": missing,
        "flows": flows(conn, plans, ai_room(conn, settings, now), job_state(conn), now),
        "why": {
            "kenh": key or ("Chưa bật kênh nào" if not active_channels(conn) else
                            "" if plans["kenh"].channels or plans["kenh"].videos else finished),
            "top": "Cần khóa TikHub" if missing_keys(request, "top") else
                   "" if is_due(conn, now) or ready["top"] else finished,
            "link": key or ("" if ready["link"] else "Chưa có video nào bóc được lúc này"),
            "do-lai": key or ("" if again else "Chưa có video nào tới lượt đo"),
        },
    }


def screen(request: Request, conn, status: int = 200, **extra):
    settings = request.app.state.settings
    now, history = situation(request, conn), jobs.recent(conn)
    waiting = conn.execute(
        "SELECT q.*, v.caption, v.id IS NOT NULL AS stored FROM queue q"
        " LEFT JOIN videos v ON v.id=q.video_id ORDER BY q.status='waiting', q.added_at DESC"
        " LIMIT 60"
    ).fetchall()
    return page(request, conn, "runs.html", "runs", status, **{
        "auto_on": is_auto(conn), "waiting": waiting, "select": settings.select, "top_size": SIZE,
        "queued": sum(w["status"] == "waiting" for w in waiting),
        "per_video": settings.data.usd_per_download + settings.gemini.video_cost(),
        "again_cost": now["again"] * settings.data.usd_per_lookup,
        "history": [j for j in history if j["status"] != "running"], "status_names": STATUS,
        "max_links": MAX_LINKS, "links": "", "check": None, "error": "", "file_error": "",
        **now, **extra,
    })


@router.get("")
def show(request: Request, conn: Conn):
    return screen(request, conn)


def work(app: FastAPI, job_id: int, steps: Sequence[str], source: str) -> None:
    runner = None
    try:
        runner = app.state.make_app()
        runner.run(steps, source, job_id)
    except Exception as exc:
        # Lỗi khi đang chạy đã được ghi; dòng dưới chỉ có tác dụng nếu app chưa kịp khởi động.
        print(f"Lượt chạy {job_id} lỗi: {type(exc).__name__}")
        conn = connect(database_path(app.state.root))
        try:
            jobs.finish(conn, job_id, "failed", [], f"Không khởi động được ({type(exc).__name__})")
        finally:
            conn.close()
    finally:
        if runner is not None:
            runner.conn.close()


def launch(app: FastAPI, conn, steps: Sequence[str], source: str) -> bool:
    """Chạy ở luồng nền, source là tên phần đang chạy; False khi đang có lượt khác."""
    try:
        job_id = jobs.start(conn, week_of(jobs.utcnow()), source)
    except jobs.JobBusy:
        return False
    threading.Thread(target=work, args=(app, job_id, steps, source), daemon=True).start()
    return True


@router.post("")
def start(request: Request, conn: Conn, form: Form):
    job = form.get("viec", "")
    if job not in JOBS:
        raise HTTPException(404)
    if situation(request, conn)["why"][job]:
        return go("/chay")  # Trang tự ghi lý do cạnh nút.
    return go("/chay", "" if launch(request.app, conn, JOBS[job], job) else "chay-ban")


@router.post("/dung")
def stop(conn: Conn, form: Form):
    jobs.request_stop(conn)
    return go("/chay", "chay-dung")


@router.get("/trang-thai")
def status(conn: Conn):
    return {"job": job_state(conn)}

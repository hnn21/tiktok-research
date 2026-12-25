import threading
from collections.abc import Sequence

from fastapi import APIRouter, FastAPI, Request

from tiktok_research import jobs
from tiktok_research.channels import active_channels
from tiktok_research.config import week_of
from tiktok_research.db import connect
from tiktok_research.pipeline import STEPS, database_path, estimate
from tiktok_research.web.common import Conn, Form, go, job_state, missing_keys, page

router = APIRouter(prefix="/chay")
STATUS = {
    "running": "Đang chạy", "done": "Hoàn tất", "failed": "Lỗi", "stopped": "Đã dừng",
    "interrupted": "Bị ngắt",
}


@router.get("")
def show(request: Request, conn: Conn):
    now = jobs.utcnow()
    week = week_of(now)
    state = job_state(conn)
    history = jobs.recent(conn)
    this_week = [j for j in history if j["week"] == week and j["status"] != "running"]
    return page(
        request, conn, "runs.html", "runs", week=week, history=history, status_names=STATUS,
        missing=missing_keys(request), channel_count=len(active_channels(conn)),
        resumable=bool(this_week) and this_week[0]["status"] != "done",
        running=state, plan=estimate(conn, request.app.state.settings, week, now),
    )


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


def launch(app: FastAPI, conn, steps: Sequence[str], source: str = "web") -> bool:
    """Chạy ở luồng nền; False khi đang có lượt khác."""
    try:
        job_id = jobs.start(conn, week_of(jobs.utcnow()), source)
    except jobs.JobBusy:
        return False
    threading.Thread(target=work, args=(app, job_id, steps, source), daemon=True).start()
    return True


@router.post("")
def start(request: Request, conn: Conn, form: Form):
    if missing_keys(request) or not active_channels(conn):
        return go("/chay")
    return go("/chay", "" if launch(request.app, conn, tuple(STEPS)) else "chay-ban")


@router.post("/dung")
def stop(conn: Conn, form: Form):
    jobs.request_stop(conn)
    return go("/chay", "chay-dung")


@router.get("/trang-thai")
def status(conn: Conn):
    return {"job": job_state(conn)}

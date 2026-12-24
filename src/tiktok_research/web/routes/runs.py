import threading

from fastapi import APIRouter, FastAPI, Request

from tiktok_research import jobs
from tiktok_research.channels import active_channels
from tiktok_research.config import week_of
from tiktok_research.db import connect
from tiktok_research.pipeline import database_path, estimate, secrets_from
from tiktok_research.report import report_weeks
from tiktok_research.web.common import Conn, Form, go, job_state, page, root_of

router = APIRouter(prefix="/chay")
STATUS = {
    "running": "Đang chạy", "done": "Hoàn tất", "failed": "Lỗi", "stopped": "Đã dừng",
    "interrupted": "Bị ngắt",
}


def missing_keys(request: Request) -> list[str]:
    return [k for k, v in secrets_from(root_of(request)).items() if not v]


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
        has_report=week in report_weeks(conn), running=state,
        plan=estimate(
            conn, request.app.state.settings, week, root_of(request) / "data/videos", now
        ),
    )


def work(app: FastAPI, job_id: int) -> None:
    runner = None
    try:
        runner = app.state.make_app()
        runner.weekly("web", job_id)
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


@router.post("")
def start(request: Request, conn: Conn, form: Form):
    if missing_keys(request) or not active_channels(conn):
        return go("/chay")
    try:
        job_id = jobs.start(conn, week_of(jobs.utcnow()), "web")
    except jobs.JobBusy:
        return go("/chay", "chay-ban")
    threading.Thread(target=work, args=(request.app, job_id), daemon=True).start()
    return go("/chay")


@router.post("/dung")
def stop(conn: Conn, form: Form):
    jobs.request_stop(conn)
    return go("/chay", "chay-dung")


@router.get("/trang-thai")
def status(conn: Conn):
    return {"job": job_state(conn)}

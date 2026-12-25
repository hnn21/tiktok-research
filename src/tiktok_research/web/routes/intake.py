from fastapi import APIRouter, HTTPException, Request

from tiktok_research import jobs
from tiktok_research.intake import MAX_LINKS, PERIODS, check_links, redo, save_links
from tiktok_research.pick import tracked
from tiktok_research.process import workable
from tiktok_research.web import auto
from tiktok_research.web.common import Conn, Form, go, missing_keys, page, root_of
from tiktok_research.web.routes.runs import launch

router = APIRouter(prefix="/nap")
MAX_FILE = 300 * 1024 * 1024


def per_video(request: Request) -> float:
    settings = request.app.state.settings
    return settings.data.usd_per_download + settings.gemini.video_cost()


def screen(request: Request, conn, status: int = 200, **extra):
    return page(
        request, conn, "intake.html", "intake", status, periods=PERIODS,
        per_video=per_video(request), max_links=MAX_LINKS,
        **{"links": "", "period": 7, "check": None, "error": "", **extra},
    )


def queue_screen(request: Request, conn, status: int = 200, error: str = ""):
    settings = request.app.state.settings
    waiting = conn.execute(
        "SELECT q.*, v.caption, v.id IS NOT NULL AS stored FROM queue q"
        " LEFT JOIN videos v ON v.id=q.video_id ORDER BY q.status='waiting' DESC, q.added_at DESC"
        " LIMIT 60"
    ).fetchall()
    return page(
        request, conn, "queue.html", "queue", status, waiting=waiting, auto_on=auto.is_on(conn),
        per_video=per_video(request), keys_ready=not missing_keys(request), error=error,
        ready=len(workable(conn, settings, root_of(request) / "data/videos", jobs.utcnow())),
    )


def read(form: dict[str, str]) -> tuple[str, int]:
    period = form.get("period", "")
    return form.get("links", ""), int(period) if period in map(str, PERIODS) else 0


@router.get("")
def show(request: Request, conn: Conn):
    return screen(request, conn)


@router.get("/hang-cho")
def show_queue(request: Request, conn: Conn):
    return queue_screen(request, conn)


@router.get("/do-lai")
def show_measure(request: Request, conn: Conn):
    again = len(tracked(conn, jobs.utcnow()))
    return page(
        request, conn, "measure.html", "measure", again=again,
        again_cost=again * request.app.state.settings.data.usd_per_lookup,
    )


@router.post("/kiem-tra")
def check(request: Request, conn: Conn, form: Form):
    links, period = read(form)
    try:
        result = check_links(conn, links)
    except ValueError as exc:
        return screen(request, conn, 422, links=links, period=period, error=str(exc))
    if not result.items and not result.bad:
        return screen(request, conn, 422, period=period, error="Dán ít nhất một link video")
    return screen(request, conn, links=links, period=period, check=result)


@router.post("")
def save(request: Request, conn: Conn, form: Form):
    links, period = read(form)
    try:
        result = check_links(conn, links)
    except ValueError as exc:
        return screen(request, conn, 422, links=links, period=period, error=str(exc))
    save_links(conn, result, period, jobs.utcnow())
    return go("/nap/hang-cho", "nap-luu")


@router.post("/tu-dong")
def toggle(conn: Conn, form: Form):
    on = form.get("on") == "1"
    auto.switch(conn, on)
    return go("/nap/hang-cho", "nap-bat" if on else "nap-tat")


def start(request: Request, conn, step: str, back: str):
    if missing_keys(request):
        return go(back, "thieu-khoa")
    return go(back, "" if launch(request.app, conn, (step,)) else "chay-ban")


@router.post("/xu-ly")
def run_queue(request: Request, conn: Conn, form: Form):
    return start(request, conn, "process", "/nap/hang-cho")


@router.post("/do-lai")
def measure_again(request: Request, conn: Conn, form: Form):
    return start(request, conn, "measure", "/nap/do-lai")


def queued_or_404(conn, video_id: str):
    row = conn.execute(
        "SELECT q.video_id, v.id FROM queue q LEFT JOIN videos v ON v.id=q.video_id"
        " WHERE q.video_id=?", (video_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404)
    return row


@router.post("/{video_id}/thu-lai")
def retry(conn: Conn, video_id: str, form: Form):
    queued_or_404(conn, video_id)
    redo(conn, video_id, jobs.utcnow())
    return go("/nap/hang-cho", "nap-lai")


@router.post("/{video_id}/file")
async def upload(request: Request, conn: Conn, video_id: str, form: Form):
    """Nhận file MP4 công ty có quyền dùng, cho video TikTok không cho tải."""
    if queued_or_404(conn, video_id)["id"] is None:
        raise HTTPException(404)
    file = (await request.form()).get("file")
    if file is None or isinstance(file, str) or (file.size or 0) > MAX_FILE:
        return queue_screen(request, conn, 422, error="Chọn file MP4 nhỏ hơn 300 MB")
    folder = root_of(request) / "data/videos"
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"{video_id}.part"
    try:
        with part.open("wb") as target:
            while chunk := await file.read(1 << 20):
                target.write(chunk)
        with part.open("rb") as saved:
            if saved.read(12)[4:8] != b"ftyp":
                return queue_screen(request, conn, 422, error="File này không phải MP4")
        part.replace(folder / f"{video_id}.mp4")
    finally:
        part.unlink(missing_ok=True)
    redo(conn, video_id, jobs.utcnow())
    return go("/nap/hang-cho", "nap-file")

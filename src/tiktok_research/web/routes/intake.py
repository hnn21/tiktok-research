from fastapi import APIRouter, HTTPException, Request

from tiktok_research import jobs
from tiktok_research.intake import check_links, redo, save_links
from tiktok_research.web.common import Conn, Form, go, root_of
from tiktok_research.web.routes.runs import JOBS, launch, screen, set_auto, situation

router = APIRouter(prefix="/nap")
MAX_FILE = 300 * 1024 * 1024


@router.post("/kiem-tra")
def check(request: Request, conn: Conn, form: Form):
    links = form.get("links", "")
    try:
        result = check_links(conn, links)
    except ValueError as exc:
        return screen(request, conn, 422, links=links, error=str(exc))
    if not (result.new or result.known or result.bad):
        return screen(request, conn, 422, error="Dán ít nhất một link video")
    return screen(request, conn, links=links, check=result)


@router.post("")
def save(request: Request, conn: Conn, form: Form):
    """Đưa video mới vào hàng chờ rồi bóc ngay; thiếu khóa hoặc đang bận thì video nằm chờ."""
    links = form.get("links", "")
    try:
        result = check_links(conn, links)
    except ValueError as exc:
        return screen(request, conn, 422, links=links, error=str(exc))
    save_links(conn, result, jobs.utcnow())
    if not situation(request, conn)["why"]["link"]:
        launch(request.app, conn, JOBS["link"], "link")
    return go("/chay", "nap-luu", "phan-link")


@router.post("/tu-dong")
def toggle(conn: Conn, form: Form):
    on = form.get("on") == "1"
    set_auto(conn, on)
    return go("/chay", "nap-bat" if on else "nap-tat")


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
    return go("/chay", "nap-lai", "dang-cho")


@router.post("/{video_id}/file")
async def upload(request: Request, conn: Conn, video_id: str, form: Form):
    """Nhận file MP4 công ty có quyền dùng, cho video TikTok không cho tải."""
    if queued_or_404(conn, video_id)["id"] is None:
        raise HTTPException(404)
    file = (await request.form()).get("file")
    if file is None or isinstance(file, str) or (file.size or 0) > MAX_FILE:
        return screen(request, conn, 422, file_error="Chọn file MP4 nhỏ hơn 300 MB")
    folder = root_of(request) / "data/videos"
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"{video_id}.part"
    try:
        with part.open("wb") as target:
            while chunk := await file.read(1 << 20):
                target.write(chunk)
        with part.open("rb") as saved:
            if saved.read(12)[4:8] != b"ftyp":
                return screen(request, conn, 422, file_error="File này không phải MP4")
        part.replace(folder / f"{video_id}.mp4")
    finally:
        part.unlink(missing_ok=True)
    redo(conn, video_id, jobs.utcnow())
    return go("/chay", "nap-file", "dang-cho")

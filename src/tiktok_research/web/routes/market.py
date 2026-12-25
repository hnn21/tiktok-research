from datetime import date, timedelta
from io import BytesIO

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from tiktok_research import ideas, jobs, market
from tiktok_research.experiments import add_from_idea, added_ideas, idea_key
from tiktok_research.intake import redo
from tiktok_research.report import build_workbook
from tiktok_research.schema import Hook
from tiktok_research.tracking import active_categories, competitors
from tiktok_research.web.common import Conn, Form, go, missing_keys, page, root_of
from tiktok_research.web.routes.runs import launch

router = APIRouter()
VIEWS = ("trending", "top", "doi-thu")
FILTERS = ("q", "nguon", "nhip", "kenh", "nhom", "hook", "muc", "qc", "xep", "gop", "k", "ngay")


def period(request: Request, conn) -> tuple[date, int, list[date]]:
    """Ngày số liệu và khoảng xem trên địa chỉ trang; giá trị lạ thì về mặc định."""
    days = market.measured_days(conn) or [jobs.utcnow().date()]
    try:
        at = date.fromisoformat(request.query_params.get("ngay", ""))
    except ValueError:
        at = days[0]
    return at, 30 if request.query_params.get("k") == "30" else 7, days


@router.get("/")
def home(request: Request, conn: Conn):
    if not conn.execute("SELECT 1 FROM videos LIMIT 1").fetchone():
        return page(
            request, conn, "welcome.html", "report", competitor_count=len(competitors(conn)),
            keys_ready=not missing_keys(request),
            startup=request.app.state.startup_messages,
        )
    at, k, days = period(request, conn)
    every, names = market.load(conn, at, k), active_categories(conn)
    chosen = request.query_params.get("nhom", "")
    chosen = chosen if chosen in names else ""
    videos = [v for v in every if not chosen or v["category"] == chosen]
    trending = market.ordered(
        [v for v in videos if v["trending"] and v["sources"] != ["DHC"]], "per_day")
    since = (at - timedelta(days=k)).isoformat()
    top = [v for v in videos if v["rank"] and v["rank_day"] > since]
    top.sort(key=lambda v: (v["gain"] is None, -(v["gain"] or 0), v["rank"]))
    rivals = market.competitor_table(conn, videos)
    others = [v for v in videos if v["sources"] != ["DHC"]]
    hooks, view = market.hook_table(others), request.query_params.get("xem", "")
    return page(
        request, conn, "report.html", "report", at=at, k=k, days=days, chosen=chosen,
        view=view if view in VIEWS else "", hooks=hooks,
        points=market.key_points(trending, rivals, hooks, k), total_now=market.totals(others),
        watch=(trending or [v for v in others if v["gain"]])[:5],
        counts=[(n, sum(v["category"] == n for v in every)) for n in names], total=len(every),
        unsorted=sum(v["category"] == market.UNSORTED for v in every),
        trending=trending, top=top, rivals=rivals,
        leaders=sorted(rivals, key=lambda r: -(r["gain"] or 0))[:6],
        scripts=[s for s in ideas.latest_scripts(conn) if not chosen or s["category"] == chosen],
    )


def matching(request: Request, conn) -> tuple[dict, list[dict], int]:
    at, k, _ = period(request, conn)
    f = {name: request.query_params.get(name, "") for name in FILTERS}
    f |= {"k": str(k), "ngay": at.isoformat()}
    return f, market.search(market.load(conn, at, k), f), k


@router.get("/tra-cuu")
def search(request: Request, conn: Conn):
    f, videos, k = matching(request, conn)
    at, _, days = period(request, conn)
    everything = market.load(conn, at, k)
    return page(
        request, conn, "search.html", "search", f=f, videos=videos, k=k, at=at, days=days,
        total=market.totals(videos), channels=sorted({v["channel"] for v in everything}),
        categories=[*active_categories(conn), "Khác", market.UNSORTED], hooks=Hook.__args__,
        sources=market.SOURCES, paces=market.PACES, sorts=market.SORTS, groups=market.GROUPS,
        rows=market.group(videos, f["gop"]) if f["gop"] in market.GROUPS else None,
    )


@router.get("/tra-cuu/excel")
def excel(request: Request, conn: Conn):
    f, videos, k = matching(request, conn)
    buffer = BytesIO()
    build_workbook(videos, k).save(buffer)
    return Response(
        buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="video-tiktok-{f["ngay"]}.xlsx"'},
    )


def video_or_404(conn, video_id: str) -> dict:
    for video in market.load(conn, hidden=True):
        if video["id"] == video_id:
            return video
    raise HTTPException(404)


@router.get("/video/{video_id}")
def video(request: Request, conn: Conn, video_id: str):
    v = video_or_404(conn, video_id)
    g = request.app.state.settings.gemini
    versions = conn.execute(
        "SELECT COUNT(*) FROM analysis_history WHERE video_id=?", (video_id,)
    ).fetchone()[0]
    return page(
        request, conn, "video.html", "search", v=v, versions=versions,
        peak=max(h["per_day"] for h in v["history"]) or 1,
        cost=g.video_cost(v["duration"]) + request.app.state.settings.data.usd_per_download,
    )


@router.post("/video/{video_id}/boc")
def analyse_video(conn: Conn, video_id: str, form: Form):
    video_or_404(conn, video_id)
    redo(conn, video_id, jobs.utcnow())
    return go(f"/video/{video_id}", "nap-lai")


@router.get("/kich-ban")
def scripts(request: Request, conn: Conn):
    every, added = ideas.all_scripts(conn), added_ideas(conn)
    newest = every[0]["created_at"] if every else ""
    return page(
        request, conn, "scripts.html", "scripts",
        latest=[s for s in every if s["created_at"] == newest],
        older=[s for s in every if s["created_at"] != newest],
        tried={s["id"]: added.get(idea_key(f"kb-{s['id']}", as_idea(s))) for s in every},
        titles={v["id"]: v["title"] for v in market.load(conn, hidden=True)},
        script_cost=ideas.cost(request.app.state.settings), sources=len(ideas.sources(conn)),
        can_write=ideas.is_new(conn),
    )


@router.post("/kich-ban")
def write_scripts(request: Request, conn: Conn, form: Form):
    if missing_keys(request):
        return go("/kich-ban", "thieu-khoa")
    return go("/kich-ban", "" if launch(request.app, conn, ("ideas",)) else "chay-ban")


def script_or_404(conn, script_id: int) -> dict:
    script = ideas.get_script(conn, script_id)
    if script is None:
        raise HTTPException(404)
    return script


def as_idea(script: dict) -> dict:
    return {
        "title": script["title"], "hook": script["scenes"][0]["speech"] or script["title"],
        "scene": "\n".join(f"{s['role']}: {s['shot']}" for s in script["scenes"]),
        "message": script["why"], "cta": script["cta"],
        "reference_video_ids": script["reference_video_ids"],
    }


@router.get("/kich-ban/{script_id}")
def show_script(request: Request, conn: Conn, script_id: int):
    script = script_or_404(conn, script_id)
    key = idea_key(f"kb-{script_id}", as_idea(script))
    return page(
        request, conn, "script.html", "scripts", s=script,
        titles={v["id"]: v["title"] for v in market.load(conn, hidden=True)},
        experiment_id=added_ideas(conn).get(key),
    )


@router.post("/kich-ban/{script_id}/thu-nghiem")
def add_script(conn: Conn, script_id: int, form: Form):
    urls = dict(conn.execute("SELECT id, url FROM videos").fetchall())
    add_from_idea(conn, f"kb-{script_id}", as_idea(script_or_404(conn, script_id)), urls)
    return go(f"/kich-ban/{script_id}", "tn-them")

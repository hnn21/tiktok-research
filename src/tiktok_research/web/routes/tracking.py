import re

from fastapi import APIRouter, HTTPException, Request

from tiktok_research import market
from tiktok_research.pipeline import secrets_from
from tiktok_research.sources import SOURCES, choose, with_source
from tiktok_research.tracking import categories, competitors, save_categories, save_competitors
from tiktok_research.validation import FormError
from tiktok_research.web.common import Conn, Form, go, page, root_of

router = APIRouter(prefix="/theo-doi")


def screen(request: Request, conn, status: int = 200, rows=None, errors=None):
    saved = competitors(conn)
    return page(
        request, conn, "tracking.html", "tracking", status, errors=errors or {},
        rows=[*(rows if rows is not None else saved), ("", "")], competitor_count=len(saved),
    )


def category_screen(request: Request, conn, status: int = 200, errors=None, new: str = ""):
    videos = market.load(conn, hidden=True)
    return page(
        request, conn, "categories.html", "categories", status, errors=errors or {}, new=new,
        categories=[
            c | {"videos": sum(v["category"] == c["name"] for v in videos)}
            for c in categories(conn)
        ],
    )


@router.get("")
def show(request: Request, conn: Conn):
    return screen(request, conn)


@router.post("")
def save(request: Request, conn: Conn, form: Form):
    numbers = sorted({int(m[1]) for k in form if (m := re.fullmatch(r"(?:name|link)-(\d{1,4})", k))})
    rows = [(form.get(f"name-{i}", ""), form.get(f"link-{i}", "")) for i in numbers]
    try:
        save_competitors(conn, rows)
    except FormError as exc:
        return screen(request, conn, 422, rows, exc.errors)
    return go("/theo-doi", "dt-luu")


@router.get("/category")
def show_categories(request: Request, conn: Conn):
    return category_screen(request, conn)


@router.get("/nguon")
def show_source(request: Request, conn: Conn):
    settings, keys = request.app.state.settings, secrets_from(root_of(request))
    return page(request, conn, "source.html", "source", sources=[
        {
            "id": name, "label": s.label, "key": s.key, "ready": bool(keys[s.key]),
            "chosen": name == settings.source, "cap": s.monthly_cap_usd,
            "channel": s.results_per_channel * 4.3 * s.usd_per_result,
            "lookup": s.usd_per_lookup, "download": s.usd_per_download,
        }
        for name in SOURCES for s in [getattr(settings, name)]
    ])


@router.post("/nguon")
def save_source(request: Request, conn: Conn, form: Form):
    name, state = form.get("source", ""), request.app.state
    if name not in SOURCES:
        raise HTTPException(404)
    if not secrets_from(root_of(request))[getattr(state.settings, name).key]:
        return go("/theo-doi/nguon", "nguon-khoa")
    choose(conn, name)
    state.settings = with_source(conn, state.settings)
    return go("/theo-doi/nguon", "nguon-luu")


@router.post("/category")
def save_category(request: Request, conn: Conn, form: Form):
    chosen = {int(m[1]) for k in form if (m := re.fullmatch(r"cat-(\d{1,9})", k))}
    try:
        save_categories(conn, chosen, form.get("new", ""))
    except FormError as exc:
        return category_screen(request, conn, 422, exc.errors, form.get("new", ""))
    return go("/theo-doi/category", "cat-luu")

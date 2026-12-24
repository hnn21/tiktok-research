from fastapi import APIRouter, HTTPException, Request

from tiktok_research.experiments import (
    STATUSES, delete_experiment, get_experiment, list_experiments, save_experiment,
)
from tiktok_research.report import report_weeks
from tiktok_research.validation import FormError
from tiktok_research.web.common import Conn, Form, go, page

router = APIRouter(prefix="/thu-nghiem")
FIELDS = (
    "name", "hook", "scene", "message", "cta", "note", "status", "posted_on", "video_url",
    "measured_on", "views", "clicks", "orders",
)


def item_or_404(conn, item_id: int) -> dict:
    item = get_experiment(conn, item_id)
    if item is None:
        raise HTTPException(404)
    return item


def form_page(request, conn, item: dict | None, status=200, form=None, errors=None):
    source = item or {"status": STATUSES[0]}
    values = {f: "" if source.get(f) is None else str(source[f]) for f in FIELDS}
    values["legal_ok"] = bool(source.get("legal_ok_on"))
    if form is not None:
        values = {f: form.get(f, "") for f in FIELDS} | {"legal_ok": "legal_ok" in form}
    return page(
        request, conn, "experiment_form.html", "experiments", status, item=item, values=values,
        errors=errors or {}, statuses=STATUSES,
    )


@router.get("")
def show(request: Request, conn: Conn, trang_thai: str = ""):
    chosen = trang_thai if trang_thai in STATUSES else ""
    weeks = report_weeks(conn)
    return page(
        request, conn, "experiments.html", "experiments", statuses=STATUSES, chosen=chosen,
        rows=list_experiments(conn, chosen), latest=weeks[0] if weeks else "",
    )


@router.get("/moi")
def new(request: Request, conn: Conn):
    return form_page(request, conn, None)


@router.post("/moi")
def create(request: Request, conn: Conn, form: Form):
    try:
        save_experiment(conn, form)
    except FormError as exc:
        return form_page(request, conn, None, 422, form, exc.errors)
    return go("/thu-nghiem", "tn-luu")


@router.get("/{item_id}")
def edit(request: Request, conn: Conn, item_id: int):
    return form_page(request, conn, item_or_404(conn, item_id))


@router.post("/{item_id}")
def save(request: Request, conn: Conn, item_id: int, form: Form):
    item = item_or_404(conn, item_id)
    try:
        save_experiment(conn, form, item_id)
    except FormError as exc:
        return form_page(request, conn, item, 422, form, exc.errors)
    return go("/thu-nghiem", "tn-luu")


@router.post("/{item_id}/xoa")
def delete(conn: Conn, item_id: int, form: Form):
    item_or_404(conn, item_id)
    delete_experiment(conn, item_id)
    return go("/thu-nghiem", "tn-xoa")

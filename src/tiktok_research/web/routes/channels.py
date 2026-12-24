from fastapi import APIRouter, HTTPException, Request

from tiktok_research.channels import (
    GROUPS, active_channels, add_channel, list_channels, set_active, update_channel,
)
from tiktok_research.validation import FormError
from tiktok_research.web.common import Conn, Form, go, page

router = APIRouter(prefix="/kenh")
EMPTY = {"username": "", "group": "", "product": "", "per_scan": ""}


def monthly_scan_cost(request: Request, conn) -> float:
    a = request.app.state.settings.apify
    results = sum(c.limit or a.results_per_channel for c in active_channels(conn))
    return results * 4.3 * a.usd_per_result


def listing(request: Request, conn, status: int = 200, values=EMPTY, errors=None):
    rows = list_channels(conn)
    products = sorted({r["product"] for r in rows} | {"Tẩy trang", "Dưỡng môi"})
    return page(
        request, conn, "channels.html", "channels", status, rows=rows, groups=GROUPS,
        active_count=sum(r["active"] for r in rows), values={**EMPTY, **values},
        errors=errors or {}, monthly=monthly_scan_cost(request, conn), products=products,
        default_limit=request.app.state.settings.apify.results_per_channel,
    )


def row_or_404(conn, username: str):
    row = conn.execute("SELECT * FROM channels WHERE username=?", (username,)).fetchone()
    if row is None:
        raise HTTPException(404)
    return row


@router.get("")
def show(request: Request, conn: Conn):
    return listing(request, conn)


@router.post("")
def add(request: Request, conn: Conn, form: Form):
    try:
        add_channel(conn, *(form.get(k, "") for k in EMPTY))
    except FormError as exc:
        return listing(request, conn, 422, form, exc.errors)
    return go("/kenh", "kenh-them")


def edit_page(request: Request, conn, row, status=200, values=None, errors=None):
    saved = {
        "username": row["username"], "group": row["grp"], "product": row["product"],
        "per_scan": str(row["per_scan"] or ""),
    }
    return page(
        request, conn, "channel_edit.html", "channels", status, row=row, groups=GROUPS,
        values={**saved, **(values or {})}, errors=errors or {},
        products=["Tẩy trang", "Dưỡng môi"],
        default_limit=request.app.state.settings.apify.results_per_channel,
    )


@router.get("/{username}")
def edit(request: Request, conn: Conn, username: str):
    return edit_page(request, conn, row_or_404(conn, username))


@router.post("/{username}")
def save(request: Request, conn: Conn, username: str, form: Form):
    row = row_or_404(conn, username)
    try:
        update_channel(
            conn, username, *(form.get(k, "") for k in ("group", "product", "per_scan"))
        )
    except FormError as exc:
        return edit_page(request, conn, row, 422, form, exc.errors)
    return go("/kenh", "kenh-luu")


@router.post("/{username}/trang-thai")
def toggle(conn: Conn, username: str, form: Form):
    row_or_404(conn, username)
    active = form.get("active") == "1"
    set_active(conn, username, active)
    return go("/kenh", "kenh-mo" if active else "kenh-dung")

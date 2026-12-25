"""Danh sách đối thủ (/theo-doi) và kênh DHC (/kenh): cùng một bảng, bật tắt quét từng kênh."""

import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from tiktok_research.channels import active_channels, set_active, update_channel
from tiktok_research.tracking import channel_list, save_list
from tiktok_research.validation import FormError
from tiktok_research.web.common import Conn, Form, go, page

router = APIRouter()
MANY = 15


def home(own: bool) -> str:
    return "/kenh" if own else "/theo-doi"


def screen(request: Request, conn, own: bool, status: int = 200, rows=None, errors=None):
    saved, data = channel_list(conn, own), request.app.state.settings.data
    active = active_channels(conn)
    if rows is None:
        rows = [(c["name"], c["link"], c["active"]) for c in saved]
    return page(
        request, conn, "channels.html", "channels" if own else "tracking", status, own=own,
        action=home(own), rows=[*rows, ("", "", True)], errors=errors or {},
        saved={c["link"]: c for c in saved}, crowded=len(active) > MANY, active_count=len(active),
        monthly=sum(c.limit or data.results_per_channel for c in active)
        * 4.3 * data.usd_per_result,
    )


def save(request: Request, conn, form: dict[str, str], own: bool):
    numbers = sorted({int(m[1]) for k in form if (m := re.fullmatch(r"(?:name|link)-(\d{1,4})", k))})
    rows = [
        (form.get(f"name-{i}", ""), form.get(f"link-{i}", ""), f"on-{i}" in form) for i in numbers
    ]
    try:
        save_list(conn, rows, own, form.get("known", "").split(","))
    except FormError as exc:
        return screen(request, conn, own, 422, rows, exc.errors)
    return go(home(own), "kenh-luu")


@router.get("/theo-doi")
def competitors(request: Request, conn: Conn):
    return screen(request, conn, own=False)


@router.post("/theo-doi")
def save_competitors(request: Request, conn: Conn, form: Form):
    return save(request, conn, form, own=False)


@router.get("/kenh")
def dhc(request: Request, conn: Conn):
    return screen(request, conn, own=True)


@router.post("/kenh")
def save_dhc(request: Request, conn: Conn, form: Form):
    return save(request, conn, form, own=True)


def row_or_404(conn, username: str):
    row = conn.execute("SELECT * FROM channels WHERE username=?", (username,)).fetchone()
    if row is None:
        raise HTTPException(404)
    return row


def edit_page(request: Request, conn, row, status: int = 200, typed=None, errors=None):
    own = row["grp"] == "dhc"
    return page(
        request, conn, "channel_edit.html", "channels" if own else "tracking", status, row=row,
        back=home(own), errors=errors or {},
        values={"per_scan": str(row["per_scan"] or "") if typed is None else typed},
        default_limit=request.app.state.settings.data.results_per_channel,
    )


@router.get("/kenh/{username}")
def edit(request: Request, conn: Conn, username: str):
    return edit_page(request, conn, row_or_404(conn, username))


@router.post("/kenh/{username}")
def save_limit(request: Request, conn: Conn, username: str, form: Form):
    row, typed = row_or_404(conn, username), form.get("per_scan", "")
    try:
        update_channel(conn, username, row["grp"], row["product"], typed)
    except FormError as exc:
        return edit_page(request, conn, row, 422, typed, exc.errors)
    return go(home(row["grp"] == "dhc"), "kenh-luu")


@router.post("/kenh/{username}/trang-thai")
def toggle(conn: Conn, username: str, form: Form):
    """Công tắc trên từng dòng, lưu ngay khi bấm."""
    row_or_404(conn, username)
    set_active(conn, username, form.get("active") == "1")
    return Response(status_code=204)

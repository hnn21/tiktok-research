from io import BytesIO

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from tiktok_research.channels import active_channels
from tiktok_research.experiments import add_from_idea, added_ideas, idea_key, list_experiments
from tiktok_research.pipeline import secrets_from
from tiktok_research.report import (
    build_workbook, load_report, render_html, report_weeks, trend_rows,
)
from tiktok_research.web.common import Conn, Form, go, page, root_of

router = APIRouter()


def report_or_404(conn, week: str) -> dict:
    data = load_report(conn, week)
    if data is None:
        raise HTTPException(404)
    return data


@router.get("/")
def home(request: Request, conn: Conn):
    weeks = report_weeks(conn)
    if weeks:
        return go(f"/bao-cao/{weeks[0]}")
    return page(
        request, conn, "welcome.html", "report", channel_count=len(active_channels(conn)),
        keys_ready=all(secrets_from(root_of(request)).values()),
        startup=request.app.state.startup_messages,
    )


@router.get("/bao-cao")
def choose(tuan: str = ""):
    return go(f"/bao-cao/{tuan}" if tuan else "/")


@router.get("/bao-cao/{week}", response_class=HTMLResponse)
def show(request: Request, conn: Conn, week: str, kenh: str = ""):
    data = report_or_404(conn, week)
    names = sorted({v["username"] for v in data["outliers"]})
    if kenh in names:
        data["outliers"] = [v for v in data["outliers"] if v["username"] == kenh]
    added = added_ideas(conn)
    for idea in (data["brief"] or {}).get("ideas", []):
        idea["key"] = idea_key(week, idea)
        idea["experiment_id"] = added.get(idea["key"])
    return page(
        request, conn, "report_page.html", "report", web=True, weeks=report_weeks(conn),
        channel_names=names, chosen=kenh if kenh in names else "", **data,
    )


@router.post("/bao-cao/{week}/thu-nghiem")
def add_idea(conn: Conn, week: str, form: Form):
    data = report_or_404(conn, week)
    for idea in (data["brief"] or {}).get("ideas", []):
        if idea_key(week, idea) == form.get("key"):
            add_from_idea(conn, week, idea, data["urls"])
            return go(f"/bao-cao/{week}", "tn-them", f"y-{form['key']}")
    raise HTTPException(404)


@router.get("/bao-cao/{week}/html")
def download_html(conn: Conn, week: str):
    return Response(
        render_html(report_or_404(conn, week)), media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="tiktok-{week}.html"'},
    )


@router.get("/bao-cao/{week}/excel")
def download_excel(request: Request, conn: Conn, week: str):
    data, buffer = report_or_404(conn, week), BytesIO()
    trends = trend_rows(root_of(request) / "reports")
    build_workbook(data, list_experiments(conn), trends).save(buffer)
    return Response(
        buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="tiktok-{week}.xlsx"'},
    )

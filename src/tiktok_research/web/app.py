from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from tiktok_research import jobs
from tiktok_research.config import load_settings
from tiktok_research.db import connect
from tiktok_research.pipeline import App, database_path, prepare
from tiktok_research.sources import with_source
from tiktok_research.web.common import HOSTS, env
from tiktok_research.web.routes import channels, experiments, intake, market, runs, tracking

APP_ID = "tiktok-research"
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self';"
        " img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}


def create_app(root: Path, make_app: Callable[[], App] | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.root = root
    app.state.settings = load_settings(root / "config/settings.toml")
    app.state.make_app = make_app or (lambda: App(root, jobs.utcnow()))
    conn = connect(database_path(root))
    try:
        app.state.startup_messages = prepare(root, conn)
        app.state.settings = with_source(conn, app.state.settings)
    finally:
        conn.close()

    @app.middleware("http")
    async def protect(request: Request, call_next):
        # Chặn tên miền lạ trỏ về 127.0.0.1 để đọc dữ liệu trên máy.
        host = request.headers.get("host", "").rsplit(":", 1)[0]
        if host not in HOSTS:
            return PlainTextResponse("Địa chỉ không hợp lệ", 400)
        response = await call_next(request)
        response.headers.update(HEADERS)
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def error_page(status: int, text: str) -> HTMLResponse:
        return HTMLResponse(env.get_template("error.html").render(text=text), status)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        text = "Không tìm thấy trang này" if exc.status_code == 404 else str(exc.detail)
        return error_page(exc.status_code, text)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, __: RequestValidationError):
        return error_page(404, "Không tìm thấy trang này")

    @app.get("/suc-khoe")
    def health() -> dict[str, str]:
        return {"app": APP_ID}

    app.mount("/static", StaticFiles(packages=[("tiktok_research.web", "static")]))
    for module in (market, tracking, intake, channels, runs, experiments):
        app.include_router(module.router)
    return app

import re
import threading
import time
from html import unescape
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.helpers import FakeGemini
from tests.test_analyze import GOOD
from tests.test_brief import BRIEF
from tests.test_cli import make_app
from tiktok_research import jobs
from tiktok_research.channels import set_active
from tiktok_research.db import connect
from tiktok_research.experiments import list_experiments
from tiktok_research.report import load_report, save_report
from tiktok_research.web import server
from tiktok_research.web.app import create_app

WEEK = "/bao-cao/2027-W02"


class Site:
    def __init__(self, root, make=None):
        self.root = root
        self.client = TestClient(create_app(root, make), base_url="http://127.0.0.1:8000")

    def get(self, path, status=200):
        response = self.client.get(path)
        assert response.status_code == status, response.text
        return unescape(response.text)

    def post(self, path, expect=200, **data):
        page = self.get("/kenh")
        data["csrf"] = re.search(r'name="csrf" value="([^"]+)"', page)[1]
        response = self.client.post(path, data=data, headers={"Origin": "http://127.0.0.1:8000"})
        assert response.status_code == expect, response.text
        return unescape(response.text)

    @property
    def db(self):
        return connect(self.root / "data/research.db")


@pytest.fixture
def site(tmp_path):
    make_app(tmp_path)  # tạo cấu hình
    return Site(tmp_path)


@pytest.fixture
def reported(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    app.conn.close()
    return Site(tmp_path)


def test_first_visit_guides_the_user(site, monkeypatch):
    for key in ("APIFY_TOKEN", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    page = site.get("/")
    assert "Chưa có báo cáo nào" in page and "Đang theo dõi 2 kênh" in page
    assert "thiếu khóa dịch vụ" in site.get("/chay")


def test_foreign_sites_cannot_read_or_command(site):
    c = site.client
    assert c.get("/kenh", headers={"Host": "evil.test"}).status_code == 400
    assert c.post("/kenh", data={"username": "abc"}).status_code == 403
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/kenh").text)[1]
    for origin in ("http://evil.test", "null", "http://127.0.0.1:9999"):
        assert c.post("/chay", data={"csrf": token}, headers={"Origin": origin}).status_code == 403
    assert "default-src 'none'" in c.get("/kenh").headers["content-security-policy"]


def test_channel_form_keeps_input_and_shows_errors(site):
    page = site.post("/kenh", 422, username="@moi.kenh", group="", product="Son", per_scan="abc")
    assert 'value="@moi.kenh"' in page and 'value="abc"' in page
    assert "Chọn một nhóm" in page and 'id="loi-per_scan"' in page
    page = site.post("/kenh", username="@moi.kenh", group="creator", product="Son", per_scan="")
    assert "Đã thêm kênh" in page
    page = site.post("/kenh", 422, username="https://www.tiktok.com/@MOI.kenh", group="brand",
                     product="x")
    assert "đã có trong danh sách" in page


def test_report_is_a_snapshot(reported):
    before = reported.get(WEEK)
    assert "gấp 9,0 lần" in before and "@own" in before
    conn = reported.db
    set_active(conn, "a", False)
    set_active(conn, "own", False)
    body = re.compile(r"<article.*</article>", re.S)
    assert body.search(reported.get(WEEK))[0] == body.search(before)[0]


def test_text_from_tiktok_cannot_become_code(reported):
    conn = reported.db
    data = load_report(conn, "2027-W02")
    data["brief"]["highlights"][0] = "<script>alert(1)</script>"
    save_report(conn, data)
    assert "<script>alert" not in reported.client.get(WEEK).text


def test_idea_becomes_one_experiment_and_result_is_saved(reported):
    key = re.search(r'name="key" value="(\w+)"', reported.get(WEEK))[1]
    page = reported.post(f"{WEEK}/thu-nghiem", key=key)
    reported.post(f"{WEEK}/thu-nghiem", key=key)
    assert "Xem thử nghiệm" in page
    items = list_experiments(reported.db)
    assert len(items) == 1
    path = f"/thu-nghiem/{items[0]['id']}"
    page = reported.post(path, 422, name="Giữ tên", status="Đã đo", views="nhiều")
    assert 'value="Giữ tên"' in page and 'value="nhiều"' in page
    page = reported.post(path, name="Một", status="Đã đo", views="1000", clicks="50", orders="5")
    assert "5,00%" in page and "Chưa có xác nhận pháp lý" in page
    assert "Một" in reported.get("/thu-nghiem?trang_thai=Đã đo")
    assert "Không có thử nghiệm" in reported.get("/thu-nghiem?trang_thai=Bỏ")
    book = load_workbook(BytesIO(reported.client.get(f"{WEEK}/excel").content))
    assert book["Thử nghiệm"]["G2"].value == 1000
    assert "Đã xóa" in reported.post(f"{path}/xoa")
    reported.get(path, 404)


def test_downloads_and_unknown_pages(reported):
    html = reported.client.get(f"{WEEK}/html")
    assert "attachment" in html.headers["content-disposition"]
    assert "csrf" not in html.text
    reported.get("/bao-cao/2020-W01", 404)
    reported.get("/thu-nghiem/khong-co", 404)


def wait_until(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("quá thời gian chờ")


def test_run_from_browser_shows_progress_and_blocks_second_run(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    (tmp_path / ".env").write_text("APIFY_TOKEN=a\nGEMINI_API_KEY=b\n", encoding="utf-8")
    started, release, made = threading.Event(), threading.Event(), []

    class SlowGemini(FakeGemini):
        def generate(self, *args):
            started.set()
            assert release.wait(10)
            return super().generate(*args)

    def make():
        made.append(1)
        app.gemini = SlowGemini(GOOD, GOOD, BRIEF)
        return app

    # App thật dùng giờ hiện tại; dữ liệu mẫu nằm ở tháng 1/2027.
    monkeypatch.setattr("tiktok_research.web.routes.runs.week_of", lambda _: "2027-W02")
    site = Site(tmp_path, make)
    assert "Chạy và tính phí" in site.get("/chay")
    site.post("/chay")
    assert started.wait(10)
    assert "Phân tích 0/2" in site.get("/chay")
    assert "Phân tích 0/2" in site.get("/thu-nghiem")
    assert site.client.get("/chay/trang-thai").json()["job"]["step"] == "analyze"
    assert "Đang có một lượt quét khác" in site.post("/chay")
    assert len(made) == 1
    release.set()
    wait_until(lambda: jobs.current(site.db) is None)
    assert jobs.recent(site.db)[0]["status"] == "done"
    assert "Báo cáo tuần 2027-W02" in site.get("/")


def test_crash_before_start_releases_the_lock(tmp_path):
    make_app(tmp_path)
    (tmp_path / ".env").write_text("APIFY_TOKEN=a\nGEMINI_API_KEY=b\n", encoding="utf-8")

    def broken():
        raise OSError("hỏng cấu hình")

    site = Site(tmp_path, broken)
    site.post("/chay")
    wait_until(lambda: jobs.current(site.db) is None)
    assert jobs.recent(site.db)[0]["status"] == "failed"


def test_server_does_not_take_over_a_used_port(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "is_busy", lambda _: True)
    monkeypatch.setattr(server, "is_ours", lambda _: False)
    with pytest.raises(RuntimeError, match="phần mềm khác"):
        server.serve(tmp_path)
    opened = []
    monkeypatch.setattr(server, "is_ours", lambda _: True)
    monkeypatch.setattr(server.webbrowser, "open", opened.append)
    assert server.serve(tmp_path) == 0
    assert opened == ["http://127.0.0.1:8000"]



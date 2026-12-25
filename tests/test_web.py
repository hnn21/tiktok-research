import re
import threading
import time
from html import unescape
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.helpers import GOOD, FakeGemini, link
from tests.test_cli import WEEK_SCRIPTS, make_app
from tiktok_research import jobs
from tiktok_research.db import connect
from tiktok_research.experiments import list_experiments
from tiktok_research.intake import enqueue
from tiktok_research.pipeline import App
from tiktok_research.tikhub import TikHubGateway
from tiktok_research.web import auto, server
from tiktok_research.web.app import create_app

TABS = {  # màn hình -> (tab chính, mục con) đang được đánh dấu
    "/kich-ban": ("Kịch bản DHC", "Kịch bản đề xuất"), "/thu-nghiem": ("Kịch bản DHC", "Quay thử"),
    "/chay": ("Lấy dữ liệu", "Quét kênh"), "/nap": ("Lấy dữ liệu", "Dán link TOP ngành"),
    "/nap/do-lai": ("Lấy dữ liệu", "Đo lại view"), "/nap/hang-cho": ("Lấy dữ liệu", "Hàng chờ"),
    "/theo-doi": ("Thiết lập", "Đối thủ"), "/kenh": ("Thiết lập", "Kênh DHC và cách quét"),
    "/theo-doi/category": ("Thiết lập", "Category"),
    "/theo-doi/nguon": ("Thiết lập", "Nguồn và lưu trữ"),
}
A, B = "7700000000000000001", "7700000000000000002"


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


def test_foreign_sites_cannot_read_or_command(site):
    c = site.client
    assert c.get("/kenh", headers={"Host": "evil.test"}).status_code == 400
    assert c.post("/kenh", data={"username": "abc"}).status_code == 403
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/kenh").text)[1]
    for origin in ("http://evil.test", "null", "http://127.0.0.1:9999"):
        assert c.post("/chay", data={"csrf": token}, headers={"Origin": origin}).status_code == 403
    assert "default-src 'none'" in c.get("/kenh").headers["content-security-policy"]


def test_channel_form_keeps_input_and_shows_errors(site):
    page = site.post("/kenh", 422, username="@moi.kenh", group="dhc", product="Son", per_scan="abc")
    assert 'value="@moi.kenh"' in page and 'value="abc"' in page
    assert 'id="loi-per_scan"' in page
    page = site.post("/kenh", username="@moi.kenh", group="creator", product="Son", per_scan="")
    assert "Đã thêm kênh" in page
    assert "Chọn một nhóm" in site.post("/kenh/moi.kenh", 422, group="", product="", per_scan="")
    page = site.post("/kenh", 422, username="https://www.tiktok.com/@MOI.kenh", group="brand",
                     product="x")
    assert "đã có trong danh sách" in page


def wait_until(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("quá thời gian chờ")


def test_run_from_browser_shows_progress_and_blocks_second_run(tmp_path):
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
        app.gemini = SlowGemini(GOOD, GOOD, GOOD, WEEK_SCRIPTS)
        return app

    site = Site(tmp_path, make)
    assert "Chạy và tính phí" in site.get("/chay")
    site.post("/chay")
    assert started.wait(10)
    assert "Tải và bóc kịch bản 0/3" in site.get("/chay")
    assert "Tải và bóc kịch bản 0/3" in site.get("/thu-nghiem")
    assert site.client.get("/chay/trang-thai").json()["job"]["step"] == "process"
    assert "Đang có một lượt quét khác" in site.post("/chay")
    assert len(made) == 1
    release.set()
    wait_until(lambda: jobs.current(site.db) is None)
    assert jobs.recent(site.db)[0]["status"] == "done"
    assert "Cặn trang điểm còn sót" in site.get("/")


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


def with_keys(root):
    (root / ".env").write_text("APIFY_TOKEN=a\nGEMINI_API_KEY=b\n", encoding="utf-8")


def test_first_visit_guides_the_user(site, monkeypatch):
    for key in ("APIFY_TOKEN", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    page = site.get("/")
    assert "Chưa có video nào" in page and "Đang theo dõi 1 đối thủ" in page
    assert "thiếu khóa dịch vụ" in site.get("/chay")
    for path in ("/tra-cuu", "/tra-cuu/excel", *TABS):
        assert site.client.get(path).status_code == 200


def test_report_shows_each_video_and_filters(reported):
    page = reported.get("/")
    assert "1 video đang trending" in page and 'href="/video/1"' in page
    assert "hook → demo → CTA" in page and "Hỏi về cặn" in page
    assert "Chưa có video nào đạt mức trending" in reported.get("/?nhom=Dầu gội")
    assert "1/7 video có cờ quảng cáo" in reported.get("/?xem=doi-thu")
    assert "hook → demo → CTA" in reported.get("/?xem=trending")
    assert "Chưa có link TOP nào" in reported.get("/?xem=top")
    assert "Điểm chính" in reported.get("/?xem=linh-tinh")
    assert "2 video, tổng" in reported.get("/tra-cuu?nguon=Đối thủ&nhom=Tẩy trang")
    assert "Kiểu hook" in reported.get("/tra-cuu?gop=hook")
    assert reported.client.get("/?ngay=linh-tinh&k=abc&nhom=<x>").status_code == 200
    detail = reported.get("/video/1")
    assert "Cách dựng kịch bản" in detail and "Phân tích lại" in detail
    assert "Bóc kịch bản video này?" in reported.get("/video/2")
    for path in ("/video/khong-co", "/kich-ban/999", "/khong-co"):
        reported.get(path, 404)


def test_text_from_tiktok_cannot_become_code(reported):
    assert '=HYPERLINK("x")&lt;script&gt;' in reported.client.get("/video/1").text.replace("&#34;", '"')
    for path in ("/", "/tra-cuu", "/video/1"):
        assert "<script>" not in reported.client.get(path).text


def test_excel_has_only_filtered_videos(reported):
    book = load_workbook(BytesIO(
        reported.client.get("/tra-cuu/excel?nguon=Đối thủ&nhom=Tẩy trang").content))
    rows = {r[0].value: r for r in book["Video"].iter_rows(min_row=2)}
    assert set(rows) == {"1", "7"}
    assert (rows["1"][-1].data_type, rows["1"][-1].value) == ("s", '=HYPERLINK("x")<script>')
    assert book["Kịch bản"].max_row == 7


def test_script_becomes_one_experiment_and_result_is_saved(reported):
    script_id = reported.db.execute("SELECT id FROM scripts").fetchone()[0]
    assert "Hỏi về cặn" in reported.get("/kich-ban")
    page = reported.post(f"/kich-ban/{script_id}/thu-nghiem")
    reported.post(f"/kich-ban/{script_id}/thu-nghiem")
    assert "Xem kết quả quay thử" in page
    items = list_experiments(reported.db)
    assert [i["name"] for i in items] == ["Hỏi về cặn"] and len(items[0]["reference_urls"]) == 2
    path = f"/thu-nghiem/{items[0]['id']}"
    assert f'href="/kich-ban/{script_id}"' in reported.get(path)
    page = reported.post(path, 422, name="Giữ tên", status="Đã đo", views="nhiều")
    assert 'value="Giữ tên"' in page and 'value="nhiều"' in page
    page = reported.post(path, name="Một", status="Đã đo", views="1000", clicks="50", orders="5")
    assert "5,00%" in page and "Chưa có xác nhận pháp lý" in page
    assert "Đã xóa" in reported.post(f"{path}/xoa")
    reported.get(path, 404)


def test_tracking_form_saves_or_keeps_what_was_typed(site):
    page = site.post("/theo-doi", 422, **{
        "name-0": "Hãng <B>", "link-0": link(A, "hang.b"), "name-7": "", "link-7": "https://evil.test/@x"})
    assert "Có 2 ô cần sửa" in page and 'value="https://evil.test/@x"' in page
    page = site.post("/theo-doi", **{"name-3": "Hãng B", "link-3": "https://www.tiktok.com/@hang.b"})
    assert "Đã lưu danh sách" in page and 'value="Hãng B"' in page and "1 đối thủ" in page
    page = site.post("/theo-doi/category", **{"cat-1": "on", "new": "Son màu"})
    assert "Son màu" in page
    assert "đã có" in site.post("/theo-doi/category", 422, new="son màu")


def test_links_are_checked_then_saved_with_their_rank(site):
    links = f"{link(A)}\nhttps://example.com/x\n{link(B)}"
    page = site.post("/nap/kiem-tra", links=links, period="7")
    assert "2 video mới" in page and "1 link không dùng được" in page and "Lưu và bóc 2 video" in page
    assert site.db.execute("SELECT COUNT(*) FROM queue").fetchone()[0] == 0
    site.post("/nap", links=links, period="7")
    assert [r[0] for r in site.db.execute("SELECT rank FROM rankings ORDER BY rank")] == [1, 3]
    assert "2 video đã có" in site.post("/nap/kiem-tra", links=links, period="30")
    assert "ít nhất một link" in site.post("/nap/kiem-tra", 422, links=" ", period="7")


def test_queue_runs_by_itself_only_when_allowed(tmp_path, monkeypatch):
    app = make_app(tmp_path, FakeGemini(GOOD))
    site = Site(tmp_path, lambda: app)
    web = site.client.app
    enqueue(site.db, A, link(A), jobs.utcnow())
    for key in ("APIFY_TOKEN", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    assert not auto.tick(web)  # thiếu khóa
    with_keys(tmp_path)
    site.post("/nap/tu-dong", on="0")
    assert not auto.tick(web)
    site.post("/nap/tu-dong", on="1")
    app.now = jobs.utcnow()
    assert auto.tick(web)
    wait_until(lambda: jobs.current(site.db) is None)
    assert "Cặn trang điểm còn sót" in site.get(f"/video/{A}")
    assert jobs.recent(site.db)[0]["source"] == "auto"
    assert not auto.tick(web)  # hết việc thì không mở lượt mới


def test_own_file_replaces_a_video_tiktok_refuses(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    app.conn.execute("INSERT INTO queue(video_id, url, status, reason, added_at)"
                     " VALUES('3','https://www.tiktok.com/@a/video/3','no_file','Giỏ hàng','x')")
    app.conn.commit()
    site = Site(tmp_path)
    page = site.get("/nap/hang-cho")
    assert "Dùng file MP4" in page
    token = re.search(r'name="csrf" value="([^"]+)"', page)[1]

    def send(content, video_id="3"):
        return site.client.post(f"/nap/{video_id}/file", data={"csrf": token},
                                files={"file": ("x.mp4", content, "video/mp4")})

    assert send(b"khong phai video").status_code == 422
    assert not (app.videos_dir / "3.mp4").exists()
    assert send(b"\0\0\0\x18ftypmp42" + b"x" * 50).status_code == 200
    assert (app.videos_dir / "3.mp4").exists() and not (app.videos_dir / "3.part").exists()
    assert site.db.execute("SELECT status FROM queue").fetchone()[0] == "waiting"
    assert send(b"x", "..%2F..%2Fevil").status_code == 404


def test_source_is_chosen_on_screen_and_used_by_the_next_run(site, monkeypatch):
    for key in ("APIFY_TOKEN", "TIKHUB_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    root, web = site.client.app.state.root, site.client.app
    with_keys(root)
    page = site.get("/theo-doi/nguon")
    assert "Dùng TikHub" in page and "TIKHUB_API_KEY" in page
    assert "Chưa đổi" in site.post("/theo-doi/nguon", source="tikhub")
    assert web.state.settings.source == "apify"
    (root / ".env").write_text("TIKHUB_API_KEY=t\nGEMINI_API_KEY=b\n", encoding="utf-8")
    assert "thiếu khóa" in site.get("/chay")
    assert "Đã đổi nguồn" in site.post("/theo-doi/nguon", source="tikhub")
    page = site.get("/chay")
    assert "TikHub dự kiến" in page and "thiếu khóa" not in page and "<dt>TikHub</dt>" in page
    app = App(root, jobs.utcnow())
    assert isinstance(app.source, TikHubGateway)
    app.conn.close()
    assert create_app(root).state.settings.source == "tikhub"  # mở lại app vẫn nhớ
    site.post("/theo-doi/nguon", 404, source="khac")


def test_every_screen_shows_where_the_user_is(reported):
    for path, names in {"/": ("Báo cáo",), "/tra-cuu": ("Kho video",), **TABS}.items():
        page = reported.get(path)
        marked = re.findall(r'aria-current="page"[^>]*>(?:<strong>)?([^<]+)', page)
        assert [m.strip() for m in marked[:2]] == list(names), path


def test_each_job_lives_on_one_screen_only(reported):
    """Mỗi việc chỉ có một form trong toàn app, để không phải đoán làm ở đâu."""
    with_keys(reported.root)
    pages = {p: reported.get(p) for p in ("/", "/tra-cuu", *TABS)}
    for action in ("/chay", "/nap/kiem-tra", "/nap/tu-dong", "/theo-doi", "/theo-doi/nguon",
                   "/theo-doi/category", "/kenh"):
        found = [p for p, text in pages.items() if f'action="{action}"' in text]
        assert len(found) == 1, (action, found)

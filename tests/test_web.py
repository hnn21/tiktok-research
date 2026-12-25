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

TABS = {  # màn hình -> tab chính và mục con đang được đánh dấu
    "/kich-ban": ("Kịch bản DHC", "Kịch bản đề xuất"), "/thu-nghiem": ("Kịch bản DHC", "Quay thử"),
    "/kich-ban-mau": ("Kịch bản DHC", "Kịch bản mẫu"),
    "/chay": ("Lấy dữ liệu",), "/theo-doi": ("Thiết lập", "Đối thủ"),
    "/kenh": ("Thiết lập", "Kênh DHC"), "/theo-doi/category": ("Thiết lập", "Category"),
    "/theo-doi/nguon": ("Thiết lập", "Nguồn dữ liệu"),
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


def test_channel_is_switched_on_and_off_with_one_touch(site):
    form = {"name-0": "DHC chính", "link-0": "https://www.tiktok.com/@dhc.moi", "on-0": "1"}
    page = site.post("/kenh", **form)
    assert "Đã lưu" in page and 'value="DHC chính"' in page and "Danh sách kênh DHC" in page
    site.post("/kenh/dhc.moi/trang-thai", 204, active="0")
    row = lambda: site.db.execute("SELECT * FROM channels WHERE username='dhc.moi'").fetchone()
    assert (row()["active"], row()["grp"]) == (0, "dhc")
    assert "@dhc.moi" in site.get("/kenh") and "@dhc.moi" not in site.get("/theo-doi")
    site.post("/kenh/dhc.moi/trang-thai", 204, active="1")
    assert row()["active"] == 1
    site.post("/kenh/khong.co/trang-thai", 404, active="1")
    assert "từ 1 đến 100" in site.post("/kenh/dhc.moi", 422, per_scan="abc")
    site.post("/kenh/dhc.moi", per_scan="30")
    assert (row()["per_scan"], row()["grp"]) == (30, "dhc")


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
    site.post("/chay", viec="kenh")
    assert started.wait(10)
    assert "Tải và bóc kịch bản 0/3" in site.get("/chay")
    assert "Tải và bóc kịch bản 0/3" in site.get("/thu-nghiem")
    assert site.client.get("/chay/trang-thai").json()["job"]["step"] == "process"
    assert "Đang có một lượt quét khác" in site.post("/chay", viec="kenh")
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
    site.post("/chay", viec="kenh")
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
    assert "Chưa có bảng TOP nào" in reported.get("/?xem=top")
    assert "Điểm chính" in reported.get("/?xem=linh-tinh")
    assert "<dd>2</dd>" in reported.get("/tra-cuu?nguon=Đối thủ&nhom=Tẩy trang")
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
    heads = [c.value for c in book["Video"][1]]
    assert heads[1:7] == ["Ngày quét", "ID kênh", "Tên kênh", "Link video", "Ngày giờ đăng", "Sản phẩm"]
    assert [c.value for c in rows["1"]][2:4] == ["id-a", "Kênh a"]
    script = [c.value for c in book["Kịch bản"][2]]
    assert script[4:7] == ["Kiến thức chăm sóc", "Sửa sai lầm", "Cặn trang điểm còn sót dù đã rửa mặt"]
    assert script[7].count("\n") == 2 and book["Kịch bản"].max_row == 3
    assert book["Từng cảnh"].max_row == 7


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
    page = site.post("/theo-doi", known="own,a", **{
        "name-3": "Hãng B", "link-3": "https://www.tiktok.com/@hang.b", "on-3": "1"})
    assert "Đã lưu" in page and 'value="Hãng B"' in page
    assert "Danh sách đối thủ trên TikTok" in page and "Douyin" in page
    page = site.post("/theo-doi/category", **{"cat-1": "on", "new": "Son màu"})
    assert "Son màu" in page
    assert "đã có" in site.post("/theo-doi/category", 422, new="son màu")


def test_links_are_checked_then_run_on_their_own(tmp_path):
    app = make_app(tmp_path, FakeGemini(GOOD))
    with_keys(tmp_path)
    site = Site(tmp_path, lambda: app)
    links = f"{link(A)}\nhttps://example.com/x\n{link(B)}"
    page = site.post("/nap/kiem-tra", links=links)
    assert "2 video mới" in page and "1 link không dùng được" in page and "Bóc 2 video" in page
    assert site.db.execute("SELECT COUNT(*) FROM queue").fetchone()[0] == 0
    enqueue(site.db, "7700000000000000003", link("7700000000000000003"), jobs.utcnow(), "kenh")
    app.now = jobs.utcnow()
    site.post("/nap", links=links)
    wait_until(lambda: jobs.recent(site.db) and jobs.current(site.db) is None)
    assert [r[0] for r in site.db.execute("SELECT video_id FROM analyses ORDER BY 1")] == [A, B]
    assert [r[0] for r in site.db.execute("SELECT part FROM queue")] == ["kenh"]
    assert "2 video đã có" in site.post("/nap/kiem-tra", links=links)
    assert "ít nhất một link" in site.post("/nap/kiem-tra", 422, links=" ")


def test_link_waits_when_the_key_is_missing(site, monkeypatch):
    for key in ("APIFY_TOKEN", "TIKHUB_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    site.post("/nap", links=link(A))
    assert site.db.execute("SELECT COUNT(*) FROM queue").fetchone()[0] == 1 and not jobs.recent(site.db)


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
    assert jobs.recent(site.db)[0]["source"] == "auto-link"
    assert not auto.tick(web)  # hết việc thì không mở lượt mới


def test_own_file_replaces_a_video_tiktok_refuses(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    app.conn.execute("INSERT INTO queue(video_id, url, status, reason, added_at)"
                     " VALUES('3','https://www.tiktok.com/@a/video/3','no_file','Giỏ hàng','x')")
    app.conn.commit()
    site = Site(tmp_path)
    page = site.get("/chay")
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
    assert "TikHub" in page and "thiếu khóa" not in page and "<dt>TikHub</dt>" in page
    app = App(root, jobs.utcnow())
    assert isinstance(app.source, TikHubGateway)
    app.conn.close()
    assert create_app(root).state.settings.source == "tikhub"  # mở lại app vẫn nhớ
    site.post("/theo-doi/nguon", 404, source="khac")


def test_every_screen_shows_where_the_user_is(reported):
    for path, names in {"/": ("Báo cáo",), "/tra-cuu": ("Kho dữ liệu",), **TABS}.items():
        page = reported.get(path)
        marked = re.findall(r'aria-current="page"[^>]*>(?:<strong>)?([^<]+)', page)
        assert [m.strip() for m in marked[:2]] == list(names), path


def test_each_job_lives_on_one_screen_only(reported):
    """Mỗi việc chỉ có một form trong toàn app, để không phải đoán làm ở đâu."""
    with_keys(reported.root)
    pages = {p: reported.get(p) for p in ("/", "/tra-cuu", *TABS)}
    for action in ("/chay/dung", "/nap/kiem-tra#phan-link", "/nap/tu-dong", "/theo-doi", "/theo-doi/nguon",
                   "/theo-doi/category", "/kenh"):
        found = [p for p, text in pages.items() if f'action="{action}"' in text]
        assert len(found) == 1, (action, found)


def part_of(page, name):
    return page.split(f'<section class="part" id="phan-{name}"')[1].split("</section>")[0]


def buttons(text):
    """Chữ trên nút -> bấm được hay không."""
    found = re.findall(r"<button([^>]*)>([^<]+)</button>", text)
    return {label.strip(): "disabled" not in attrs for attrs, label in found}


def steps(page, name):
    """Tên và trạng thái của bốn bước trong một phần."""
    return re.findall(r"</i> ([^<]+)</strong>\s*<b[^>]*>([^<]+)</b>", part_of(page, name))


def test_each_part_shows_four_steps_and_a_reason_when_it_cannot_run(site, monkeypatch):
    for key in ("APIFY_TOKEN", "TIKHUB_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    page = site.get("/chay")
    assert "Đang rảnh" in page and "thiếu khóa dịch vụ" in page and buttons(page)["Dừng"] is False
    assert [n for n, _ in steps(page, "kenh")] == ["Quét kênh", "Video", "Bóc kịch bản", "Ghi vào kho"]
    assert [n for n, _ in steps(page, "top")][0] == "Quét bảng TOP"
    assert [n for n, _ in steps(page, "link")][0] == "Nhận link"
    assert {s for _, s in steps(page, "kenh")} == {"Chưa chạy"}
    with_keys(site.root)
    page = site.get("/chay")
    assert buttons(part_of(page, "kenh"))["Chạy"] is True
    assert buttons(part_of(page, "top"))["Chạy"] is False and "TIKHUB_API_KEY" in part_of(page, "top")
    site.post("/chay", viec="top")
    conn = site.db
    with conn:
        conn.execute("UPDATE channels SET active=0")
    page = part_of(site.get("/chay"), "kenh")
    assert buttons(page)["Chạy"] is False and "Chưa bật kênh nào" in page
    site.post("/chay", viec="kenh")
    assert not jobs.recent(site.db)
    site.post("/chay", 404, viec="khac")


def test_every_part_has_its_own_run_button(site):
    with_keys(site.root)
    page = site.get("/chay")
    for name in ("kenh", "top", "link"):
        assert "Chạy" in buttons(part_of(page, name)), name
    assert "ít nhất một link" in site.post("/nap/kiem-tra", 422, links="")


def test_finished_part_shows_its_counts(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    monkeypatch.setattr(jobs, "utcnow", lambda: app.now)
    app.run(("collect", "pick", "process"), "kenh")
    app.conn.close()
    with_keys(tmp_path)
    page = Site(tmp_path).get("/chay")
    assert {s for _, s in steps(page, "kenh")} == {"Xong"}
    text = part_of(page, "kenh")
    assert "2 kênh tuần này" in text and "8 video, chọn 3 để bóc" in text and "3 kịch bản đã lưu" in text
    assert {s for _, s in steps(page, "link")} == {"Chưa chạy"}


def test_page_says_what_is_running_and_who_started_it(site):
    with_keys(site.root)
    enqueue(site.db, A, link(A), jobs.utcnow(), "kenh")
    assert ("Bóc kịch bản", "Đang chờ") in steps(site.get("/chay"), "kenh")
    job = jobs.start(site.db, "w", "auto-kenh")
    jobs.update(site.db, job, "process", 1, 3)
    page = site.get("/chay")
    assert "App đang tự chạy: Tải và bóc kịch bản 1/3" in page and buttons(page)["Dừng"] is True
    assert ("Bóc kịch bản", "Đang chạy") in steps(page, "kenh")
    assert "Đang chạy" not in part_of(page, "link") and 'aria-current="step"' in part_of(page, "kenh")
    site.post("/chay/dung")
    page = site.get("/chay")
    assert "Đang dừng" in page and "vài phút" in page and buttons(page)["Dừng"] is False


def test_waiting_video_says_when_it_is_tried_again(site):
    enqueue(site.db, A, link(A), jobs.utcnow())
    conn = site.db
    with conn:
        conn.execute("UPDATE queue SET next_try_at='2099-01-01T05:00:00+00:00'")
    assert "Thử lại lúc 01/01/2099 12:00" in site.get("/chay")


def test_store_has_a_video_table_and_a_script_table(reported):
    page = reported.get("/tra-cuu")
    for head in ("Ngày quét", "Kênh, creator", "Đăng lúc", "Sản phẩm"):
        assert f"<th>{head}</th>" in page
    assert "id-a" in page and "Dầu tẩy trang" in page and f'href="{link("1")}"' in page
    page = reported.get("/tra-cuu?bang=kich-ban")
    for head in ("Content pillar", "Content angle", "Kịch bản"):
        assert f"<th>{head}</th>" in page
    assert "Cặn trang điểm còn sót dù đã rửa mặt" in page and "Hình: Cận mặt" in page
    assert "Không có video khớp" in reported.get("/tra-cuu?bang=kich-ban&tru=Khuyến mãi")
    assert "Kiến thức chăm sóc" in reported.get("/video/1")


def tree_links(page):
    found = re.findall(r'<a class="node[^"]*" href="([^"]+)"[^>]*>([^<]+)</a>', page)
    return {name.strip(): url for url, name in found}


def test_store_goes_from_pillar_to_angle_to_hook_to_videos(reported):
    page = reported.get("/tra-cuu?k=30&kenh=@a")
    assert "Cách tính số 30 ngày" in page and "Tất cả video" in page
    assert 'name="kenh"' in page and 'name="sp"' in page and 'name="moi"' in page and 'name="gop"' not in page
    assert "Sửa sai lầm" not in tree_links(page)
    for name, deeper in (("Kiến thức chăm sóc", "Sửa sai lầm"), ("Sửa sai lầm", "câu hỏi")):
        page = reported.get(tree_links(page)[name])
        assert deeper in tree_links(page)
    page = reported.get(tree_links(page)["câu hỏi"])
    assert "Kiến thức chăm sóc › Sửa sai lầm › câu hỏi" in page
    assert '<input type="hidden" name="goc" value="Sửa sai lầm">' in page  # đổi bộ lọc vẫn giữ nhóm đang xem
    page = reported.get(tree_links(page)["câu hỏi"])  # bấm lại dòng đang chọn thì lùi một tầng
    assert "Sửa sai lầm › câu hỏi" not in page and "Kiến thức chăm sóc › Sửa sai lầm" in page
    assert "Không có video khớp" in reported.get("/tra-cuu?sp=Không có")


def test_script_ids_belong_to_one_screen(reported):
    """app.js tìm bảng kênh theo mã; trang khác dùng trùng mã sẽ làm hỏng script."""
    assert [p for p in ("/", "/tra-cuu", *TABS) if 'id="bang-kenh"' in reported.get(p)] == ["/theo-doi", "/kenh"]


def test_user_keeps_a_list_of_sample_scripts(reported):
    assert "Chưa có kịch bản mẫu" in reported.get("/kich-ban-mau")
    page = reported.post("/video/1/mau", note="  Hook hỏi thẳng <b> ")
    assert "Đã lưu vào Kịch bản mẫu" in page and "Bỏ khỏi Kịch bản mẫu" in page
    page = reported.get("/kich-ban-mau")
    assert "Hook hỏi thẳng <b>" in page and 'href="/video/1"' in page and "hook → demo → CTA" in page
    assert "Hook hỏi thẳng &lt;b&gt;" in reported.client.get("/kich-ban-mau").text
    assert "Mẫu</span>" in reported.get("/tra-cuu")
    assert "Bỏ khỏi" not in reported.post("/video/1/bo-mau")
    assert "Chưa có kịch bản mẫu" in reported.get("/kich-ban-mau")
    reported.post("/video/2/mau", 404, note="")  # chưa bóc thì chưa có kịch bản để làm mẫu
    reported.post("/video/khong-co/mau", 404, note="")


def test_no_screen_repeats_an_element_id(reported):
    for path in ("/", "/tra-cuu", "/video/1", *TABS):
        ids = re.findall(r'\sid="([^"]+)"', reported.get(path))
        assert len(ids) == len(set(ids)), (path, sorted(i for i in ids if ids.count(i) > 1))

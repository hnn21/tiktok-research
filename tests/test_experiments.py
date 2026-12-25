import pytest
from openpyxl import Workbook

from tests.test_cli import make_app
from tiktok_research.db import connect
from tiktok_research.experiments import (
    add_from_idea, get_experiment, import_excel, list_experiments, save_experiment,
)
from tiktok_research.validation import FormError

IDEA = {"hook": "Hỏi", "scene": "Bàn", "message": "Sạch", "cta": "giỏ hàng",
        "reference_video_ids": ["1", "lạ"]}


def test_same_idea_is_added_once():
    conn = connect(":memory:")
    urls = {"1": "https://www.tiktok.com/@a/video/1"}
    first = add_from_idea(conn, "2027-W02", IDEA, urls)
    assert add_from_idea(conn, "2027-W02", IDEA, urls) == first
    assert get_experiment(conn, first)["reference_urls"] == [urls["1"]]


def test_rates_and_legal_reminder():
    conn = connect(":memory:")
    form = {"name": "A", "status": "Đã đo", "views": "1.000", "clicks": "50", "orders": "5"}
    item = get_experiment(conn, save_experiment(conn, form))
    assert (item["click_rate"], item["order_rate"]) == (0.05, 0.1)
    assert item["needs_legal"]
    save_experiment(conn, {**form, "legal_ok": "1", "clicks": "0"}, item["id"])
    item = get_experiment(conn, item["id"])
    assert item["legal_ok_on"] and not item["needs_legal"]
    assert item["order_rate"] is None


def test_every_bad_field_is_reported():
    with pytest.raises(FormError) as caught:
        save_experiment(connect(":memory:"), {
            "name": "", "views": "-1", "posted_on": "32/1", "video_url": "javascript:x",
        })
    assert set(caught.value.errors) == {"name", "views", "posted_on", "video_url"}


def test_old_excel_rows_are_imported_once_without_losing_values(tmp_path):
    book = Workbook()
    sheet = book.create_sheet("Thử nghiệm")
    sheet.append(["Ngày", "Ý tưởng", "Link video", "View", "Click", "Đơn hàng", "Ghi chú"])
    sheet.append(["2027-01-14", "Một", "https://www.tiktok.com/@d/video/1", 1000, 20, 3, "tốt"])
    sheet.append([None] * 7)
    sheet.append(["tuần sau", "Hai", "chưa có", "10k", None, None, None])
    book.save(tmp_path / "tiktok-2027-W02.xlsx")
    conn = connect(":memory:")
    assert import_excel(conn, tmp_path) == 2
    assert import_excel(conn, tmp_path) == 0
    two, one = list_experiments(conn)
    assert (one["name"], one["views"], one["status"], one["note"]) == ("Một", 1000, "Đã đo", "tốt")
    assert two["note"] == "Ngày: tuần sau; Link video: chưa có; View: 10k"


def test_results_never_leave_the_computer(tmp_path):
    app = make_app(tmp_path)
    save_experiment(app.conn, {
        "name": "TENBIMAT", "status": "Đã đo", "views": "987654", "clicks": "87654",
        "orders": "7654", "note": "GHICHUBIMAT",
    })
    app.weekly()
    sent = str(app.gemini.prompts) + str(app.source.inputs)
    assert app.gemini.prompts and app.source.inputs
    for value in ("TENBIMAT", "987654", "87654", "7654", "GHICHUBIMAT"):
        assert value not in sent

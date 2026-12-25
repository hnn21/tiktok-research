import pytest

from tests.helpers import fresh_db
from tiktok_research.channels import active_channels
from tiktok_research.tracking import (
    active_categories, categories, competitors, save_categories, save_competitors,
)
from tiktok_research.validation import FormError

LINK = "https://www.tiktok.com/@{}"


def test_saving_two_columns_adds_renames_and_pauses():
    conn = fresh_db()
    save_competitors(conn, [("Đối thủ A", LINK.format("aa")), ("", ""), ("B", "tiktok.com/@B.vn?lang=vi")])
    assert competitors(conn) == [("B", LINK.format("b.vn")), ("Đối thủ A", LINK.format("aa"))]
    save_competitors(conn, [("B", LINK.format("b.vn"))])
    names = {c.username for c in active_channels(conn)}
    assert names == {"b.vn", "own"}  # bỏ dòng chỉ tạm dừng; kênh DHC không bị đụng tới
    assert conn.execute("SELECT active FROM channels WHERE username='aa'").fetchone()[0] == 0


def test_one_bad_row_saves_nothing_and_every_cell_is_reported():
    conn = fresh_db()
    with pytest.raises(FormError) as caught:
        save_competitors(conn, [
            ("Mới", LINK.format("moi")), ("", LINK.format("x1")), ("Sai", "https://evil.test/@a"),
            ("Lặp", LINK.format("MOI") + "/"), ("Douyin", "https://www.douyin.com/user/MS4w"),
            ("DHC", LINK.format("own")),
        ])
    assert set(caught.value.errors) == {"name-1", "link-2", "link-3", "link-4", "link-5"}
    assert "Douyin" in caught.value.errors["link-4"]
    assert conn.execute("SELECT 1 FROM channels WHERE username='moi'").fetchone() is None


def test_categories_toggle_add_and_locked_stays_off():
    conn = fresh_db()
    ids = {c["name"]: c["id"] for c in categories(conn)}
    save_categories(conn, {ids["Dầu gội"], ids["Thực phẩm chức năng"]}, " Son  màu ")
    assert active_categories(conn) == ["Dầu gội", "Son màu"]
    with pytest.raises(FormError, match="đã có"):
        save_categories(conn, set(), "son MÀU")
    assert active_categories(conn) == ["Dầu gội", "Son màu"]

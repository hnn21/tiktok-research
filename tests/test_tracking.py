import pytest

from tests.helpers import NOW, SETTINGS, FakeApify, fresh_db, item
from tiktok_research.channels import active_channels
from tiktok_research.collect import collect
from tiktok_research.tracking import (
    active_categories, categories, channel_list, save_categories, save_list,
)
from tiktok_research.validation import FormError

LINK = "https://www.tiktok.com/@{}"


def listed(conn, own=False):
    return [(c["name"], c["username"], bool(c["active"])) for c in channel_list(conn, own)]


def test_list_adds_renames_and_turns_off_without_losing_the_channel():
    conn = fresh_db()
    save_list(conn, [("Đối thủ A", LINK.format("aa"), True), ("", "", True),
                     ("B", "tiktok.com/@B.vn?lang=vi", False)])
    assert listed(conn) == [("@a", "a", True), ("B", "b.vn", False), ("Đối thủ A", "aa", True)]
    assert {c.username for c in active_channels(conn)} == {"a", "aa", "own"}
    save_list(conn, [("B mới", LINK.format("b.vn"), True)], known={"b.vn"})
    assert ("B mới", "b.vn", True) in listed(conn) and len(listed(conn)) == 3


def test_removed_row_leaves_the_list_but_its_videos_stay():
    conn = fresh_db()
    collect(conn, FakeApify([item("1"), item("2", "own")]), SETTINGS, active_channels(conn), NOW)
    save_list(conn, [], known={"a", "own"})  # kênh DHC không bị đụng tới từ danh sách đối thủ
    assert listed(conn) == [] and listed(conn, own=True) == [("@own", "own", True)]
    assert conn.execute("SELECT COUNT(*) FROM videos WHERE username='a'").fetchone()[0] == 1


def test_one_bad_row_saves_nothing_and_every_cell_is_reported():
    conn = fresh_db()
    with pytest.raises(FormError) as caught:
        save_list(conn, [
            ("Mới", LINK.format("moi"), True), ("", LINK.format("x1"), True),
            ("Sai", "https://evil.test/@a", True), ("Lặp", LINK.format("MOI") + "/", True),
            ("Douyin", "https://www.douyin.com/user/MS4w", True), ("DHC", LINK.format("own"), True),
        ], known={"a"})
    assert set(caught.value.errors) == {"name-1", "link-2", "link-3", "link-4", "link-5"}
    assert "Douyin" in caught.value.errors["link-4"]
    assert listed(conn) == [("@a", "a", True)]
    save_list(conn, [("Hãng", LINK.format("hang"), True)])
    with pytest.raises(FormError, match="đối thủ"):
        save_list(conn, [("DHC", LINK.format("hang"), True)], own=True)
    save_list(conn, [("DHC 2", LINK.format("dhc.2"), True)], own=True)
    assert ("DHC 2", "dhc.2", True) in listed(conn, own=True)


def test_categories_toggle_add_and_locked_stays_off():
    conn = fresh_db()
    ids = {c["name"]: c["id"] for c in categories(conn)}
    save_categories(conn, {ids["Dầu gội"], ids["Thực phẩm chức năng"]}, " Son  màu ")
    assert active_categories(conn) == ["Dầu gội", "Son màu"]
    with pytest.raises(FormError, match="đã có"):
        save_categories(conn, set(), "son MÀU")
    assert active_categories(conn) == ["Dầu gội", "Son màu"]

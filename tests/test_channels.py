import pytest

from tests.helpers import NOW, SETTINGS, FakeApify, fresh_db, item
from tiktok_research.channels import (
    active_channels, add_channel, import_csv, parse_username, set_active, update_channel,
)
from tiktok_research.collect import collect
from tiktok_research.db import connect
from tiktok_research.validation import FormError, is_tiktok_url, whole_number


@pytest.mark.parametrize("raw", [
    "Ten.Kenh", "@ten.kenh", " https://www.tiktok.com/@Ten.Kenh?lang=vi ",
    "tiktok.com/@ten.kenh/video/123",
])
def test_name_and_link_become_the_same_channel(raw):
    assert parse_username(raw) == "ten.kenh"


@pytest.mark.parametrize("raw", [
    "", "tên kênh", "https://evil.test/@abc", "https://tiktok.com.evil.test/@abc",
    "https://vm.tiktok.com/ZM123/",
])
def test_rejects_things_that_are_not_channels(raw):
    with pytest.raises(ValueError):
        parse_username(raw)


def test_duplicate_and_bad_fields_are_reported_together():
    conn = connect(":memory:")
    add_channel(conn, "@abc", "brand", "Tẩy trang")
    with pytest.raises(FormError) as caught:
        add_channel(conn, "https://www.tiktok.com/@ABC", "x", "", "0")
    assert set(caught.value.errors) == {"username", "group", "product", "per_scan"}


def test_pausing_skips_scan_but_keeps_history():
    conn = fresh_db()
    collect(conn, FakeApify([item("1"), item("2", "own")]), SETTINGS, active_channels(conn), NOW)
    set_active(conn, "a", False)
    gateway = FakeApify([item("2", "own")])
    collect(conn, gateway, SETTINGS, active_channels(conn), NOW, force=True)
    assert gateway.inputs[0]["profiles"] == ["own"]
    assert conn.execute("SELECT COUNT(*) FROM videos WHERE username='a'").fetchone()[0] == 1


def test_csv_is_imported_once_and_then_ignored(tmp_path):
    conn = connect(":memory:")
    path = tmp_path / "channels.csv"
    path.write_text("username,group,product,limit\na,brand,x,30\n", encoding="utf-8")
    assert import_csv(conn, path) == 1
    update_channel(conn, "a", "creator", "y", "")
    path.write_text("username,group,product,limit\na,brand,x,\nb,brand,x,\n", encoding="utf-8")
    assert import_csv(conn, path) == 0
    assert [(c.username, c.group) for c in active_channels(conn)] == [("a", "creator")]


def test_number_and_link_parsing():
    assert [whole_number(v) for v in ("", "0", "1.200", "1,234,567")] == [None, 0, 1200, 1234567]
    for bad in ("-1", "1.5", "12k", "²"):
        with pytest.raises(ValueError):
            whole_number(bad)
    assert is_tiktok_url("https://www.tiktok.com/@a/video/1")
    assert not is_tiktok_url("javascript:alert(1)//tiktok.com")

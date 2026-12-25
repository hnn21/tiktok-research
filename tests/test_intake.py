from datetime import timedelta

from tests.helpers import NOW, fresh_db, link
from tiktok_research.intake import check_links, save_links

A, B = "7700000000000000001", "7700000000000000002"


def no_network(url):
    raise AssertionError("không được gọi mạng")


def test_every_form_of_one_link_is_one_video():
    conn = fresh_db()
    text = "\n".join([
        link(A), link(A) + "?is_from_webapp=1&lang=vi", f"tiktok.com/@khac/video/{A}/",
        "https://vt.tiktok.com/ZSabc/", link(B), "https://example.com/video/7700000000000000009",
        f"https://tiktok.com.evil.test/@a/video/{B}",
    ])
    check = check_links(conn, text, lambda url: link(A))
    assert [i.video_id for i in check.new] == [A, B]
    assert (len(check.new), check.known, len(check.bad), check.repeated) == (2, 0, 2, 3)


def test_short_link_that_cannot_be_read_is_reported():
    check = check_links(fresh_db(), "https://vt.tiktok.com/ZSabc/", lambda url: None)
    assert check.bad == ["https://vt.tiktok.com/ZSabc/"] and not check.new


def test_known_video_is_not_queued_again():
    conn = fresh_db()
    save_links(conn, check_links(conn, link(A), no_network), NOW)
    later = check_links(conn, f"{link(B)}\n{link(A)}", no_network)
    assert (len(later.new), later.known) == (1, 1)
    save_links(conn, later, NOW + timedelta(days=7))
    assert [tuple(r) for r in conn.execute("SELECT url, part FROM queue ORDER BY rowid")] == [
        (link(A), "link"), (link(B), "link")]
    assert not conn.execute("SELECT 1 FROM rankings").fetchone()  # link dán tay không có thứ hạng

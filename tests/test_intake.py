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
    assert [(i.rank, i.video_id) for i in check.items] == [(1, A), (5, B)]
    assert (len(check.new), check.known, len(check.bad), check.repeated) == (2, 0, 2, 3)


def test_short_link_that_cannot_be_read_is_reported():
    check = check_links(fresh_db(), "https://vt.tiktok.com/ZSabc/", lambda url: None)
    assert check.bad == ["https://vt.tiktok.com/ZSabc/"] and not check.items


def test_known_video_only_gets_a_new_rank():
    conn = fresh_db()
    save_links(conn, check_links(conn, link(A), no_network), 7, NOW)
    later = check_links(conn, f"{link(B)}\n{link(A)}", no_network)
    assert (len(later.new), later.known) == (1, 1)
    save_links(conn, later, 7, NOW + timedelta(days=7))
    assert conn.execute("SELECT COUNT(*) FROM queue").fetchone()[0] == 2
    ranks = conn.execute("SELECT rank FROM rankings WHERE video_id=? ORDER BY captured_on", (A,))
    assert [r[0] for r in ranks] == [1, 2]


def test_single_videos_have_no_rank():
    conn = fresh_db()
    save_links(conn, check_links(conn, link(A), no_network), 0, NOW)
    assert conn.execute("SELECT COUNT(*) FROM rankings").fetchone()[0] == 0
    assert conn.execute("SELECT url FROM queue").fetchone()[0] == link(A)

from datetime import timedelta

from tests.helpers import NOW, SETTINGS, FakeApify, fresh_db, item
from tests.test_market import add, analysed
from tiktok_research.pick import forget_unused, measure, pick, tracked

NEXT = NOW + timedelta(days=7)


def queue(conn):
    return {r[0] for r in conn.execute("SELECT video_id FROM queue")}


def test_five_competitors_two_per_channel_and_five_dhc_at_first():
    conn = fresh_db()
    conn.execute("INSERT INTO channels(username, grp, product) VALUES('b','brand',''),"
                 "('c','creator',''),('nghi','brand','')")
    conn.execute("UPDATE channels SET active=0 WHERE username='nghi'")
    for name, base in (("a", 9000), ("b", 5000), ("c", 100), ("nghi", 99999)):
        for i in range(4):
            add(conn, f"{name}{i}", {0: base - i}, name, isAd=True)
    for i in range(7):
        add(conn, f"own{i}", {0: 10 + i}, "own")
    add(conn, "acu", {0: 10**7}, "a", posted=40)
    add(conn, "aanh", {0: 10**6}, "a", isSlideshow=True)
    assert pick(conn, SETTINGS, NOW) == 10
    assert queue(conn) == {"a0", "a1", "b0", "b1", "c0", "own6", "own5", "own4", "own3", "own2"}
    assert {r[0] for r in conn.execute("SELECT part FROM queue")} == {"kenh"}
    assert pick(conn, SETTINGS, NOW) == 0  # chạy lại trong tuần không chọn thêm


def test_next_week_picks_new_videos_and_only_two_dhc():
    conn = fresh_db()
    for i in range(9):
        add(conn, f"a{i}", {0: 100 - i, -7: 200 - i}, "a")
        add(conn, f"own{i}", {0: 100 - i, -7: 200 - i}, "own")
    analysed(conn, "a0")
    pick(conn, SETTINGS, NOW)
    first = queue(conn)
    assert "a0" not in first and len(first) == 7
    assert pick(conn, SETTINGS, NEXT) == 4
    assert len(queue(conn)) == 11


def test_measuring_again_covers_studied_videos_only():
    conn = fresh_db()
    add(conn, "1", {5: 100}, posted=9)
    add(conn, "2", {5: 100}, posted=9)
    add(conn, "3", {46: 100}, posted=50)
    add(conn, "4", {0.1: 100}, posted=9)
    for i in "134":
        analysed(conn, i)
    assert [r["id"] for r in tracked(conn, NOW)] == ["1"]
    gateway = FakeApify(details={"1": item("1", views=700)})
    assert measure(conn, gateway, SETTINGS, NOW) == 1
    assert gateway.inputs[0]["shouldDownloadVideos"] is False
    assert conn.execute("SELECT MAX(views) FROM snapshots WHERE video_id='1'").fetchone()[0] == 700
    assert tracked(conn, NOW) == []


def test_unused_videos_of_strangers_are_removed_after_90_days():
    conn = fresh_db()
    for video_id, name in (("1", "la"), ("2", "la"), ("3", "a"), ("4", "la")):
        add(conn, video_id, {91 if video_id != "4" else 89: 10}, name, posted=95)
    analysed(conn, "2")
    conn.execute("INSERT INTO rankings VALUES('2026-10-01',7,1,'1')")
    assert forget_unused(conn, 90, NOW) == 1
    assert [r[0] for r in conn.execute("SELECT id FROM videos ORDER BY id")] == ["2", "3", "4"]
    assert conn.execute("SELECT COUNT(*) FROM rankings").fetchone()[0] == 0


def test_a_video_is_measured_long_enough_for_a_30_day_number():
    conn = fresh_db()
    add(conn, "1", {45: 100}, posted=60)
    add(conn, "2", {46: 100}, posted=60)
    for i in "12":
        analysed(conn, i)
    assert [v["id"] for v in tracked(conn, NOW)] == ["1"]


def test_standout_of_a_small_channel_beats_the_routine_of_a_big_one():
    conn = fresh_db()
    conn.execute("INSERT INTO channels(username, grp, product) VALUES('nho','brand','')")
    for i in range(6):
        add(conn, f"a{i}", {0: 100_000}, "a")
        add(conn, f"nho{i}", {0: 1000}, "nho")
    add(conn, "vuot", {0: 9000}, "nho")
    add(conn, "qc", {0: 9_000_000}, "a", isAd=True)
    settings = SETTINGS.model_copy(update={"select": SETTINGS.select.model_copy(update={"competitors_per_week": 1})})
    assert pick(conn, settings, NOW) == 1 and queue(conn) == {"vuot"}
    assert pick(conn, SETTINGS, NOW) == 3 and "qc" not in queue(conn)  # quảng cáo xếp sau cùng

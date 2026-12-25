import json
from datetime import date, timedelta

import pytest

from tests.helpers import ANALYSIS, NOW, SETTINGS, fresh_db, item
from tiktok_research import market
from tiktok_research.analyze import save_analysis
from tiktok_research.collect import store
from tiktok_research.db import iso
from tiktok_research.schema import VideoAnalysis

TODAY = date(2027, 1, 13)


def add(conn, video_id, views, username="a", posted=10, **extra):
    """views: {số ngày trước hôm nay: lượt xem}."""
    with conn:
        for ago, count in views.items():
            data = item(video_id, username, days=posted, views=count, **extra)
            store(conn, username, data, iso(NOW - timedelta(days=ago)))


def analysed(conn, video_id, **extra):
    result = VideoAnalysis.model_validate({**ANALYSIS, **extra})
    save_analysis(conn, video_id, result, SETTINGS, NOW)


def one(conn, video_id="1", **options):
    return next(v for v in market.load(conn, **options) if v["id"] == video_id)


@pytest.mark.parametrize("last, pace, trending", [
    (100_000 + 12_000 * 4, "Đang tăng", True), (100_000 + 11_999 * 4, "Ổn định", False),
    (100_000 + 8_000 * 4, "Hạ nhiệt", False), (100_000 + 8_001 * 4, "Ổn định", False),
])
def test_pace_at_its_limits(last, pace, trending):
    conn = fresh_db()
    add(conn, "1", {4: 100_000, 0: last}, posted=14)  # 10.000 view/ngày trước lần đo đầu
    video = one(conn)
    assert (video["pace"], video["trending"]) == (pace, trending)


def test_first_measure_is_new_only_for_a_recent_post():
    conn = fresh_db()
    add(conn, "1", {0: 60_000}, posted=10)
    add(conn, "2", {0: 9_000_000}, posted=300)
    assert (one(conn)["pace"], one(conn)["per_day"], one(conn)["trending"]) == ("Mới", 6000, True)
    assert (one(conn, "2")["pace"], one(conn, "2")["trending"]) == ("Chưa đủ số đo", False)


def test_two_scans_in_one_morning_do_not_fake_a_trend():
    conn = fresh_db()
    add(conn, "1", {4: 100, 0.05: 200, 0: 5000}, posted=8)
    assert one(conn)["per_day"] == pytest.approx(4900 / 4)


def test_views_in_period_need_a_measure_at_its_start():
    conn = fresh_db()
    add(conn, "1", {7.01: 100, 0: 900}, posted=20)
    add(conn, "2", {3: 100, 0: 900}, posted=20)
    add(conn, "3", {3: 100, 0: 900}, posted=5)
    # Quét tuần này sớm hơn tuần trước vài phút vẫn tính đúng 7 ngày.
    add(conn, "4", {6.99: 100, 0: 900}, posted=20)
    assert [one(conn, i, k=7)["gain"] for i in "1234"] == [800, None, 900, 800]


def test_past_date_ignores_later_measures():
    conn = fresh_db()
    add(conn, "1", {5: 100, 0: 900}, posted=20)
    add(conn, "2", {0: 900}, posted=20)
    past = market.load(conn, at=TODAY - timedelta(days=5))
    assert [(v["id"], v["views"]) for v in past] == [("1", 100)]


def test_sources_ads_and_status():
    conn = fresh_db()
    add(conn, "1", {0: 10}, isAd=True)
    add(conn, "2", {0: 10}, "own")
    add(conn, "3", {0: 10}, "la")
    conn.execute("INSERT INTO rankings VALUES(?,7,4,'3'), (?,7,2,'1')", (str(TODAY), str(TODAY)))
    conn.execute("INSERT INTO queue(video_id, url, added_at) VALUES('3','u','x')")
    assert (one(conn)["sources"], one(conn)["is_ad"]) == (["TOP ngành", "Đối thủ"], True)
    assert one(conn, "2")["sources"] == ["DHC"]
    assert (one(conn, "3")["rank"], one(conn, "3")["state"]) == (4, "Đang chờ")


def test_hidden_category_leaves_the_report_but_not_the_database():
    conn = fresh_db()
    add(conn, "1", {0: 10})
    add(conn, "2", {0: 10})
    analysed(conn, "1", category="Dầu gội")
    conn.execute("UPDATE categories SET active=0 WHERE name='Dầu gội'")
    assert [v["id"] for v in market.load(conn)] == ["2"]
    conn.execute("UPDATE categories SET active=1 WHERE name='Dầu gội'")
    assert len(market.load(conn)) == 2


def test_search_reads_scenes_and_matches_the_report_total():
    conn = fresh_db()
    add(conn, "1", {0: 500}, posted=3)
    add(conn, "2", {0: 300}, posted=3, isAd=True)
    analysed(conn, "1")
    videos = market.load(conn)
    assert [v["id"] for v in market.search(videos, {"q": "CÒN CẶN trang"})] == ["1"]
    assert [v["id"] for v in market.search(videos, {"qc": "1"})] == ["2"]
    assert [v["id"] for v in market.search(videos, {"nhom": "Tẩy trang", "hook": "câu hỏi"})] == ["1"]
    assert [v["id"] for v in market.search(videos, {"xep": "total"})] == ["1", "2"]
    row = market.competitor_table(conn, videos)[0]
    rows = market.search(videos, {"nguon": "Đối thủ"})
    assert row["gain"] == sum(v["gain"] for v in rows) == 800
    assert (row["fresh"], row["ads"], row["hook"]) == (2, 1, "câu hỏi")
    assert market.group(videos, "hook")[0]["name"] == "câu hỏi"


def test_competitor_never_scanned_is_still_listed():
    conn = fresh_db()
    row = market.competitor_table(conn, [])[0]
    assert (row["username"], row["videos"], row["scanned"]) == ("a", 0, False)


def test_zero_or_missing_views_do_not_crash():
    conn = fresh_db()
    add(conn, "1", {4: 0, 0: 0})
    add(conn, "2", {0: None})
    assert (one(conn)["engagement"], one(conn)["pace"]) == (None, "Ổn định")
    assert [v["id"] for v in market.load(conn)] == ["1"]


def test_key_points_compare_only_hooks_with_enough_videos():
    conn = fresh_db()
    kinds = ["câu hỏi"] * 3 + ["kể chuyện"] * 3 + ["demo ngay"]
    views = {"câu hỏi": 6_000, "kể chuyện": 5_000, "demo ngay": 90_000}
    for i, hook in enumerate(kinds):
        add(conn, str(i), {0: views[hook]}, posted=3)
        analysed(conn, str(i), hook_type=hook)
    videos = market.load(conn, TODAY)
    hooks = market.hook_table(videos)
    assert [h["name"] for h in hooks] == ["câu hỏi", "kể chuyện", "demo ngay"]  # ít video thì xếp sau
    points = {v: text for text, v in market.key_points([], market.competitor_table(conn, videos), hooks, 7)}
    assert "từ 3 video trở lên, “câu hỏi”" in points["hook"] and "demo" not in points["hook"]
    assert "123.000 view" in points["doi-thu"] and "7 video mới" in points["doi-thu"]
    points = {v: text for text, v in market.key_points([], [], hooks[1:], 7)}
    assert "Chưa đủ dữ liệu để so sánh" in points["hook"]

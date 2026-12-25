import json
from datetime import date, timedelta

import pytest

from tests.helpers import ANALYSIS, NOW, SETTINGS, fresh_db, item
from tiktok_research.channels import set_active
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


def test_views_in_period_never_count_more_days_than_the_period():
    conn = fresh_db()
    add(conn, "1", {10: 1000, 5: 2000, 0: 4000}, posted=40)  # đầu kỳ nằm giữa hai lần đo: 1.600
    add(conn, "2", {40: 100, 0: 9000}, posted=60)  # hai lần đo quá xa nhau để ước tính
    add(conn, "3", {20: 100, 12: 9000}, posted=60)  # lâu không đo lại: chưa biết, không phải 0
    add(conn, "4", {9: 100, 2: 800}, posted=60)  # đủ 7 ngày tính tới lần đo cuối của chính nó
    assert [one(conn, i, k=7)["gain"] for i in "1234"] == [2400, None, None, 700]


def test_only_videos_posted_in_the_period():
    conn = fresh_db()
    for video_id, days in (("1", 3), ("2", 20), ("3", 50)):
        add(conn, video_id, {0: 100}, posted=days)
    found = [{v["id"] for v in market.search(market.load(conn, k=k), {"moi": "1"})} for k in (7, 30)]
    assert found == [{"1"}, {"1", "2"}]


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


def test_tree_opens_pillar_then_angle_then_hook():
    conn = fresh_db()
    kinds = [("Khuyến mãi", "Giá và ưu đãi", "ưu đãi"), ("Kiến thức chăm sóc", "Sửa sai lầm", "câu hỏi"),
             ("Kiến thức chăm sóc", "Sửa sai lầm", "kể chuyện"), ("Kiến thức chăm sóc", "Nêu nỗi đau", "câu hỏi")]
    for i, (pillar, angle, hook) in enumerate(kinds):
        add(conn, str(i), {0: 100 * (i + 1)}, posted=3)
        analysed(conn, str(i), content_pillar=pillar, content_angle_group=angle, hook_type=hook)
    add(conn, "9", {0: 5}, posted=3)
    videos = market.load(conn)

    def shown(**f):
        return [(r["depth"], r["name"], r["videos"], r["gain"]) for r in market.tree(videos, f)]

    top = [(0, "Kiến thức chăm sóc", 3, 900), (0, "Khuyến mãi", 1, 100), (0, market.UNSORTED, 1, 5)]
    assert shown() == top
    angles = [(1, "Sửa sai lầm", 2, 500), (1, "Nêu nỗi đau", 1, 400)]
    assert shown(tru="Kiến thức chăm sóc") == [top[0], *angles, *top[1:]]
    f = {"tru": "Kiến thức chăm sóc", "goc": "Sửa sai lầm"}
    hooks = [(2, "kể chuyện", 1, 300), (2, "câu hỏi", 1, 200)]
    assert shown(**f) == [top[0], angles[0], *hooks, angles[1], *top[1:]]
    assert {v["id"] for v in market.search(videos, f)} == {"1", "2"}
    assert shown(tru=market.UNSORTED) == top  # chưa phân loại thì không có tầng dưới
    assert [v["id"] for v in market.search(videos, {"tru": market.UNSORTED})] == ["9"]
    assert {v["id"] for v in market.search(videos, {"sp": "dầu tẩy trang"})} == {"0", "1", "2", "3"}


def test_competitor_never_scanned_is_still_listed():
    conn = fresh_db()
    row = market.competitor_table(conn, [])[0]
    assert (row["username"], row["videos"], row["scanned"]) == ("a", 0, False)


def test_competitor_switched_off_stays_in_the_report_while_it_has_videos():
    conn = fresh_db()
    add(conn, "1", {4: 100, 0: 900})
    set_active(conn, "a", False)
    row = market.competitor_table(conn, market.load(conn))[0]
    assert (row["username"], row["active"], row["videos"]) == ("a", False, 1)
    assert market.competitor_table(conn, []) == []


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


def test_store_keeps_who_made_the_video_and_its_products():
    conn = fresh_db()
    add(conn, "1", {5: 10, 0: 20}, hasTikTokShopProduct=True)
    add(conn, "2", {0: 10}, "la")
    analysed(conn, "1")
    v = one(conn)
    assert (v["author_id"], v["author"], v["shop"]) == ("id-a", "Kênh a", True)
    assert v["products"] == ["Dầu tẩy trang"] and v["pillar"] == "Kiến thức chăm sóc"
    assert market.local_day(v["first"]) == TODAY - timedelta(days=5)  # ngày quét là lần đầu vào kho
    assert (one(conn, "2")["pillar"], one(conn, "2")["products"], one(conn, "2")["shop"]) == (None, [], None)
    assert [x["id"] for x in market.search(market.load(conn), {"tru": "Kiến thức chăm sóc"})] == ["1"]


def test_script_saved_before_pillars_existed_still_opens():
    conn = fresh_db()
    add(conn, "1", {0: 10})
    analysed(conn, "1")
    old = {k: v for k, v in ANALYSIS.items() if not k.startswith("content_")}
    conn.execute("UPDATE analyses SET result_json=?", (json.dumps(old),))
    assert (one(conn)["pillar"], one(conn)["angle_group"], one(conn)["angle"]) == (None, None, None)


def test_script_reads_as_one_text():
    text = market.script_text(ANALYSIS["scenes"]).splitlines()
    assert len(text) == 3 and text[0].startswith("0–3 giây, hook. Hình: Cận mặt. Lời: Da bạn")
    assert ".." not in market.script_text([ANALYSIS["scenes"][0] | {"speech": "Hết câu.", "on_screen_text": "MỚI"}])


def test_lift_compares_a_video_with_the_usual_level_of_its_own_channel():
    conn = fresh_db()
    for i in range(5):
        add(conn, f"a{i}", {0: 1000 + i}, posted=10)
    add(conn, "hay", {0: 5010}, posted=10)
    add(conn, "qc", {0: 900_000}, posted=10, isAd=True)  # view mua không làm mức thường cao lên
    add(conn, "cu", {0: 900_000}, posted=200)
    add(conn, "it", {0: 900_000}, "la")
    assert one(conn, "hay")["lift"] == pytest.approx(5010 / 1002)
    assert one(conn, "a0")["lift"] == pytest.approx(1000 / 1003)
    assert one(conn, "it")["lift"] is None  # kênh chưa đủ 5 video khác để so
    assert market.search(market.load(conn), {"xep": "lift", "kenh": "@a"})[0]["id"] in ("qc", "cu")

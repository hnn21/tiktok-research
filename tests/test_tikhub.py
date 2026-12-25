from datetime import timedelta

import httpx
import pytest

from tests.helpers import CHANNELS, GOOD, NOW, SETTINGS, FakeGemini, fresh_db, link
from tiktok_research.budget import SourceError, spent
from tiktok_research.collect import collect
from tiktok_research.intake import enqueue
from tiktok_research.pick import measure
from tiktok_research.process import process
from tiktok_research.sources import choose, with_source
from tiktok_research.tikhub import TikHubGateway, to_item

TIKHUB = SETTINGS.model_copy(update={"source": "tikhub"})
PRICE = 0.001


def aweme(video_id, username="a", days=5, views=100, **extra):
    return {
        "aweme_id": video_id, "desc": f"caption {video_id} #dhc",
        "create_time": int((NOW - timedelta(days=days)).timestamp()),
        "author": {"unique_id": username, "uid": "99", "nickname": f"Kênh {username}"}, "music": {"title": "nhạc"},
        "text_extra": [{"hashtag_name": "dhc"}, {"hashtag_name": ""}],
        "statistics": {"play_count": views, "digg_count": 5, "comment_count": 1,
                       "share_count": 2, "collect_count": 3},
        "video": {"duration": 18367, "play_addr_h264": {"url_list": ["https://cdn/1", "https://cdn/2"]}},
        "is_top": 0, **extra,
    }


class FakeTikHub:
    """Trả lời như api.tikhub.io; mỗi video hoặc kênh gắn với dữ liệu hoặc mã lỗi."""

    def __init__(self, **answers):
        self.answers, self.requests = answers, []

    def __call__(self, request):
        self.requests.append(request)
        asked = request.url.params
        answer = self.answers.get(asked.get("aweme_id") or asked.get("unique_id"), {})
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, int):
            return httpx.Response(answer, json={"detail": {"code": answer}})
        return httpx.Response(200, json={"code": 200, "data": answer})


def gateway(fake, saved=None):
    result = TikHubGateway("khoa", PRICE, httpx.Client(transport=httpx.MockTransport(fake)),
                           sleep=lambda _: None)
    if saved is not None:
        def fetch(url, target):
            saved.append(url)
            target.write_bytes(b"video")
        result.fetch_file = fetch
    return result


def one(video, username="a", **extra):
    return {"aweme_details": [aweme(video, username, **extra)]}


def test_video_is_read_like_the_other_source():
    item = to_item(aweme("1", "Hang.B", commerce_info={"ad_source": 1}, is_top=1))
    assert (item["id"], item["authorMeta"]["name"]) == ("1", "Hang.B")
    assert item["webVideoUrl"] == link("1", "Hang.B")
    assert (item["authorMeta"]["id"], item["authorMeta"]["nickName"]) == ("99", "Kênh Hang.B")
    assert item["videoMeta"]["duration"] == pytest.approx(18.367)
    assert (item["isAd"], item["isPinned"], item["isSlideshow"]) == (True, True, False)
    assert [h["name"] for h in item["hashtags"]] == ["dhc"]
    assert to_item(aweme("2", image_post_info={"images": []}))["isSlideshow"]


def test_channels_are_scanned_with_pages_and_without_pinned_videos():
    first = {"aweme_list": [aweme(str(i)) for i in range(1, 18)]
             + [aweme(str(i), is_top=1) for i in range(90, 93)], "has_more": 1, "max_cursor": 77}
    second = {"aweme_list": [aweme(str(i)) for i in range(20, 44)], "has_more": 1, "max_cursor": 88}
    fake = FakeTikHub(a=[first, second], own={"aweme_list": None})
    conn = fresh_db()
    failures = collect(conn, gateway(fake), TIKHUB, CHANNELS, NOW)
    assert list(failures) == ["own"]
    assert conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 40
    assert [r.url.params["max_cursor"] for r in fake.requests] == ["0", "77", "0"]
    assert fake.requests[0].headers["authorization"] == "Bearer khoa"
    assert spent(conn, "apify", NOW) == 0
    assert 3 * PRICE <= spent(conn, "tikhub", NOW) <= 4 * PRICE + 1e-9


def test_shop_video_is_downloaded_directly_and_measured_again(tmp_path):
    conn, saved = fresh_db(), []
    fake = FakeTikHub(**{"1": one("1", ad_aweme_source=1)})
    enqueue(conn, "1", link("1"), NOW)
    result = process(conn, gateway(fake, saved), FakeGemini(GOOD), TIKHUB, [], tmp_path, NOW)
    assert result["ok"] == 1 and saved == ["https://cdn/1"] and len(fake.requests) == 1
    fake.answers["1"] = one("1", views=900, ad_aweme_source=1)
    assert measure(conn, gateway(fake), TIKHUB, NOW + timedelta(days=1)) == 1
    assert [r[0] for r in conn.execute("SELECT views FROM snapshots ORDER BY scanned_at")] == [100, 900]
    assert conn.execute("SELECT is_ad FROM videos").fetchone()[0] == 1
    assert spent(conn, "tikhub", NOW) == pytest.approx(2 * PRICE)


def test_busy_service_is_tried_later_but_missing_video_is_final(tmp_path):
    conn = fresh_db()
    for video in ("1", "2"):
        enqueue(conn, video, link(video), NOW)
    fake = FakeTikHub(**{"1": 503, "2": {"aweme_details": []}})
    process(conn, gateway(fake), FakeGemini(GOOD), TIKHUB, [], tmp_path, NOW)
    states = {r["video_id"]: r["status"] for r in conn.execute("SELECT * FROM queue")}
    assert states == {"1": "waiting", "2": "waiting"}  # lượt chưa trọn vẹn thì chưa kết luận
    only = FakeTikHub(**{"2": {"aweme_details": []}})
    process(conn, gateway(only), FakeGemini(GOOD), TIKHUB, [], tmp_path, NOW + timedelta(hours=1))
    assert len(fake.requests) == 4  # 3 lần cho video lỗi, 1 lần cho video không còn
    row = conn.execute("SELECT * FROM queue WHERE video_id='2'").fetchone()
    assert row["status"] == "no_file" and "đã xóa" in row["reason"]


@pytest.mark.parametrize(("code", "text"), [(401, "TIKHUB_API_KEY"), (402, "hết tiền")])
def test_account_problem_stops_the_run_with_a_clear_reason(tmp_path, code, text):
    conn = fresh_db()
    enqueue(conn, "1", link("1"), NOW)
    with pytest.raises(SourceError, match=text):
        process(conn, gateway(FakeTikHub(**{"1": code})), FakeGemini(GOOD), TIKHUB, [], tmp_path, NOW)


def test_never_spends_more_than_allowed():
    fake = FakeTikHub(**{str(i): one(str(i)) for i in range(5)})
    result = gateway(fake).run(
        TIKHUB.data.video_actor, {"postURLs": [link(str(i)) for i in range(5)]}, 2 * PRICE)
    assert (len(result.items), result.status) == (2, "PARTIAL")
    assert result.usage_usd == pytest.approx(2 * PRICE)


def test_choice_is_remembered():
    conn = fresh_db()
    assert with_source(conn, SETTINGS).source == "apify"
    choose(conn, "tikhub")
    assert with_source(conn, SETTINGS).data == SETTINGS.tikhub
    with pytest.raises(ValueError):
        choose(conn, "khac")

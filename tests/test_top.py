import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from tests.helpers import GOOD, NOW, SETTINGS, FakeApify, FakeGemini, fresh_db, link
from tests.test_cli import make_app
from tests.test_tikhub import PRICE, aweme, gateway
from tiktok_research.budget import AccountProblem, spent
from tiktok_research.intake import enqueue
from tiktok_research.top import find_top, is_due, read_top

IDS = [str(7700000000000000100 + i) for i in range(20)]


def listing(ids):
    return {"entityInfos": [{"itemInfo": {"itemID": i}} for i in ids]}


class TopTikHub:
    """answers: câu trả lời cho từng lần hỏi bảng TOP, lần cuối lặp lại."""

    def __init__(self, *answers, missing=(), ads=()):
        self.ads = ads
        self.answers, self.missing, self.asked, self.read = list(answers), missing, [], []

    def __call__(self, request):
        if request.method == "POST":
            self.asked.append(json.loads(request.content))
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            if isinstance(answer, int):
                return httpx.Response(answer)
            return httpx.Response(200, json={"code": 200, "data": answer})
        video_id = request.url.params["aweme_id"]
        self.read.append(video_id)
        found = [] if video_id in self.missing else [
            aweme(video_id, "La.Nha", is_ads=video_id in self.ads, image_post_info={} if video_id != IDS[2] else {"images": [1]})]
        return httpx.Response(200, json={"code": 200, "data": {"aweme_details": found}})


def test_top_list_is_asked_for_vietnam_beauty_and_the_last_published_week():
    conn, fake = fresh_db(), TopTikHub({"entityInfos": []}, listing(IDS))
    assert is_due(conn, NOW)
    assert find_top(conn, gateway(fake), SETTINGS, NOW) == 20
    first, second = fake.asked
    assert (first["country_code"], first["content_label_ids"], first["period_dimension"]) == ("VN", "11002", 1)
    ends = [datetime.fromtimestamp(a["period_end_timestamp"], timezone.utc) for a in fake.asked]
    assert ends == [datetime(2027, 1, 10, tzinfo=timezone.utc), datetime(2027, 1, 3, tzinfo=timezone.utc)]
    rows = conn.execute("SELECT captured_on, period, rank, video_id FROM rankings ORDER BY rank").fetchall()
    assert rows[0][:] == ("2027-01-13", 7, 1, IDS[0]) and len(rows) == 20
    assert spent(conn, "apify", NOW) == 0 and spent(conn, "tikhub", NOW) >= 2 * PRICE
    assert is_due(conn, NOW)  # mới có danh sách, chưa đọc video


def test_ten_best_new_videos_are_chosen_and_all_numbers_kept():
    conn, fake = fresh_db(), TopTikHub({"code": 0, "data": listing(IDS)}, missing=IDS[1:2])
    enqueue(conn, IDS[0], link(IDS[0]), NOW)
    find_top(conn, gateway(fake), SETTINGS, NOW)
    assert read_top(conn, gateway(fake), SETTINGS, NOW) == 10
    chosen = [r[0] for r in conn.execute("SELECT video_id FROM queue WHERE part='top' ORDER BY rowid")]
    assert chosen == IDS[3:13]  # bỏ video đang chờ, video đã xóa và bài đăng dạng ảnh
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 19
    assert conn.execute("SELECT DISTINCT username, author_id FROM videos").fetchone()[:] == ("la.nha", "99")
    assert not is_due(conn, NOW) and is_due(conn, NOW + timedelta(days=7))


def test_ads_in_the_top_list_are_chosen_last():
    conn, fake = fresh_db(), TopTikHub(listing(IDS), ads=IDS[:12])
    find_top(conn, gateway(fake), SETTINGS, NOW)
    read_top(conn, gateway(fake), SETTINGS, NOW)
    chosen = [r[0] for r in conn.execute("SELECT video_id FROM queue ORDER BY rowid")]
    assert chosen == IDS[12:] + IDS[:2]


@pytest.mark.parametrize("answer, message", [({"entityInfos": []}, "chưa có bảng TOP"), (503, "chưa có bảng TOP")])
def test_empty_list_is_reported_and_can_be_tried_again(answer, message):
    conn = fresh_db()
    with pytest.raises(RuntimeError, match=message):
        find_top(conn, gateway(TopTikHub(answer)), SETTINGS, NOW)
    assert is_due(conn, NOW) and not conn.execute("SELECT 1 FROM rankings").fetchone()


def test_wrong_key_says_who_must_fix_it():
    with pytest.raises(RuntimeError) as error:
        find_top(fresh_db(), gateway(TopTikHub(401)), SETTINGS, NOW)
    assert isinstance(error.value.__cause__, AccountProblem) and "TIKHUB_API_KEY" in str(error.value)


def test_whole_part_runs_while_other_videos_come_from_apify(tmp_path):
    app = make_app(tmp_path, FakeGemini(GOOD))
    app.source, app.tikhub = FakeApify(), gateway(TopTikHub(listing(IDS)))
    app.run(("top", "top_pick", "process"), "top")
    assert app.conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 10
    app.run(("top", "top_pick", "process"), "top")  # cùng tuần thì không lấy lại
    assert app.conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 10
    assert app.conn.execute("SELECT COUNT(*) FROM runs WHERE step='top'").fetchone()[0] == 1

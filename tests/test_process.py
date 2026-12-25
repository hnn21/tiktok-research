import json
from datetime import timedelta

import pytest

from tests.helpers import ANALYSIS, GOOD, NOW, SETTINGS, FakeApify, FakeGemini, fresh_db, item, link
from tiktok_research.analyze import find_terms
from tiktok_research.budget import record
from tiktok_research.gateways import TemporaryAIError
from tiktok_research.intake import enqueue, redo
from tiktok_research.process import process, workable
from tiktok_research.schema import VideoAnalysis

TERMS = [("bác sĩ", "y tế"), ("điều trị", "thuốc")]
BUSY = TemporaryAIError("503")


def queued(*ids):
    conn = fresh_db()
    for video_id in ids:
        enqueue(conn, video_id, link(video_id, "la"), NOW)
    return conn


def run(conn, apify, gemini, folder, now=NOW):
    return process(conn, apify, gemini, SETTINGS, TERMS, folder, now)


def state(conn, video_id="1"):
    return conn.execute("SELECT * FROM queue WHERE video_id=?", (video_id,)).fetchone()


def test_terms_match_whole_words_in_any_unicode_form():
    decomposed = "Ba\u0301c si\u0303 khuyên"
    assert [t for t, _ in find_terms(decomposed, TERMS)] == ["bác sĩ"]
    assert find_terms("bác sĩnh", TERMS) == []


def test_new_video_is_stored_scene_by_scene_and_never_paid_twice(tmp_path):
    conn, apify, gemini = queued("1", "2"), FakeApify(), FakeGemini(GOOD)
    assert run(conn, apify, gemini, tmp_path) == {"ok": 2, "waiting": 0, "stuck": 0}
    assert conn.execute("SELECT COUNT(*) FROM scenes").fetchone()[0] == 6
    assert conn.execute("SELECT username FROM videos").fetchone()[0] == "la"
    enqueue(conn, "1", link("1"), NOW)
    run(conn, apify, gemini, tmp_path)
    assert (len(apify.inputs), len(gemini.prompts)) == (1, 2)


def test_ai_does_not_see_views_channel_or_source(tmp_path):
    conn, gemini = queued("1"), FakeGemini(GOOD)
    run(conn, FakeApify(details={"1": item("1", "kenhbimat", views=987654)}), gemini, tmp_path)
    data = json.loads(gemini.prompts[0].rsplit("\n", 1)[1])
    assert set(data) == {"caption", "hashtags", "duration_seconds"}
    assert "kenhbimat" not in gemini.prompts[0] and "987654" not in gemini.prompts[0]


def test_overload_retries_every_30_minutes_then_stops_after_five(tmp_path):
    conn, apify, gemini = queued("1"), FakeApify(), FakeGemini(BUSY)
    now = NOW
    for attempt in range(1, 6):
        run(conn, apify, gemini, tmp_path, now)
        assert state(conn)["attempts"] == attempt
        run(conn, apify, gemini, tmp_path, now + timedelta(minutes=29))
        assert len(gemini.prompts) == attempt
        now += timedelta(minutes=30)
    assert state(conn)["status"] == "error" and "5 lần" in state(conn)["reason"]
    run(conn, apify, gemini, tmp_path, now + timedelta(days=1))
    assert len(gemini.prompts) == 5 and len(apify.inputs) == 1  # file đã tải không tải lại


def shop_item(video_id="1"):
    return item(video_id, "la", views=920, errorCode="SHOP_VIDEO_MISSING_MEDIA",
                videoMeta={"duration": 14, "downloadAddr": None})


def test_shop_video_is_fetched_through_the_second_tool(tmp_path):
    conn = queued("1")
    apify = FakeApify(details={"1": shop_item()}, shop={"1": ["https://cdn/hong", "https://cdn/ok"]})
    assert run(conn, apify, FakeGemini(GOOD), tmp_path) == {"ok": 1, "waiting": 0, "stuck": 0}
    assert [r[0] for r in conn.execute("SELECT step FROM runs WHERE provider='apify'")] == [
        "download", "shop"]
    assert conn.execute("SELECT SUM(cost_usd) FROM runs WHERE provider='apify'").fetchone()[
        0] == pytest.approx(SETTINGS.apify.usd_per_download + SETTINGS.apify.usd_per_shop_video)


def test_shop_tool_down_is_tried_again_and_can_be_switched_off(tmp_path):
    conn = queued("1")
    apify = FakeApify(details={"1": shop_item()}, shop={"1": RuntimeError("mạng")})
    run(conn, apify, FakeGemini(GOOD), tmp_path)
    assert (state(conn)["status"], state(conn)["attempts"]) == ("waiting", 1)
    off = SETTINGS.model_copy(update={"apify": SETTINGS.apify.model_copy(update={"shop_actor": ""})})
    apify, later = FakeApify(details={"1": shop_item()}), NOW + timedelta(hours=1)
    process(conn, apify, FakeGemini(GOOD), off, TERMS, tmp_path, later)
    assert len(apify.inputs) == 1 and state(conn)["status"] == "no_file"


def test_shop_video_keeps_numbers_and_waits_for_a_file(tmp_path):
    shop = shop_item()
    conn = queued("1", "2")
    result = run(conn, FakeApify(details={"1": shop, "2": None}), FakeGemini(GOOD), tmp_path)
    assert result == {"ok": 0, "waiting": 0, "stuck": 2}
    assert conn.execute("SELECT views FROM snapshots").fetchone()[0] == 920
    assert "giỏ hàng" in state(conn, "1")["reason"]
    assert "đã xóa" in state(conn, "2")["reason"]


def test_broken_file_is_tried_again_later(tmp_path):
    conn = queued("1")
    run(conn, FakeApify(broken={"1"}), FakeGemini(GOOD), tmp_path)
    assert (state(conn)["status"], state(conn)["attempts"]) == ("waiting", 1)
    assert run(conn, FakeApify(), FakeGemini(GOOD), tmp_path, NOW + timedelta(hours=1))["ok"] == 1


def test_wrong_answer_is_asked_once_more_then_reported(tmp_path):
    conn, gemini = queued("1"), FakeGemini("{}", "{}", GOOD)
    assert run(conn, FakeApify(), gemini, tmp_path)["stuck"] == 1
    assert len(gemini.prompts) == 2 and state(conn)["status"] == "error"


def test_redo_keeps_the_old_version(tmp_path):
    conn = queued("1")
    run(conn, FakeApify(), FakeGemini(GOOD), tmp_path)
    redo(conn, "1", NOW)
    new = json.dumps({**ANALYSIS, "title": "Bản hai"}, ensure_ascii=False)
    run(conn, FakeApify(), FakeGemini(new), tmp_path)
    title = "json_extract(result_json,'$.title')"
    assert conn.execute(f"SELECT {title} FROM analyses").fetchall()[0][0] == "Bản hai"
    assert conn.execute(f"SELECT {title} FROM analysis_history").fetchone()[0] == ANALYSIS["title"]
    assert conn.execute("SELECT COUNT(*) FROM scenes").fetchone()[0] == 3


def test_monthly_limits_stop_before_calling(tmp_path):
    conn = queued("1", "2")
    room = 5 - SETTINGS.gemini.video_cost() * 1.5
    record(conn, "x", "gemini", NOW, 0, room)
    assert len(workable(conn, SETTINGS, tmp_path, NOW)) == 1
    record(conn, "x", "apify", NOW, 0, 4.999)
    assert workable(conn, SETTINGS, tmp_path, NOW) == []
    (tmp_path / "2.mp4").write_bytes(b"x")  # đã có file thì không cần tiền tải
    assert [r["video_id"] for r in workable(conn, SETTINGS, tmp_path, NOW)] == ["2"]


def test_unknown_category_becomes_other_and_local_terms_block_reuse(tmp_path):
    risky = json.dumps({
        **ANALYSIS, "category": "Xe máy", "lessons": ["Mời bác sĩ nói"],
    }, ensure_ascii=False)
    conn = queued("1")
    run(conn, FakeApify(), FakeGemini(risky), tmp_path)
    saved = VideoAnalysis.model_validate_json(
        conn.execute("SELECT result_json FROM analyses").fetchone()[0]
    )
    assert saved.category == "Khác"
    assert (saved.risks[0].level, saved.risks[0].reason) == ("không dùng", "y tế")


def test_wrong_key_stops_the_run_and_keeps_the_queue(tmp_path):
    from google.genai import errors

    denied = errors.ClientError(400, {"error": {"message": "API key not valid"}})
    conn = queued("1", "2")
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        run(conn, FakeApify(), FakeGemini(denied), tmp_path)
    assert (state(conn)["status"], state(conn)["attempts"]) == ("waiting", 0)


def test_each_part_only_works_on_its_own_videos(tmp_path):
    conn = fresh_db()
    for video_id, part in (("1", "kenh"), ("2", "top"), ("3", "link")):
        enqueue(conn, video_id, link(video_id), NOW, part)
    process(conn, FakeApify(), FakeGemini(GOOD), SETTINGS, TERMS, tmp_path, NOW, part="top")
    assert conn.execute("SELECT id, part FROM videos").fetchall()[0][:] == ("2", "top")
    assert {r[0] for r in conn.execute("SELECT video_id FROM queue")} == {"1", "3"}
    redo(conn, "2", NOW)  # bóc lại thì video vẫn thuộc phần cũ
    assert state(conn, "2")["part"] == "top"
    run(conn, FakeApify(), FakeGemini(GOOD), tmp_path)
    assert not conn.execute("SELECT 1 FROM queue").fetchone()


def test_pillar_and_angle_are_saved_with_the_script(tmp_path):
    conn, gemini = queued("1"), FakeGemini(GOOD)
    run(conn, FakeApify(), gemini, tmp_path)
    saved = json.loads(conn.execute("SELECT result_json FROM analyses").fetchone()[0])
    assert saved["content_pillar"] == "Kiến thức chăm sóc" and saved["content_angle"]
    assert "Review và trải nghiệm" in gemini.prompts[0]

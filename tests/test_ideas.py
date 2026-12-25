import json
from datetime import timedelta

import pytest

from tests.helpers import NOW, SETTINGS, FakeGemini, fresh_db
from tests.test_market import add, analysed
from tiktok_research.gateways import TemporaryAIError
from tiktok_research.ideas import get_script, latest_scripts, make_scripts, mark, sources, unmark

TERMS = [("bác sĩ", "y tế")]
RISK = {"level": "không dùng", "second": 1, "content": "Áo blouse", "reason": "y tế"}
CHECK = {**RISK, "level": "cần đối chiếu"}


def script(title="Hỏi về cặn", refs=("1", "2", "3"), speech="Còn cặn không?"):
    return {
        "title": title, "goal": "Chuyển đổi", "category": "Tẩy trang", "why": "Ba video cùng hỏi",
        "hook_b": "Bạn rửa đủ chưa?", "cta": "Xem giỏ hàng", "reference_video_ids": list(refs),
        "scenes": [{"start_second": 0, "end_second": 3, "role": "hook", "shot": "Cận bông",
                    "speech": speech, "on_screen_text": ""}],
    }


def answer(*scripts):
    return json.dumps({"scripts": scripts}, ensure_ascii=False)


SCRIPTS = answer(script())


def ready():
    conn = fresh_db()
    for i in "1234":
        add(conn, i, {0: 123456}, "kenhbimat")
        conn.execute("INSERT INTO rankings VALUES('2027-01-13',7,1,?)", (i,))
        analysed(conn, i, risks=[RISK] if i == "4" else [CHECK])
    return conn


def test_scripts_are_blind_filtered_and_linked():
    conn = ready()
    gateway = FakeGemini(answer(
        script(), script("Có từ cấm", speech="Bác sĩ khuyên"), script("Video lạ", refs=("99",)),
        script("Video có cờ", refs=("4",)), script("Không dẫn nguồn", refs=()),
        script("Hai video", refs=("1", "1", "2")),
    ))
    assert make_scripts(conn, gateway, SETTINGS, TERMS, NOW) == 2
    prompt = gateway.prompts[0]
    assert "123456" not in prompt and "kenhbimat" not in prompt and "TOP" not in prompt
    first, second = latest_scripts(conn)
    assert (first["title"], first["signal"]) == ("Hỏi về cặn", True)
    assert (second["reference_video_ids"], second["signal"]) == (["1", "2"], False)
    assert get_script(conn, first["id"])["title"] == "Hỏi về cặn"


def test_nothing_new_means_no_payment():
    conn = ready()
    gateway = FakeGemini(SCRIPTS)
    make_scripts(conn, gateway, SETTINGS, TERMS, NOW)
    assert make_scripts(conn, gateway, SETTINGS, TERMS, NOW + timedelta(days=1)) == 0
    assert len(gateway.prompts) == 1
    assert make_scripts(fresh_db(), gateway, SETTINGS, TERMS, NOW) == 0
    assert len(gateway.prompts) == 1


def test_failed_call_costs_nothing_and_can_run_again():
    conn = ready()
    with pytest.raises(TemporaryAIError):
        make_scripts(conn, FakeGemini(TemporaryAIError("503")), SETTINGS, TERMS, NOW)
    assert make_scripts(conn, FakeGemini(SCRIPTS), SETTINGS, TERMS, NOW) == 1


def test_marked_samples_are_studied_first_and_allow_writing_again():
    conn = ready()
    gateway = FakeGemini(SCRIPTS)
    make_scripts(conn, gateway, SETTINGS, TERMS, NOW)
    later = NOW + timedelta(days=1)
    mark(conn, "3", "Hook rõ, kenhbimat", later)
    mark(conn, "4", "", later)
    videos = sources(conn)
    assert [v["id"] for v in videos][0] == "3" and videos[0]["sample"]["note"] == "Hook rõ, kenhbimat"
    assert "4" not in [v["id"] for v in videos]  # có nội dung bị cấm thì đánh dấu vẫn không đưa cho AI
    assert make_scripts(conn, gateway, SETTINGS, TERMS, later + timedelta(days=1)) == 1
    assert "kenhbimat" not in gateway.prompts[-1]  # ghi chú của người dùng không gửi cho AI
    mark(conn, "3", "Sửa lý do", later)
    assert sources(conn)[0]["sample"]["note"] == "Sửa lý do"
    unmark(conn, "3")
    assert all(v["sample"] is None for v in sources(conn))

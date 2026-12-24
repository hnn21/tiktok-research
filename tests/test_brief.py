import json

from tests.helpers import ANALYSIS, NOW, SETTINGS, WEEK, FakeGemini
from tests.test_analyze import GOOD, TERMS, prepared, run
from tiktok_research.brief import make_brief


def idea(hook, *ids):
    return {"hook": hook, "scene": "Bàn trang điểm", "message": "Sạch", "cta": "giỏ hàng",
            "reference_video_ids": list(ids)}


BRIEF = json.dumps({
    "highlights": ["a", "b", "c"],
    "watch_reasons": [{"video_id": "90", "reason": "Hook rõ"}, {"video_id": "lạ", "reason": "x"}],
    "ideas": [idea("Hỏi về cặn", "90"), idea("Bác sĩ khuyên", "90"), idea("Bịa", "lạ"), idea("Trống")],
}, ensure_ascii=False)


def brief(conn, gateway):
    return make_brief(conn, gateway, SETTINGS, TERMS, [], WEEK, NOW)


def test_brief_drops_risky_or_unsupported_ideas_and_is_cached(tmp_path):
    conn = prepared(tmp_path)
    run(conn, FakeGemini(GOOD), tmp_path)
    gateway = FakeGemini(BRIEF)
    result = brief(conn, gateway)
    assert [i.hook for i in result.ideas] == ["Hỏi về cặn"]
    assert [w.video_id for w in result.watch_reasons] == ["90"]
    brief(conn, gateway)
    assert len(gateway.prompts) == 1
    assert "own" not in gateway.prompts[0]


def test_flagged_videos_never_reach_the_brief(tmp_path):
    conn = prepared(tmp_path)
    risk = [{"second": 1, "content": "áo blouse", "reason": "y tế"}]
    run(conn, FakeGemini(json.dumps({**ANALYSIS, "risks": risk})), tmp_path)
    gateway = FakeGemini(BRIEF)
    assert brief(conn, gateway) is None
    assert gateway.prompts == []

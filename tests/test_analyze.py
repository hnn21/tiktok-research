import json

from tests.helpers import ANALYSIS, NOW, SETTINGS, WEEK, FakeApify, FakeGemini
from tests.test_download import ready
from tiktok_research.analyze import analyze_week, find_terms
from tiktok_research.download import download_week
from tiktok_research.gateways import TemporaryAIError
from tiktok_research.schema import VideoAnalysis

GOOD = json.dumps(ANALYSIS, ensure_ascii=False)
TERMS = [("bác sĩ", "y tế"), ("điều trị", "thuốc")]


def prepared(tmp_path):
    conn = ready()
    download_week(conn, FakeApify(), SETTINGS, WEEK, 2, tmp_path, NOW)
    return conn


def run(conn, gateway, tmp_path):
    return analyze_week(conn, gateway, SETTINGS, TERMS, WEEK, tmp_path, NOW)


def test_terms_match_whole_words_in_any_unicode_form():
    decomposed = "Ba\u0301c si\u0303 khuyên"
    assert [t for t, _ in find_terms(decomposed, TERMS)] == ["bác sĩ"]
    assert find_terms("bác sĩnh", TERMS) == []


def test_analysis_is_blind_and_never_paid_twice(tmp_path):
    conn, gateway = prepared(tmp_path), FakeGemini(GOOD)
    assert run(conn, gateway, tmp_path)["ok"] == 4
    prompt_data = json.loads(gateway.prompts[0].rsplit("\n", 1)[1])
    assert set(prompt_data) == {"caption", "hashtags", "duration_seconds"}
    run(conn, gateway, tmp_path)
    assert len(gateway.prompts) == 4


def test_invalid_output_is_retried_once_then_marked(tmp_path):
    conn, gateway = prepared(tmp_path), FakeGemini("{}", "{}", GOOD)
    assert run(conn, gateway, tmp_path) == {"ok": 3, "invalid": 1, "deferred": 0}
    assert len(gateway.prompts) == 5


def test_overload_is_left_for_next_run(tmp_path):
    class Busy:
        def generate(self, *args):
            raise TemporaryAIError("503")

    conn = prepared(tmp_path)
    assert run(conn, Busy(), tmp_path)["deferred"] == 4
    assert run(conn, FakeGemini(GOOD), tmp_path)["ok"] == 4


def test_adds_local_compliance_flags(tmp_path):
    risky = json.dumps({**ANALYSIS, "hook_speech": "Bác sĩ khuyên"}, ensure_ascii=False)
    conn = prepared(tmp_path)
    run(conn, FakeGemini(risky), tmp_path)
    saved = conn.execute("SELECT result_json FROM analyses").fetchone()[0]
    assert VideoAnalysis.model_validate_json(saved).risks[0].reason == "y tế"

import json
import shutil

import pytest

from tests.helpers import NOW, ROOT, FakeApify, FakeGemini, item
from tiktok_research import probe


class CappedApify(FakeApify):
    def __init__(self, *results):
        super().__init__(*results)
        self.caps = []

    def run(self, actor, run_input, max_charge_usd):
        self.caps.append(max_charge_usd)
        return super().run(actor, run_input, max_charge_usd)


def found(video_id, days=2.0, **extra):
    return item(video_id, "la", days, textLanguage="vi", **extra)


@pytest.fixture
def run(monkeypatch, tmp_path):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APIFY_TOKEN", "x")
    monkeypatch.setenv("GEMINI_API_KEY", "x")

    def go(apify, *argv, gemini=None):
        monkeypatch.setattr(probe, "ApifyGateway", lambda token: apify)
        fake = gemini or FakeGemini('{"hook": "h", "summary": "s"}')
        monkeypatch.setattr(probe, "GeminiGateway", lambda key, model: fake)
        probe.main(list(argv))

    go.summary = lambda: json.loads(
        (tmp_path / "data/probe/summary.json").read_text(encoding="utf-8")
    )
    return go


def test_search_check_counts_each_condition():
    foreign = found("2") | {"textLanguage": "en"}
    old = found("3", days=8.5)
    no_fans = found("4")
    fans = found("1") | {"authorMeta": {"name": "la", "fans": 0}}
    assert probe.check_search([fans, foreign, old, no_fans], NOW) == {
        "items": 4, "vietnamese": 3, "last_7_days": 3, "both": 2, "views": 4, "fans": 1,
    }


def test_probe_searches_keywords_for_past_week_by_likes(run):
    apify = CappedApify([item("1")], [found("2")])
    run(apify, "A", "@b", "--keywords", "nước tẩy trang", "son dưỡng môi")
    search = apify.inputs[1]
    assert search["searchQueries"] == ["nước tẩy trang", "son dưỡng môi"]
    assert search["videoSearchDateFilter"] == "PAST_WEEK"
    assert search["videoSearchSorting"] == "MOST_LIKED"
    assert search["resultsPerPage"] == 10
    assert "proxyCountryCode" not in search
    assert run.summary()["search"]["items"] == 1


def test_probe_never_allows_more_than_sixty_cents(run):
    apify = CappedApify([item("1")], [found("2")])
    run(apify, "a", "b", "--keywords", "k1", "k2", "k3")
    assert len(apify.caps) == 3
    assert apify.caps[1] == 0.50  # Mức tối thiểu công cụ tìm kiếm của Apify chấp nhận.
    assert sum(apify.caps) == pytest.approx(0.60)


def test_retry_searches_only_with_country(run):
    apify = CappedApify([found("2")])
    run(apify, "--keywords", "k1", "k2", "--country", "VN")
    assert len(apify.inputs) == 1
    assert apify.inputs[0]["proxyCountryCode"] == "VN"


def test_costs_are_saved_even_if_gemini_fails(run):
    class Broken:
        def generate(self, *args):
            raise RuntimeError("hỏng")

    with pytest.raises(RuntimeError):
        run(CappedApify([item("1")], [found("2")]), "a", "b", "--keywords", "k", gemini=Broken())
    assert {"scan", "search", "download"} <= run.summary().keys()


@pytest.mark.parametrize("argv", [[], ["mot_kenh"], ["a", "b", "c"], ["--keywords", "1", "2", "3", "4"]])
def test_wrong_arguments_are_refused_before_paying(run, argv):
    apify = CappedApify()
    with pytest.raises(SystemExit):
        run(apify, *argv)
    assert apify.inputs == []

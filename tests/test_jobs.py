import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from tests.helpers import GOOD, FakeGemini
from tests.test_cli import make_app
from tests.test_ideas import SCRIPTS
from tiktok_research import jobs
from tiktok_research.budget import spent
from tiktok_research.db import connect, iso
from tiktok_research.pipeline import App, estimate


def test_only_one_of_many_simultaneous_starts_wins(tmp_path):
    path = tmp_path / "x.db"
    connect(path).close()

    def attempt(_):
        conn = connect(path)
        try:
            return jobs.start(conn, "w", "web")
        except jobs.JobBusy:
            return None
        finally:
            conn.close()

    with ThreadPoolExecutor(8) as pool:
        wins = [r for r in pool.map(attempt, range(8)) if r]
    assert len(wins) == 1


def test_second_run_is_refused_before_spending(tmp_path):
    app = make_app(tmp_path)
    jobs.start(app.conn, app.week, "web")
    with pytest.raises(jobs.JobBusy):
        app.weekly()
    assert app.source.inputs == []


def test_dead_job_is_released_but_live_one_is_not():
    conn = connect(":memory:")
    first = jobs.start(conn, "w", "web")
    jobs.sweep(conn, jobs.utcnow() + timedelta(seconds=110))
    assert jobs.current(conn)["id"] == first
    conn.execute(
        "UPDATE jobs SET heartbeat_at=?", (iso(jobs.utcnow() - timedelta(minutes=3)),)
    )
    conn.commit()
    assert jobs.start(conn, "w", "web") != first
    with pytest.raises(jobs.JobStopped):
        jobs.update(conn, first, "process", 1, 2)


def test_stop_finishes_current_video_and_run_can_continue(tmp_path):
    app = make_app(tmp_path)

    class StopAfterFirst(FakeGemini):
        def generate(self, *args):
            jobs.request_stop(app.conn)
            return super().generate(*args)

    app.gemini = StopAfterFirst(GOOD)
    app.weekly()
    assert jobs.recent(app.conn)[0]["status"] == "stopped"
    assert app.conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 1
    app.gemini = FakeGemini(GOOD, GOOD, SCRIPTS)
    app.weekly()
    assert not app.gemini.prompts[1:]  # vừa bấm dừng nên hàng chờ nghỉ 30 phút
    app.gemini = FakeGemini(GOOD, GOOD, SCRIPTS)
    app.now += timedelta(minutes=30)
    app.weekly()
    assert jobs.recent(app.conn)[0]["status"] == "done"
    assert app.conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 3


def test_failure_is_recorded_without_leaking_keys(tmp_path):
    app = make_app(tmp_path)
    (tmp_path / ".env").write_text("APIFY_TOKEN=bimat123\n", encoding="utf-8")

    class Broken:
        def run(self, *args, **kwargs):
            raise ConnectionError("https://x.test?token=bimat123")

    app.source = Broken()
    with pytest.raises(RuntimeError):
        app.weekly()
    job = jobs.recent(app.conn)[0]
    assert job["status"] == "failed"
    assert "bimat123" not in json.dumps(job)
    assert "bimat123" not in str([tuple(r) for r in app.conn.execute("SELECT * FROM runs")])


def test_job_cost_and_estimate_shrink_after_a_full_run(tmp_path):
    app = make_app(tmp_path)
    before = estimate(app.conn, app.settings, app.week, app.now)
    assert before.channels == 2
    app.weekly()
    after = estimate(app.conn, app.settings, app.week, app.now)
    assert after.channels == 0
    assert after.data < before.data
    total = spent(app.conn, "apify", app.now) + spent(app.conn, "gemini", app.now)
    assert jobs.recent(app.conn)[0]["cost"] == pytest.approx(total)


def test_env_file_is_read_again_without_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    app = make_app(tmp_path)
    app = App(tmp_path, app.now)
    with pytest.raises(RuntimeError, match="APIFY_TOKEN"):
        _ = app.source
    (tmp_path / ".env").write_text("APIFY_TOKEN=abc\n", encoding="utf-8")
    assert app.source

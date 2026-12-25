import shutil

from tests.helpers import GOOD, NOW, ROOT, FakeApify, FakeGemini, item
from tests.test_ideas import answer, script
from tiktok_research.pipeline import App

WEEK_SCRIPTS = answer(script(refs=("1", "7")))


def make_app(tmp_path, gemini=None):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    (tmp_path / "config/channels.csv").write_text(
        "username,group,product,limit\na,brand,tay_trang,\nown,dhc,tay_trang,\n",
        encoding="utf-8",
    )
    videos = [item("1", views=90_000, text='=HYPERLINK("x")<script>', isAd=True)]
    videos += [item(str(i), views=100 * i, days=4 + i / 10) for i in range(2, 8)]
    videos += [item("51", "own", views=77)]
    app = App(tmp_path, NOW)
    app.source = FakeApify(videos, details={"1": videos[0]})
    app.gemini = gemini or FakeGemini(GOOD, GOOD, GOOD, WEEK_SCRIPTS)
    return app


def count(app, table):
    return app.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_weekly_goes_from_channels_to_shooting_scripts(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    done = {r[0] for r in app.conn.execute("SELECT video_id FROM analyses")}
    assert done == {"1", "7", "51"}  # 2 video đối thủ tăng nhanh nhất, kể cả quảng cáo, và DHC
    assert (count(app, "queue"), count(app, "scenes"), count(app, "scripts")) == (0, 9, 1)
    assert len(app.gemini.prompts) == 4


def test_weekly_rerun_does_not_scan_or_analyse_again(tmp_path):
    app = make_app(tmp_path)
    app.weekly()
    app.weekly()
    assert (len(app.source.inputs), len(app.gemini.prompts)) == (2, 4)


def test_old_files_are_removed_but_scripts_stay(tmp_path):
    import os

    app = make_app(tmp_path)
    app.weekly()
    file = app.videos_dir / "1.mp4"
    assert file.exists()
    stamp = NOW.timestamp() - 31 * 86400
    os.utime(file, (stamp, stamp))
    app.weekly()
    assert not file.exists() and count(app, "analyses") == 3

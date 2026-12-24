from datetime import timedelta

from tests.helpers import CHANNELS, NOW, SETTINGS, WEEK, FakeApify, item
from tiktok_research.collect import collect
from tiktok_research.db import connect
from tiktok_research.score import VideoStat, bucket, fill_selection, load_stats, score_all

CFG = SETTINGS.select


def stat(video_id, views, age=5.0):
    return VideoStat(video_id, "a", "brand", NOW - timedelta(days=age), NOW, views, 30)


def test_age_buckets():
    assert [bucket(d) for d in (3, 7.9, 8, 30.9, 31, 90)] == [0, 0, 1, 1, 2, 2]


def test_score_excludes_the_video_itself_from_median():
    scored = score_all([stat("x", 500)] + [stat(str(i), 100) for i in range(5)], CFG)
    top = next(s for s in scored if s.stat.id == "x")
    assert (top.score, top.low_confidence) == (5, False)


def test_falls_back_to_all_ages_then_gives_up():
    mixed = [stat("x", 500)] + [stat(str(i), 100, age=20) for i in range(5)]
    assert next(s for s in score_all(mixed, CFG) if s.stat.id == "x").low_confidence
    assert score_all(mixed[:5], CFG) == []


def seeded():
    conn = connect(":memory:")
    videos = [item("90", views=900), item("80", views=800), item("70", views=700)]
    videos += [item(str(i), views=100, days=4 + i / 10) for i in range(8)]
    videos += [item("51", views=9000, isAd=True), item("52", views=9000, isPinned=True)]
    videos += [item("53", views=9000, days=1)]
    own = [item(f"9{i}0", "own", views=100) for i in range(6)] + [item("999", "own", views=999)]
    collect(conn, FakeApify(videos + own), SETTINGS, CHANNELS, NOW)
    return conn


def test_filters_ads_pinned_and_too_new():
    ids = {s.id for s in load_stats(seeded(), CFG, NOW)}
    assert not ids & {"51", "52", "53"}


def test_selection_limits_channel_excludes_dhc_and_pairs():
    conn = seeded()
    assert fill_selection(conn, WEEK, NOW, CFG) == 4
    rows = conn.execute("SELECT * FROM selections").fetchall()
    assert {r["video_id"] for r in rows if r["role"] == "outlier"} == {"90", "80"}
    assert {r["pair_id"] for r in rows if r["role"] == "control"} == {"90", "80"}
    assert fill_selection(conn, WEEK, NOW, CFG) == 0


def test_failed_outlier_is_replaced_and_its_control_dropped():
    conn = seeded()
    fill_selection(conn, WEEK, NOW, CFG)
    conn.execute("UPDATE selections SET status='failed' WHERE video_id='90'")
    fill_selection(conn, WEEK, NOW, CFG)
    active = {
        r["video_id"] for r in conn.execute(
            "SELECT video_id FROM selections WHERE role='outlier' AND status='active'"
        )
    }
    assert active == {"80", "70"}
    dropped = conn.execute("SELECT pair_id FROM selections WHERE status='dropped'").fetchall()
    assert [r["pair_id"] for r in dropped] == ["90"]

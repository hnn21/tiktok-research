import csv

import pytest

from tests.helpers import GOOD, FakeApify, FakeGemini
from tests.test_process import queued, run
from tiktok_research.review import export_review, score_review


def test_review_hides_ai_answers_and_scores_agreement(tmp_path):
    conn = queued("1", "2", "3", "4")
    run(conn, FakeApify(), FakeGemini(GOOD), tmp_path / "videos")
    path = tmp_path / "review.csv"
    export_review(conn, path, count=2)
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert all(r["hook_type"] == r["format"] == r["cta"] == "" for r in rows)
    with pytest.raises(ValueError, match="không hợp lệ"):
        score_review(conn, path)
    for row, hook in zip(rows, ("câu hỏi", "ưu đãi")):
        row.update(hook_type=hook, format="review", cta="giỏ hàng")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    result = score_review(conn, path)
    assert result["hook_type"] == 0.5
    assert result["overall"] == pytest.approx(5 / 6)
    with pytest.raises(FileExistsError):
        export_review(conn, path, count=2)

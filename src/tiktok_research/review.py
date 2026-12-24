"""Đo mức khớp giữa AI và người chấm trên 10 video."""

import csv
import random
import sqlite3
from pathlib import Path
from typing import get_args

from tiktok_research.schema import CTA, Format, Hook, VideoAnalysis

FIELDS = {"hook_type": Hook, "format": Format, "cta": CTA}


def export_review(conn: sqlite3.Connection, path: Path, count: int = 10, seed: int = 1) -> int:
    rows = conn.execute(
        "SELECT v.id, v.url FROM analyses a JOIN videos v ON v.id=a.video_id"
        " WHERE a.status='ok' ORDER BY v.id"
    ).fetchall()
    if len(rows) < count:
        raise ValueError(f"Cần {count} video đã phân tích, hiện có {len(rows)}")
    if path.exists():
        raise FileExistsError(f"{path} đã tồn tại, không ghi đè bài chấm")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["video_id", "url", *FIELDS])
        for row in random.Random(seed).sample(rows, count):
            # Dấu ' giữ nguyên ID dài khi mở bằng Excel.
            writer.writerow([f"'{row['id']}", row["url"], "", "", ""])
    guide = "\n".join(f"{name}: {', '.join(get_args(kind))}" for name, kind in FIELDS.items())
    path.with_suffix(".txt").write_text(guide, encoding="utf-8")
    return count


def score_review(conn: sqlite3.Connection, path: Path) -> dict[str, float]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("File chấm không có video nào")
    hits = dict.fromkeys(FIELDS, 0)
    for row in rows:
        video_id = row["video_id"].lstrip("'")
        saved = conn.execute(
            "SELECT result_json FROM analyses WHERE video_id=? AND status='ok'", (video_id,)
        ).fetchone()
        if saved is None:
            raise ValueError(f"Không tìm thấy kết quả AI của {video_id}")
        analysis = VideoAnalysis.model_validate_json(saved["result_json"])
        for name, kind in FIELDS.items():
            value = row[name].strip()
            if value not in get_args(kind):
                raise ValueError(f"{video_id}: giá trị {name} không hợp lệ: {value!r}")
            hits[name] += value == getattr(analysis, name)
    result = {name: n / len(rows) for name, n in hits.items()}
    result["overall"] = sum(hits.values()) / (len(rows) * len(FIELDS))
    return result

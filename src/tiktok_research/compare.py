import sqlite3
from collections import defaultdict
from dataclasses import dataclass

from tiktok_research.schema import VideoAnalysis


@dataclass(frozen=True)
class Pair:
    username: str
    outlier: VideoAnalysis
    control: VideoAnalysis


@dataclass(frozen=True)
class Finding:
    feature: str
    outliers: int
    controls: int
    pairs: int
    channels: int
    worth_trying: bool

    @property
    def difference(self) -> float:
        return (self.outliers - self.controls) / self.pairs


def features(a: VideoAnalysis) -> set[str]:
    result = {
        f"Hook: {a.hook_type}", f"Định dạng: {a.format}", f"CTA: {a.cta}",
        f"Âm thanh: {a.audio}",
    }
    result |= {f"Có đoạn: {s.kind}" for s in a.segments if s.kind != "khác"}
    if a.talking_head:
        result.add("Có người nói trước máy quay")
    if a.offer.strip():
        result.add("Có giá hoặc ưu đãi")
    if a.objections:
        result.add("Có xử lý phản đối")
    return result


def load_pairs(conn: sqlite3.Connection) -> list[Pair]:
    rows = conn.execute(
        """SELECT v.username, ao.result_json AS o, ac.result_json AS c
           FROM selections sc JOIN selections so ON so.video_id=sc.pair_id
           JOIN videos v ON v.id=so.video_id
           JOIN analyses ao ON ao.video_id=so.video_id AND ao.status='ok'
           JOIN analyses ac ON ac.video_id=sc.video_id AND ac.status='ok'
           WHERE sc.role='control' AND sc.status='active' AND so.status='active'"""
    )
    return [
        Pair(r["username"], VideoAnalysis.model_validate_json(r["o"]),
             VideoAnalysis.model_validate_json(r["c"]))
        for r in rows
    ]


def compare(pairs: list[Pair]) -> list[Finding]:
    outliers: dict[str, int] = defaultdict(int)
    controls: dict[str, int] = defaultdict(int)
    channels: dict[str, set[str]] = defaultdict(set)
    for pair in pairs:
        for name in features(pair.outlier):
            outliers[name] += 1
            channels[name].add(pair.username)
        for name in features(pair.control):
            controls[name] += 1
    total = len(pairs)
    findings = []
    for name in outliers.keys() | controls.keys():
        # So bằng số nguyên để 20 điểm phần trăm không bị lệch do số thực.
        enough_gap = (outliers[name] - controls[name]) * 5 >= total
        findings.append(
            Finding(
                name, outliers[name], controls[name], total, len(channels[name]),
                total >= 20 and outliers[name] >= 8 and len(channels[name]) >= 3
                and enough_gap,
            )
        )
    return sorted(findings, key=lambda f: (-f.worth_trying, -f.difference, f.feature))

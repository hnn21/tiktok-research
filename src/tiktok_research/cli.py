import argparse
import os
import sqlite3
import sys
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path

from dotenv import load_dotenv
from google.genai import errors
from pydantic import ValidationError

from tiktok_research.analyze import analyze_week
from tiktok_research.brief import make_brief
from tiktok_research.budget import ApifyError, BudgetExceeded
from tiktok_research.collect import collect
from tiktok_research.compare import compare, load_pairs
from tiktok_research.config import load_channels, load_settings, load_terms, week_of
from tiktok_research.db import connect
from tiktok_research.download import download_week, purge
from tiktok_research.gateways import ApifyGateway, GeminiGateway, TemporaryAIError
from tiktok_research.report import build_context, write_excel, write_html
from tiktok_research.review import export_review, score_review
from tiktok_research.score import fill_selection


def secret(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Thiếu {name}. Hãy điền vào file .env")
    return value


class App:
    def __init__(self, root: Path, now: datetime, week: str | None = None):
        self.root = root
        self.now = now
        self.week = week or week_of(now)
        self.settings = load_settings(root / "config/settings.toml")
        self.terms = load_terms(root / "config/compliance_terms.csv")
        self.videos_dir = root / "data/videos"
        self.notes: list[str] = []

    @cached_property
    def conn(self) -> sqlite3.Connection:
        return connect(self.root / "data/research.db")

    @cached_property
    def channels(self):
        return load_channels(self.root / "config/channels.csv")

    @cached_property
    def apify(self):
        return ApifyGateway(secret("APIFY_TOKEN"))

    @cached_property
    def gemini(self):
        return GeminiGateway(secret("GEMINI_API_KEY"), self.settings.gemini.model)

    def collect(self, force: bool = False) -> None:
        failures = collect(
            self.conn, self.apify, self.settings, self.channels, self.now, force
        )
        print(f"Quét xong, {len(failures)} kênh lỗi: {', '.join(failures) or 'không có'}")

    def score(self) -> None:
        added = fill_selection(self.conn, self.week, self.now, self.settings.select)
        print(f"Đã chọn thêm {added} video")
        for r in self.conn.execute(
            "SELECT s.role, s.score, v.username, v.url FROM selections s"
            " JOIN videos v ON v.id=s.video_id WHERE s.week=? AND s.status='active'"
            " ORDER BY s.role DESC, s.score DESC", (self.week,),
        ):
            print(f"{r['role']:8} {r['score']:6.2f}  @{r['username']}  {r['url']}")

    def download(self) -> None:
        result = {"failed": 0, "skipped": 0}
        try:
            for _ in range(2):  # Vòng hai tải video thay thế cho video lỗi.
                result = download_week(
                    self.conn, self.apify, self.settings, self.week,
                    len(self.channels), self.videos_dir, self.now,
                )
                print(f"Tải video: {result}")
                if not result["failed"]:
                    break
                fill_selection(self.conn, self.week, self.now, self.settings.select)
        except (ApifyError, BudgetExceeded) as exc:
            self.notes.append(f"Chưa tải đủ video: {exc}")
        if result["skipped"]:
            self.notes.append(f"{result['skipped']} video chưa tải để giữ ngân sách quét.")

    def analyze(self) -> None:
        try:
            result = analyze_week(
                self.conn, self.gemini, self.settings, self.terms, self.week,
                self.videos_dir, self.now,
            )
            print(f"Phân tích: {result}")
        except BudgetExceeded as exc:
            self.notes.append(f"Dừng phân tích vì chạm trần: {exc}")

    def compare(self) -> None:
        for f in compare(load_pairs(self.conn)):
            label = "ĐÁNG THỬ" if f.worth_trying else "quan sát"
            print(f"{label:9} {f.outliers}/{f.pairs} so với {f.controls}/{f.pairs}  {f.feature}")

    def report(self) -> None:
        findings = compare(load_pairs(self.conn))
        brief = None
        try:
            brief = make_brief(
                self.conn, self.gemini, self.settings, self.terms, findings,
                self.week, self.now,
            )
        except (BudgetExceeded, TemporaryAIError, ValidationError, errors.APIError) as exc:
            self.notes.append(f"Chưa viết được phần tổng hợp ({type(exc).__name__}).")
        if brief and len(brief.ideas) < 3:
            self.notes.append(f"Chỉ có {len(brief.ideas)} ý tưởng đạt điều kiện tuân thủ.")
        context = build_context(
            self.conn, self.settings, self.week, self.now, findings, brief, self.notes
        )
        base = self.root / "reports" / f"tiktok-{self.week}"
        write_html(context, base.with_suffix(".html"))
        write_excel(context, base.with_suffix(".xlsx"))
        for note in self.notes:
            print(f"Lưu ý: {note}")
        print(f"Báo cáo: {base}.html và {base}.xlsx")

    def weekly(self) -> None:
        purge(self.videos_dir, self.settings.retention.video_days, self.now)
        self.collect()
        self.score()
        self.download()
        self.analyze()
        self.report()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ttr")
    parser.add_argument("--week", help="Ví dụ 2026-W53; mặc định là tuần này")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("collect").add_argument("--force", action="store_true")
    for name in ("score", "download", "analyze", "compare", "report", "weekly"):
        commands.add_parser(name)
    for name in ("review-export", "review-score"):
        commands.add_parser(name).add_argument("path", type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    try:
        app = App(Path.cwd(), datetime.now(timezone.utc), args.week)
        if args.command == "collect":
            app.collect(args.force)
        elif args.command == "review-export":
            print(f"Đã xuất {export_review(app.conn, args.path)} video để chấm")
        elif args.command == "review-score":
            for name, value in score_review(app.conn, args.path).items():
                print(f"{name}: {value:.0%}")
        else:
            getattr(app, args.command)()
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"Dừng: {exc}", file=sys.stderr)
        return 1
    return 0

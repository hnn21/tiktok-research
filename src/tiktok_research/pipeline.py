"""Các bước của một lượt quét. Web và lệnh ttr cùng dùng lớp này."""

import os
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
from pathlib import Path

from dotenv import dotenv_values
from google.genai import errors
from pydantic import ValidationError

from tiktok_research import jobs
from tiktok_research.analyze import analyze_week
from tiktok_research.brief import make_brief
from tiktok_research.budget import ApifyError, BudgetExceeded, spent
from tiktok_research.channels import active_channels, import_csv
from tiktok_research.collect import collect, scan_plan
from tiktok_research.compare import compare, load_pairs
from tiktok_research.config import Settings, load_settings, load_terms, week_of
from tiktok_research.db import connect, iso
from tiktok_research.download import download_week, pending, purge
from tiktok_research.experiments import import_excel
from tiktok_research.gateways import ApifyGateway, GeminiGateway, TemporaryAIError
from tiktok_research.report import build_context, save_report, write_excel, write_html
from tiktok_research.score import fill_selection

STEPS = {
    "collect": "Quét kênh", "score": "Chọn video", "download": "Tải video",
    "analyze": "Phân tích", "report": "Viết báo cáo",
}
KEYS = ("APIFY_TOKEN", "GEMINI_API_KEY")


def database_path(root: Path) -> Path:
    return root / "data/research.db"


def secrets_from(root: Path) -> dict[str, str]:
    """Đọc lại mỗi lần, để IT điền .env xong không phải mở lại app."""
    saved = dotenv_values(root / ".env")
    return {k: (saved.get(k) or os.environ.get(k) or "").strip() for k in KEYS}


def prepare(root: Path, conn: sqlite3.Connection) -> list[str]:
    """Nhập dữ liệu cũ một lần. Trả về thông báo cho người dùng."""
    messages = []
    if count := import_csv(conn, root / "config/channels.csv"):
        messages.append(f"Đã nhập {count} kênh từ channels.csv.")
    try:
        if count := import_excel(conn, root / "reports"):
            messages.append(f"Đã nhập {count} thử nghiệm từ Excel.")
    except PermissionError:
        messages.append("Chưa nhập được sheet Thử nghiệm vì file Excel đang mở.")
    return messages


@dataclass(frozen=True)
class Estimate:
    channels: int
    videos: int
    apify: float
    gemini: float
    apify_left: float
    gemini_left: float

    @property
    def apify_blocked(self) -> bool:
        return self.apify > self.apify_left

    @property
    def gemini_blocked(self) -> bool:
        return self.gemini > self.gemini_left


def estimate(
    conn: sqlite3.Connection, settings: Settings, week: str, videos_dir: Path, now: datetime
) -> Estimate:
    a, g = settings.apify, settings.gemini
    plan = scan_plan(conn, settings, active_channels(conn), week)
    results = sum(limit * len(names) for limit, names in plan.items())
    chosen, waiting = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(video_id NOT IN (SELECT video_id FROM analyses)), 0)"
        " FROM selections WHERE week=? AND status='active'", (week,),
    ).fetchone()
    used = conn.execute(
        "SELECT COUNT(*) FROM analyses WHERE created_at LIKE ?", (iso(now)[:7] + "%",)
    ).fetchone()[0]
    room = max(0, g.max_videos_per_month - used)
    new = max(0, 2 * settings.select.max_outliers - chosen)
    videos = min(waiting + new, room)
    downloads = min(len(pending(conn, week, videos_dir)) + new, room)
    has_brief = conn.execute("SELECT 1 FROM briefs WHERE week=?", (week,)).fetchone()
    per_video = g.cost(45 * g.tokens_per_second, g.expected_output_tokens)
    brief = 0 if has_brief else g.cost(15_000, g.expected_output_tokens)
    return Estimate(
        channels=sum(len(n) for n in plan.values()), videos=videos,
        apify=results * a.usd_per_result + downloads * a.usd_per_download,
        gemini=videos * per_video + brief,
        apify_left=max(0.0, a.monthly_cap_usd - spent(conn, "apify", now)),
        gemini_left=max(0.0, g.monthly_cap_usd - spent(conn, "gemini", now)),
    )


class App:
    def __init__(self, root: Path, now: datetime, week: str | None = None):
        self.root = root
        self.now = now
        self.week = week or week_of(now)
        self.settings = load_settings(root / "config/settings.toml")
        self.terms = load_terms(root / "config/compliance_terms.csv")
        self.videos_dir = root / "data/videos"
        self.notes: list[str] = []
        self.job_id: int | None = None

    @cached_property
    def conn(self) -> sqlite3.Connection:
        conn = connect(database_path(self.root))
        self.notes += prepare(self.root, conn)
        return conn

    def _secret(self, name: str) -> str:
        value = secrets_from(self.root)[name]
        if not value:
            raise RuntimeError(f"Thiếu {name}. Hãy điền vào file .env")
        return value

    @cached_property
    def apify(self):
        return ApifyGateway(self._secret("APIFY_TOKEN"))

    @cached_property
    def gemini(self):
        return GeminiGateway(self._secret("GEMINI_API_KEY"), self.settings.gemini.model)

    def _redact(self, text: str) -> str:
        for value in secrets_from(self.root).values():
            if value:
                text = text.replace(value, "***")
        return text

    def _progress(self, step: str, stoppable: bool = True) -> jobs.Progress:
        def report(done: int, total: int) -> None:
            if self.job_id is None:
                return
            jobs.update(self.conn, self.job_id, step, done, total)
            if stoppable:
                jobs.check_stop(self.conn, self.job_id)

        return report

    def run(
        self, steps: Sequence[str], source: str, job_id: int | None = None,
        force: bool = False,
    ) -> None:
        """Chạy các bước dưới khóa chung; lượt thứ hai bị từ chối trước khi tốn phí."""
        self.job_id = job_id or jobs.start(self.conn, self.week, source)
        try:
            with jobs.Heartbeat(database_path(self.root), self.job_id):
                for step in steps:
                    self._progress(step)(0, 0)
                    if step == "collect":
                        self.collect(force)
                    else:
                        getattr(self, step)()
            jobs.finish(self.conn, self.job_id, "done", self.notes)
        except jobs.JobStopped as exc:
            jobs.finish(self.conn, self.job_id, "stopped", self.notes, str(exc))
        except Exception as exc:
            message = self._redact(str(exc)) or type(exc).__name__
            jobs.finish(self.conn, self.job_id, "failed", self.notes, message)
            raise
        finally:
            self.job_id = None

    def weekly(self, source: str = "ttr", job_id: int | None = None) -> None:
        self.run(tuple(STEPS), source, job_id)

    def collect(self, force: bool = False) -> None:
        channels = active_channels(self.conn)
        if not channels:
            raise ValueError("Chưa có kênh nào đang theo dõi")
        purge(self.videos_dir, self.settings.retention.video_days, self.now)
        failures = {}
        if scan_plan(self.conn, self.settings, channels, week_of(self.now), force):
            failures = collect(
                self.conn, self.apify, self.settings, channels, self.now, force
            )
        print(f"Quét xong, {len(failures)} kênh lỗi: {', '.join(failures) or 'không có'}")

    def score(self) -> None:
        added = fill_selection(self.conn, self.week, self.now, self.settings.select)
        print(f"Đã chọn thêm {added} video")

    def download(self) -> None:
        count = len(active_channels(self.conn))
        result = {"failed": 0, "skipped": 0}
        # Đã trả tiền tải thì phải lưu xong file, nên bước này không dừng giữa chừng.
        progress = self._progress("download", stoppable=False)
        try:
            for _ in range(2):  # Vòng hai tải video thay thế cho video lỗi.
                if not pending(self.conn, self.week, self.videos_dir):
                    break
                result = download_week(
                    self.conn, self.apify, self.settings, self.week, count,
                    self.videos_dir, self.now, progress,
                )
                print(f"Tải video: {result}")
                if not result["failed"]:
                    break
                fill_selection(self.conn, self.week, self.now, self.settings.select)
        except (ApifyError, BudgetExceeded) as exc:
            self.notes.append(f"Chưa tải đủ video: {self._redact(str(exc))}")
        if result["skipped"]:
            self.notes.append(
                f"{result['skipped']} video chưa tải để giữ hạn mức tháng cho các lần quét sau."
            )

    def analyze(self) -> None:
        waiting = self.conn.execute(
            "SELECT 1 FROM selections WHERE week=? AND status='active'"
            " AND video_id NOT IN (SELECT video_id FROM analyses)", (self.week,),
        ).fetchone()
        if not waiting:
            return
        try:
            result = analyze_week(
                self.conn, self.gemini, self.settings, self.terms, self.week,
                self.videos_dir, self.now, self._progress("analyze"),
            )
            print(f"Phân tích: {result}")
        except BudgetExceeded as exc:
            self.notes.append(f"Dừng phân tích vì chạm trần: {exc}")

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
        save_report(self.conn, context)
        base = self.root / "reports" / f"tiktok-{self.week}"
        write_html(context, base.with_suffix(".html"))
        try:
            write_excel(self.conn, context, base.with_suffix(".xlsx"))
        except RuntimeError as exc:
            # Web vẫn xem và tải được báo cáo, nên file đang mở không làm hỏng lượt chạy.
            self.notes.append(str(exc))
        print(f"Báo cáo: {base}.html và {base}.xlsx")

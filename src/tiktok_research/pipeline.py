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

from tiktok_research import ideas, jobs
from tiktok_research.budget import BudgetExceeded, spent
from tiktok_research.channels import active_channels, import_csv
from tiktok_research.collect import collect, scan_plan
from tiktok_research.config import Settings, load_settings, load_terms, week_of
from tiktok_research.db import backup_weekly, connect
from tiktok_research.experiments import import_excel
from tiktok_research.gateways import ApifyGateway, GeminiGateway, TemporaryAIError
from tiktok_research.pick import forget_unused, measure, pick, quota
from tiktok_research.process import ai_room, postpone, process, purge
from tiktok_research.sources import with_source
from tiktok_research.tikhub import TikHubGateway
from tiktok_research.top import SIZE, find_top, is_due, read_top

STEPS = {
    "collect": "Quét kênh", "pick": "Chọn video", "process": "Tải và bóc kịch bản",
    "ideas": "Viết kịch bản đề xuất",
}
LABELS = STEPS | {
    "top": "Lấy bảng TOP ngành", "top_pick": "Đọc và chọn video TOP", "measure": "Đo lại view",
}
# Ba phần của Lấy dữ liệu. Mỗi phần chỉ bóc video do chính phần đó đưa vào.
PARTS = {
    "kenh": ("collect", "pick", "process"), "top": ("top", "top_pick", "process"),
    "link": ("process",),
}
KEYS = ("APIFY_TOKEN", "TIKHUB_API_KEY", "GEMINI_API_KEY")


def database_path(root: Path) -> Path:
    return root / "data/research.db"


def secrets_from(root: Path) -> dict[str, str]:
    """Đọc lại mỗi lần, để IT điền .env xong không phải mở lại app."""
    saved = dotenv_values(root / ".env")
    return {k: (saved.get(k) or os.environ.get(k) or "").strip() for k in KEYS}


def missing_keys(root: Path, settings: Settings, part: str = "") -> list[str]:
    """Khóa còn thiếu cho nguồn dữ liệu đang chọn và Gemini; phần TOP luôn cần thêm TikHub."""
    saved = secrets_from(root)
    needed = [settings.data.key, "GEMINI_API_KEY"]
    if part == "top":
        needed.append(settings.tikhub.key)
    return [k for k in dict.fromkeys(needed) if not saved[k]]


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
    backup_weekly(database_path(root))
    return messages


@dataclass(frozen=True)
class Estimate:
    channels: int
    videos: int
    data: float
    gemini: float
    data_left: float
    gemini_left: float

    @property
    def data_blocked(self) -> bool:
        return self.data > self.data_left

    @property
    def gemini_blocked(self) -> bool:
        return self.gemini > self.gemini_left


def estimate(
    conn: sqlite3.Connection, settings: Settings, week: str, now: datetime, part: str = "kenh"
) -> Estimate:
    """Chi phí tối đa nếu bấm Chạy ở một phần."""
    a, g = settings.data, settings.gemini
    plan: dict[int, list[str]] = {}
    scan, more = 0.0, 0
    if part == "kenh":
        plan = scan_plan(conn, settings, active_channels(conn), week)
        scan = sum(limit * len(names) for limit, names in plan.items()) * a.usd_per_result
        more = sum(quota(conn, settings, now))
    elif part == "top" and is_due(conn, now):
        t = settings.tikhub
        scan = SIZE * (t.usd_per_result + t.usd_per_lookup)
        more = settings.select.top_per_week
    waiting = conn.execute(
        "SELECT COUNT(*) FROM queue WHERE status='waiting' AND part=?", (part,)).fetchone()[0]
    videos = min(waiting + more, ai_room(conn, settings, now))
    return Estimate(
        channels=sum(len(n) for n in plan.values()), videos=videos,
        data=scan + videos * a.usd_per_download,
        gemini=videos * g.video_cost(),
        data_left=max(0.0, a.monthly_cap_usd - spent(conn, settings.source, now)),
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
        self.part: str | None = None  # None: bóc video của cả ba phần

    @cached_property
    def conn(self) -> sqlite3.Connection:
        conn = connect(database_path(self.root))
        self.notes += prepare(self.root, conn)
        self.settings = with_source(conn, self.settings)
        return conn

    def _secret(self, name: str) -> str:
        value = secrets_from(self.root)[name]
        if not value:
            raise RuntimeError(f"Thiếu {name}. Hãy điền vào file .env")
        return value

    @cached_property
    def source(self):
        """Cổng tới nguồn dữ liệu đang chọn."""
        _ = self.conn  # Lựa chọn nằm trong cơ sở dữ liệu nên phải mở trước.
        data = self.settings.data
        if self.settings.source == "tikhub":
            return TikHubGateway(self._secret(data.key), data.usd_per_lookup)
        return ApifyGateway(self._secret(data.key))

    @cached_property
    def tikhub(self):
        """Cổng TikHub cho bảng TOP, kể cả khi nguồn đang chọn là Apify."""
        _ = self.conn
        data = self.settings.tikhub
        return TikHubGateway(self._secret(data.key), data.usd_per_lookup)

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
        part = source.removeprefix("auto-")
        self.part = part if part in PARTS else None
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
            postpone(self.conn, self.now)  # Không để hàng chờ tự chạy lại ngay sau khi bấm dừng.
            jobs.finish(self.conn, self.job_id, "stopped", self.notes, str(exc))
        except Exception as exc:
            postpone(self.conn, self.now)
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
        forget_unused(self.conn, self.settings.retention.unused_days, self.now)
        failures = {}
        if scan_plan(self.conn, self.settings, channels, week_of(self.now), force):
            failures = collect(
                self.conn, self.source, self.settings, channels, self.now, force
            )
        print(f"Quét xong, {len(failures)} kênh lỗi: {', '.join(failures) or 'không có'}")

    def pick(self) -> None:
        print(f"Đã chọn thêm {pick(self.conn, self.settings, self.now)} video")

    def top(self) -> None:
        if is_due(self.conn, self.now):
            print(f"Bảng TOP có {find_top(self.conn, self.tikhub, self.settings, self.now)} video")

    def top_pick(self) -> None:
        if is_due(self.conn, self.now):
            print(f"Đã chọn {read_top(self.conn, self.tikhub, self.settings, self.now)} video TOP")

    def process(self) -> None:
        # Tải và bóc xong video nào lưu video đó, nên dừng giữa chừng không mất phần đã trả tiền.
        result = process(
            self.conn, self.source, self.gemini, self.settings, self.terms, self.videos_dir,
            self.now, self._progress("process"), self.part,
        )
        print(f"Bóc kịch bản: {result}")
        if result["waiting"]:
            self.notes.append(f"{result['waiting']} video sẽ tự thử lại sau 30 phút.")
        if result["stuck"]:
            self.notes.append(f"{result['stuck']} video cần xem lại ở Lấy dữ liệu, mục Video đang chờ.")

    def ideas(self) -> None:
        try:
            count = ideas.make_scripts(
                self.conn, self.gemini, self.settings, self.terms, self.now
            )
            print(f"Đã viết {count} kịch bản đề xuất")
        except (BudgetExceeded, TemporaryAIError, ValidationError, errors.APIError) as exc:
            self.notes.append(f"Chưa viết được kịch bản đề xuất ({type(exc).__name__}).")

    def measure(self) -> None:
        self.notes.append(f"Đã đo lại {measure(self.conn, self.source, self.settings, self.now)} video.")

import csv
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

VN = timezone(timedelta(hours=7))


class ApifySettings(BaseModel):
    profile_actor: str
    video_actor: str
    monthly_cap_usd: float = Field(gt=0)
    usd_per_result: float = Field(gt=0)
    usd_per_download: float = Field(gt=0)
    results_per_channel: int = Field(gt=0)
    first_results_per_channel: int = Field(gt=0)


class GeminiSettings(BaseModel):
    model: str
    monthly_cap_usd: float = Field(gt=0)
    input_usd_per_million: float = Field(gt=0)
    output_usd_per_million: float = Field(gt=0)
    tokens_per_second: int = Field(gt=0)
    expected_output_tokens: int = Field(gt=0)
    max_videos_per_month: int = Field(gt=0)
    prompt_version: str

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens * self.input_usd_per_million
            + output_tokens * self.output_usd_per_million
        ) / 1_000_000


class SelectSettings(BaseModel):
    min_age_days: int
    max_age_days: int
    min_peers: int
    outlier_score: float
    control_min: float
    control_max: float
    max_outliers: int
    max_per_channel: int


class RetentionSettings(BaseModel):
    video_days: int


class Settings(BaseModel):
    apify: ApifySettings
    gemini: GeminiSettings
    select: SelectSettings
    retention: RetentionSettings


class Channel(BaseModel):
    username: str = Field(min_length=1)
    group: Literal["brand", "creator", "dhc"]
    product: str
    limit: int | None = Field(default=None, gt=0)


def load_settings(path: Path) -> Settings:
    return Settings.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def load_channels(path: Path) -> list[Channel]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        channels = [
            Channel(
                username=row["username"].strip().lstrip("@").lower(),
                group=row["group"].strip().lower(),
                product=row["product"].strip(),
                limit=int(row["limit"]) if (row.get("limit") or "").strip() else None,
            )
            for row in csv.DictReader(f)
        ]
    names = [c.username for c in channels]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"Kênh bị trùng: {', '.join(duplicates)}")
    if not channels:
        raise ValueError("channels.csv chưa có kênh nào")
    return channels


def load_terms(path: Path) -> list[tuple[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [(r["term"].strip(), r["reason"].strip()) for r in csv.DictReader(f)]


def week_of(now: datetime) -> str:
    year, week, _ = now.astimezone(VN).isocalendar()
    return f"{year}-W{week:02d}"

"""Định dạng số, tiền và giờ theo cách đọc của người Việt."""

from datetime import datetime

from tiktok_research.config import VN


def num(value: float | None) -> str:
    return "–" if value is None else f"{value:,.0f}".replace(",", ".")


def dec(value: float | None) -> str:
    return "–" if value is None else f"{value:.1f}".replace(".", ",")


def pct(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:.2f}%".replace(".", ",")


def usd(value: float | None) -> str:
    return "–" if value is None else f"${value:.2f}".replace(".", ",")


def moment(value: str | None) -> str:
    return (
        datetime.fromisoformat(value).astimezone(VN).strftime("%d/%m/%Y %H:%M") if value else "–"
    )


def day(value: str | None) -> str:
    return datetime.fromisoformat(value).strftime("%d/%m/%Y") if value else "–"


FILTERS = {"num": num, "dec": dec, "pct": pct, "usd": usd, "moment": moment, "day": day}

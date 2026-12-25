"""Định dạng số, tiền và giờ theo cách đọc của người Việt."""

from datetime import date, datetime

from tiktok_research.config import VN


def num(value: float | None) -> str:
    return "–" if value is None else f"{value:,.0f}".replace(",", ".")


def dec(value: float | None) -> str:
    return "–" if value is None else f"{value:.1f}".replace(".", ",")


def pct(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:.2f}%".replace(".", ",")


def usd(value: float | None) -> str:
    if value is not None and 0 < value < 0.005:
        return "dưới $0,01"
    return "–" if value is None else f"${value:.2f}".replace(".", ",")


def moment(value: str | None) -> str:
    return (
        datetime.fromisoformat(value).astimezone(VN).strftime("%d/%m/%Y %H:%M") if value else "–"
    )


def day(value: str | None) -> str:
    return datetime.fromisoformat(value).strftime("%d/%m/%Y") if value else "–"


def vnday(value: date | datetime) -> str:
    if isinstance(value, datetime):
        value = value.astimezone(VN)
    return value.strftime("%d/%m/%Y")


def seconds(value: float | None) -> str:
    return "–" if value is None else f"{value:g}".replace(".", ",")


FILTERS = {"vnday": vnday, "seconds": seconds, "num": num, "dec": dec, "pct": pct, "usd": usd, "moment": moment, "day": day}

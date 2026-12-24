from datetime import date
from urllib.parse import urlparse


class FormError(ValueError):
    """Lỗi nhập liệu theo từng trường, để hiện ngay cạnh trường đó."""

    def __init__(self, errors: dict[str, str]):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


def is_tiktok_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    return parsed.scheme == "https" and (host == "tiktok.com" or host.endswith(".tiktok.com"))


def whole_number(value: str) -> int | None:
    """Nhận 1200, 1.200 hoặc 1,200; chuỗi rỗng là chưa có số."""
    text = value.strip()
    if not text:
        return None
    for mark in (".", ","):
        head, *groups = text.split(mark)
        if groups and head.isdigit() and len(head) <= 3 and all(
            len(g) == 3 and g.isdigit() for g in groups
        ):
            text = head + "".join(groups)
            break
    if not text.isascii() or not text.isdigit() or len(text) > 15:
        raise ValueError("Nhập số nguyên từ 0 trở lên, ví dụ 1200")
    return int(text)


def iso_date(value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError("Ngày không hợp lệ") from None

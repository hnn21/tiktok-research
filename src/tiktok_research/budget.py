import sqlite3
from datetime import datetime

from tiktok_research.config import Settings
from tiktok_research.db import iso
from tiktok_research.gateways import ActorResult


class BudgetExceeded(RuntimeError):
    pass


class SourceError(RuntimeError):
    """Nguồn dữ liệu (Apify hoặc TikHub) không chạy được."""


class AccountProblem(RuntimeError):
    """Khóa sai hoặc hết tiền: thử lại cũng vô ích, người dùng phải xử lý."""


def spent(conn: sqlite3.Connection, provider: str, now: datetime) -> float:
    return conn.execute(
        "SELECT COALESCE(SUM(cost_usd), 0) FROM runs WHERE provider=? AND at LIKE ?",
        (provider, iso(now)[:7] + "%"),
    ).fetchone()[0]


def ensure(
    conn: sqlite3.Connection, provider: str, estimate: float, cap: float, now: datetime
) -> None:
    used = spent(conn, provider, now)
    if used + estimate > cap:
        raise BudgetExceeded(
            f"{provider}: đã dùng ${used:.2f}, cần thêm ${estimate:.2f}, trần ${cap:.2f}"
        )


def record(
    conn: sqlite3.Connection, step: str, provider: str, now: datetime,
    results: int, cost: float, error: str | None = None,
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO runs(step, provider, at, results, cost_usd, error)"
            " VALUES(?,?,?,?,?,?)",
            (step, provider, iso(now), results, cost, error),
        )


def reserve(
    conn: sqlite3.Connection, step: str, provider: str, estimate: float, cap: float,
    now: datetime,
) -> int:
    """Ghi mức ước tính trước khi gọi, để tắt máy giữa chừng vẫn không sót chi phí."""
    ensure(conn, provider, estimate, cap, now)
    with conn:
        return conn.execute(
            "INSERT INTO runs(step, provider, at, results, cost_usd, state, job_id)"
            " VALUES(?,?,?,0,?,'reserved',(SELECT id FROM jobs WHERE status='running'))",
            (step, provider, iso(now), estimate),
        ).lastrowid


def settle(
    conn: sqlite3.Connection, run_id: int, results: int, cost: float,
    error: str | None = None,
) -> None:
    with conn:
        conn.execute(
            "UPDATE runs SET results=?, cost_usd=?, error=?, state='final' WHERE id=?",
            (results, cost, error, run_id),
        )


def run_actor(
    conn: sqlite3.Connection, gateway, settings: Settings, step: str, actor: str,
    run_input: dict, expected: int, unit_usd: float, now: datetime,
) -> ActorResult:
    """Gọi nguồn dữ liệu trong trần tháng và luôn ghi chi phí theo mức thận trọng."""
    estimate = expected * unit_usd
    remaining = settings.data.monthly_cap_usd - spent(conn, settings.source, now)
    run_id = reserve(
        conn, step, settings.source, estimate, settings.data.monthly_cap_usd, now
    )
    try:
        result = gateway.run(actor, run_input, max_charge_usd=remaining)
    except Exception as exc:
        # Không biết đã bị tính bao nhiêu nên giữ nguyên mức ước tính.
        # Chỉ lưu loại lỗi: nội dung lỗi mạng có thể chứa khóa trong đường link.
        settle(conn, run_id, 0, estimate, type(exc).__name__)
        raise SourceError(f"{settings.data.label} lỗi ở bước {step}: {exc}") from exc
    cost = max(result.usage_usd, len(result.items) * unit_usd)
    error = None if result.status == "SUCCEEDED" else f"Trạng thái {result.status}"
    settle(conn, run_id, len(result.items), cost, error)
    return result

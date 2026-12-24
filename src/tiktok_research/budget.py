import sqlite3
from datetime import datetime

from tiktok_research.config import Settings
from tiktok_research.db import iso
from tiktok_research.gateways import ActorResult


class BudgetExceeded(RuntimeError):
    pass


class ApifyError(RuntimeError):
    pass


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


def run_actor(
    conn: sqlite3.Connection, gateway, settings: Settings, step: str, actor: str,
    run_input: dict, expected: int, unit_usd: float, now: datetime,
) -> ActorResult:
    """Chạy Apify trong trần tháng và luôn ghi chi phí theo mức thận trọng."""
    estimate = expected * unit_usd
    cap = settings.apify.monthly_cap_usd
    ensure(conn, "apify", estimate, cap, now)
    remaining = cap - spent(conn, "apify", now)
    try:
        result = gateway.run(actor, run_input, max_charge_usd=remaining)
    except Exception as exc:
        # Không biết đã bị tính bao nhiêu nên ghi đủ mức ước tính.
        record(conn, step, "apify", now, 0, estimate, str(exc))
        raise ApifyError(f"Apify lỗi ở bước {step}: {exc}") from exc
    cost = max(result.usage_usd, len(result.items) * unit_usd)
    error = None if result.status == "SUCCEEDED" else f"Trạng thái {result.status}"
    record(conn, step, "apify", now, len(result.items), cost, error)
    return result

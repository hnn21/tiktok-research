from datetime import timedelta

import pytest

from tests.helpers import NOW, SETTINGS
from tiktok_research.budget import SourceError, BudgetExceeded, ensure, record, run_actor, spent
from tiktok_research.db import connect


def test_budget_counts_only_current_month_and_provider():
    conn = connect(":memory:")
    record(conn, "x", "apify", NOW, 1, 4.0)
    record(conn, "x", "gemini", NOW, 1, 9.0)
    record(conn, "x", "apify", NOW - timedelta(days=20), 1, 9.0)
    assert spent(conn, "apify", NOW) == 4
    ensure(conn, "apify", 1.0, 5.0, NOW)
    with pytest.raises(BudgetExceeded):
        ensure(conn, "apify", 1.01, 5.0, NOW)


def test_failed_run_is_charged_at_estimate():
    class Broken:
        def run(self, *args, **kwargs):
            raise ConnectionError("mất mạng")

    conn = connect(":memory:")
    with pytest.raises(SourceError):
        run_actor(conn, Broken(), SETTINGS, "collect", "actor", {}, 10, 0.005, NOW)
    assert spent(conn, "apify", NOW) == pytest.approx(0.05)

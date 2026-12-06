"""CR v3.4 §4.2 — rentang periode demand (dasar perhitungan kelengkapan variabel eksternal)."""
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from app.repositories.demand_history_repository import SqlDemandHistoryRepository


def _session(row):
    s = MagicMock()
    result = MagicMock()
    result.one.return_value = row
    s.execute = AsyncMock(return_value=result)
    return s


@pytest.mark.asyncio
async def test_period_range_min_max():
    s = _session((date(2024, 1, 1), date(2025, 12, 1)))
    assert await SqlDemandHistoryRepository(s).period_range() == (date(2024, 1, 1), date(2025, 12, 1))
    sql = str(s.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "min(demand_history.period)" in sql and "max(demand_history.period)" in sql


@pytest.mark.asyncio
async def test_period_range_kosong():
    s = _session((None, None))
    assert await SqlDemandHistoryRepository(s).period_range() == (None, None)


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect()))


@pytest.mark.asyncio
async def test_list_unnormalized_dan_normalized_keys():
    s = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = ["row"]
    result.all.return_value = [("u1", "A", date(2024, 1, 1))]
    s.execute = AsyncMock(return_value=result)
    s.flush = AsyncMock()
    repo = SqlDemandHistoryRepository(s)

    assert await repo.list_unnormalized() == ["row"]
    assert "EXTRACT(day FROM demand_history.period) !=" in _sql(s.execute.await_args.args[0])
    assert await repo.normalized_keys() == {("u1", "A", date(2024, 1, 1))}
    assert "EXTRACT(day FROM demand_history.period) =" in _sql(s.execute.await_args.args[0])
    await repo.flush()
    s.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_coverage_by_product_code():
    # CR v3.6 §5 — jumlah periode unik & periode terakhir per kode produk
    s = MagicMock()
    result = MagicMock()
    result.all.return_value = [("A", 14, date(2026, 10, 1))]
    s.execute = AsyncMock(return_value=result)

    assert await SqlDemandHistoryRepository(s).coverage_by_product_code() == {"A": (14, date(2026, 10, 1))}
    sql = _sql(s.execute.await_args.args[0])
    assert "count(DISTINCT demand_history.period)" in sql
    assert "GROUP BY demand_history.product_code" in sql


@pytest.mark.asyncio
async def test_list_for_product_satu_baris_per_periode_upload_terbaru():
    # 7 Des 2026 (pilihan A) — urut waktu upload, lalu dedupe per periode (bukan dijumlah)
    from types import SimpleNamespace

    old = SimpleNamespace(period=date(2024, 1, 1), actual=100, planning=105, forecast_existing=None,
                          product_code="KBYBB 200", upload_session_id="kby")
    new = SimpleNamespace(period=date(2024, 1, 1), actual=103, planning=None, forecast_existing=None,
                          product_code="YD03", upload_session_id="yd")
    s = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = [old, new]
    s.execute = AsyncMock(return_value=result)

    [row] = await SqlDemandHistoryRepository(s).list_for_product("p1", "YD03")
    assert (row.actual, row.planning) == (103, 105)
    sql = _sql(s.execute.await_args.args[0])
    assert "JOIN upload_sessions" in sql and "ORDER BY upload_sessions.created_at" in sql

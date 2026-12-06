"""
DemandHistoryRepository (v3.0) — akses tabel `demand_history` (docs/ARCHITECTURE.md §4).
"""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.demand_history import DemandHistory
from app.models.upload_session import UploadSession
from app.services.demand_rows import DemandRow, latest_per_period


class SqlDemandHistoryRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def bulk_add(self, rows: list[DemandHistory]) -> int:
        self._session.add_all(rows)
        await self._session.flush()
        return len(rows)

    async def period_range(self):
        """(periode demand pertama, terakhir) lintas produk; (None, None) bila kosong."""
        result = await self._session.execute(select(func.min(DemandHistory.period), func.max(DemandHistory.period)))
        first, last = result.one()
        return first, last

    async def list_unnormalized(self) -> list[DemandHistory]:
        """Baris dengan periode bukan tanggal 1 (data sebelum CR v3.4 §4.1)."""
        result = await self._session.execute(
            select(DemandHistory).where(func.extract("day", DemandHistory.period) != 1).order_by(DemandHistory.period)
        )
        return list(result.scalars().all())

    async def normalized_keys(self) -> set[tuple]:
        """(upload_session_id, product_code, period) untuk baris yang sudah tanggal 1."""
        result = await self._session.execute(
            select(DemandHistory.upload_session_id, DemandHistory.product_code, DemandHistory.period).where(
                func.extract("day", DemandHistory.period) == 1
            )
        )
        return {(str(sid), code, period) for sid, code, period in result.all()}

    async def flush(self) -> None:
        await self._session.flush()

    async def list_by_upload_session(self, session_id: str) -> list[DemandHistory]:
        """Seluruh baris demand dari satu upload — detail upload (7 Des 2026)."""
        result = await self._session.execute(
            select(DemandHistory)
            .where(DemandHistory.upload_session_id == session_id)
            .order_by(DemandHistory.product_code, DemandHistory.period)
        )
        return list(result.scalars().all())

    async def list_for_product(self, product_id: str, product_code: str) -> list[DemandRow]:
        """Histori demand satu produk — cocokkan lewat id ATAU code (id bisa null,
        pola RECONCILIATION #14). SATU baris per periode (7 Des 2026): beberapa upload untuk
        periode sama → `latest_per_period` (actual upload terbaru, bukan dijumlah). Terurut
        per periode; hasil bukan objek ORM (baris asli tidak tersentuh)."""
        result = await self._session.execute(
            select(DemandHistory)
            .join(UploadSession, UploadSession.id == DemandHistory.upload_session_id)
            .where(
                (DemandHistory.product_id == product_id)
                | (DemandHistory.product_code == product_code)
            )
            .order_by(UploadSession.created_at, UploadSession.id, DemandHistory.period)
        )
        return latest_per_period(result.scalars().all())

    async def coverage_by_product_code(self) -> dict[str, tuple[int, object]]:
        """{product_code: (jumlah periode unik, periode terakhir)} — CR v3.6 §5."""
        result = await self._session.execute(
            select(
                DemandHistory.product_code,
                func.count(DemandHistory.period.distinct()),
                func.max(DemandHistory.period),
            ).group_by(DemandHistory.product_code)
        )
        return {code: (n, last) for code, n, last in result.all()}

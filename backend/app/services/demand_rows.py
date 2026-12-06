"""
Satu baris demand per periode untuk satu produk (7 Des 2026, pilihan A user — RECONCILIATION
§"Histori Demand Satu Baris per Periode").

Produk bisa ter-link ke beberapa upload untuk periode yang sama (upload ulang / file berbeda kode
yang ter-link lewat `product_id`). Engine menjumlah actual per periode, jadi tanpa aturan ini
histori menjadi 2–3×. Aturan:
  - actual            = baris upload TERBARU (input diurutkan upload lama → baru);
  - planning, forecast_existing = upload terbaru yang MENGISI kolom itu (upload tanpa kolom
    planning tidak menghapus planning upload sebelumnya).
Hasil = objek baru (bukan ORM) — baris `demand_history` asli tidak pernah diubah (AGENTS.md §6).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class DemandRow:
    period: date
    actual: Decimal
    planning: Decimal | None
    forecast_existing: Decimal | None
    product_code: str
    upload_session_id: object


def latest_per_period(rows) -> list[DemandRow]:
    """`rows` urut upload lama → baru; hasil urut periode, satu baris per periode."""
    merged: dict[date, DemandRow] = {}
    for r in rows:
        prev = merged.get(r.period)
        merged[r.period] = DemandRow(
            period=r.period,
            actual=r.actual,
            planning=r.planning if r.planning is not None else (prev.planning if prev else None),
            forecast_existing=(
                r.forecast_existing if r.forecast_existing is not None
                else (prev.forecast_existing if prev else None)
            ),
            product_code=r.product_code,
            upload_session_id=r.upload_session_id,
        )
    return [merged[p] for p in sorted(merged)]

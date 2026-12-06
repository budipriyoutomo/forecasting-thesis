"""
StockProjectionService (Fase 11.6, 30 Oktober 2026) — tahap 3 alur thesis: proyeksi stok
material per periode horizon & utilisasi gudang (REVISI_V2 §3.2/§3.3, Keputusan #1/#3).

Per periode t:
  pre      = opening − usage
  order    = KEDATANGAN = OrderPolicy.order_qty(pre) — bila pre ≤ ROP: qty sesuai `order_qty_policy`
             (n × EOQ | order-up-to), else 0. ROP & qty pesan dari SUMBER TUNGGAL
             `reorder_service` (baris `reorder_recommendations` run ini, Fase 11.9 v3.3),
             jadi identik dengan tabel Reorder untuk stok yang sama.
             ASUMSI: pesanan tiba di periode yang sama (lead time < 1 periode bulanan) —
             batasan penelitian thesis. Sejak 20 Nov 2026 input kedatangan manual/upload
             (`material_receipts`) dihapus: kedatangan = pesanan ini; `receipt_qty` = NULL
             (deprecated, RECONCILIATION §"Kedatangan Material = Hasil Hitungan ROP").
             Override planner (Fase 11.14, skenario `proposed` saja): pesanan periode
             PERTAMA = qty override yang berlaku untuk (run, material) — keputusan "pesan
             sekarang" — periode berikutnya kembali ke kebijakan sistem.
  ending   = max(0, pre + order);  shortage = max(0, −(pre + order))
  opening[t+1] = ending[t]
  utilisasi = Σ stok material satu GRUP ÷ kapasitas grup × 100% (stok awal & stok akhir).
             Sejak 19 Nov 2026 kapasitas gudang material dicatat per grup material
             (`materials.category`); setiap material di grup memperlihatkan utilisasi
             grup yang sama. Yang dijumlahkan hanya material yang diproyeksikan di run ini.

Dua skenario (Keputusan #3): `proposed` — pemakaian = forecast ForecastIQ × BOM;
`baseline` — pemakaian = planning perusahaan × BOM pada periode yang sama; 7 Des 2026: bila
planning periode horizon tidak ada (praktis selalu, karena upload wajib `actual`), dipakai planning
bulan kalender yang sama dari tahun terakhir yang tersedia (`planning_for_horizon`). Produk tanpa
planning untuk salah satu bulan horizon tetap dilewati. Kapasitas melebihi → flag, bukan error (#17).

Fase 11.17: adjust kapasitas (SS & Buffer) hanya untuk skenario `proposed`; `baseline` memakai
kebijakan pesan SISTEM (`system_policy_from_rec`). `compute_for_run` menghitung tanpa menyimpan
(dipakai simulasi usulan adjust, `capacity_adjustment_service`).
"""
from dataclasses import dataclass
from datetime import date

import pandas as pd

from app.models.stock_projection import StockProjection
from app.services.bom_service import BomLine, breakdown_requirements_series
from app.services.reorder_service import OrderPolicy, order_policy_from_rec, system_policy_from_rec
from app.services.warehouse_service import material_group_key
from app.utils.exceptions import ForecastRunNotFoundError

SCENARIOS = ("proposed", "baseline")


@dataclass
class ProjectionRow:
    opening_qty: float
    usage_qty: float
    order_qty: float
    ending_qty: float
    shortage_qty: float
    utilization_opening_pct: float | None
    utilization_ending_pct: float | None
    is_within_capacity: bool | None


def planning_for_horizon(planning: dict[date, float], periods: list[date]) -> list[float] | None:
    """Deret planning existing untuk periode horizon (7 Des 2026). Per periode: planning bulan
    yang sama (tahun & bulan) bila ada; else planning bulan kalender yang sama dari tahun
    TERAKHIR sebelumnya yang tersedia (upload wajib `actual`, jadi planning horizon praktis tak
    pernah ada). Satu bulan horizon tanpa planning di tahun mana pun → None (produk dilewati)."""
    by_month: dict[tuple[int, int], float] = {(d.year, d.month): float(v) for d, v in planning.items()}
    series = []
    for p in periods:
        years = [y for (y, m) in by_month if m == p.month and y <= p.year]
        if not years:
            return None
        series.append(by_month[(max(years), p.month)])
    return series


def _util(qty: float, capacity: float | None) -> float | None:
    return qty / capacity * 100 if capacity else None


def project_stock(
    opening, usage, policy: OrderPolicy | None, capacity, first_order: float | None = None
) -> list[ProjectionRow]:
    """`policy` None (material tanpa rekomendasi reorder) → tidak pernah memesan.
    `first_order` (override planner) menggantikan pesanan periode pertama."""
    rows: list[ProjectionRow] = []
    stock = float(opening)
    cap = float(capacity) if capacity else None
    for t, use in enumerate(usage):
        start = stock
        pre = start - float(use)
        if t == 0 and first_order is not None:
            order = float(first_order)
        else:
            order = policy.order_qty(pre) if policy is not None else 0.0
        after = pre + order
        ending, shortage = max(0.0, after), max(0.0, -after)
        rows.append(
            ProjectionRow(
                opening_qty=start,
                usage_qty=float(use),
                order_qty=order,
                ending_qty=ending,
                shortage_qty=shortage,
                utilization_opening_pct=_util(start, cap),
                utilization_ending_pct=_util(ending, cap),
                is_within_capacity=(ending <= cap) if cap else None,
            )
        )
        stock = ending
    return rows


def apply_group_capacity(
    projections: dict[str, list[ProjectionRow]],
    group_of: dict[str, str | None],
    capacity_by_group: dict[str, float],
) -> None:
    """Isi utilisasi & flag kapasitas per periode dari TOTAL stok anggota grup (in place).
    Material tanpa grup / grup tanpa kapasitas → utilisasi None (tak bisa dibandingkan)."""
    members: dict[str, list[list[ProjectionRow]]] = {}
    for material_id, rows in projections.items():
        key = group_of.get(material_id)
        if key and capacity_by_group.get(key):
            members.setdefault(key, []).append(rows)
    for key, groups in members.items():
        cap = float(capacity_by_group[key])
        for t in range(max(len(rows) for rows in groups)):
            period_rows = [rows[t] for rows in groups if t < len(rows)]
            opening = sum(r.opening_qty for r in period_rows)
            ending = sum(r.ending_qty for r in period_rows)
            for r in period_rows:
                r.utilization_opening_pct = _util(opening, cap)
                r.utilization_ending_pct = _util(ending, cap)
                r.is_within_capacity = ending <= cap


class StockProjectionService:
    def __init__(
        self, projection_repo, forecast_repo, reorder_repo, boms, demand_repo, products, warehouse_configs,
        stock, reorder_service=None, factory=StockProjection, overrides=None, materials=None,
    ):
        self._repo = projection_repo
        self._forecast = forecast_repo
        self._reorder = reorder_repo
        self._boms = boms
        self._demand = demand_repo
        self._products = products
        self._configs = warehouse_configs
        self._stock = stock
        self._reorder_service = reorder_service
        self._factory = factory
        self._overrides = overrides  # Fase 11.14 — OverrideService (qty override per material)
        self._materials = materials  # 19 Nov 2026 — grup material (category) untuk kapasitas

    async def generate_for_run(self, user_id: str, run_id: str) -> list:
        rows = await self.compute_for_run(user_id, run_id)
        await self._repo.replace_for_run(str(run_id), rows)
        return rows

    async def capacity_context(self) -> tuple[dict, dict]:
        """({material_id: kunci grup | None}, {kunci grup: kapasitas}) — grup yang unit anggotanya
        tidak cocok dengan uom kapasitas dilewati (utilisasi "—")."""
        materials = await self._materials.list() if self._materials else []
        group_of = {str(m.id): material_group_key(getattr(m, "category", None)) for m in materials}
        units_of_group: dict[str, set[str]] = {}
        for m in materials:
            key, unit = group_of[str(m.id)], getattr(m, "unit", None)
            if key and unit:
                units_of_group.setdefault(key, set()).add(unit.strip().upper())
        capacity_by_group = {}
        for c in await self._configs.list():
            if getattr(c, "item_type", "product") != "material_group":
                continue
            key, uom = material_group_key(c.material_group), getattr(c, "uom", None)
            # Unit anggota diubah setelah kapasitas dibuat → tidak bisa dijumlahkan: utilisasi "—".
            if uom and units_of_group.get(key, set()) - {uom.strip().upper()}:
                continue
            capacity_by_group[key] = float(c.capacity_qty)
        return group_of, capacity_by_group

    async def compute_for_run(
        self, user_id: str, run_id: str, recs: list | None = None, scenarios: tuple = SCENARIOS
    ) -> list:
        """Proyeksi TANPA menyimpan. `recs` None → rekomendasi tersimpan run ini (dibuat dulu
        bila belum ada); list → rekomendasi di memori (simulasi adjust kapasitas)."""
        run = await self._require_run(user_id, run_id)
        periods, forecast_series, planning_series, bom_lines = await self._series(run_id)
        if not periods:
            return []

        if recs is None:
            recs = await self._reorder.list_by_run(run_id)
            if not recs and self._reorder_service is not None:
                recs = await self._reorder_service.generate_for_run(user_id, run_id)
        recs = {str(r.material_id): r for r in recs}

        group_of, capacity_by_group = await self.capacity_context()
        opening = await self._stock.latest_stock(as_of=periods[0])
        overrides = await self._overrides.reorder_qty_by_material(run_id) if self._overrides else {}

        rows = []
        for scenario, product_series in (("proposed", forecast_series), ("baseline", planning_series)):
            if not product_series or scenario not in scenarios:
                continue
            projections: dict[str, list[ProjectionRow]] = {}
            for material_id, usage in breakdown_requirements_series(product_series, bom_lines).items():
                usage = (usage + [0.0] * len(periods))[: len(periods)]
                rec = recs.get(material_id)
                if rec is None:
                    policy = None
                elif scenario == "proposed":
                    policy = order_policy_from_rec(rec)
                else:  # baseline = kondisi perusahaan: tanpa adjust kapasitas (Fase 11.17)
                    policy = system_policy_from_rec(rec)
                override = overrides.get(material_id) if scenario == "proposed" else None
                projections[material_id] = project_stock(
                    opening.get(material_id, (None, 0.0))[1], usage, policy, None,
                    first_order=override[0] if override else None,
                )
            apply_group_capacity(projections, group_of, capacity_by_group)
            for material_id, projected in projections.items():
                group_capacity = capacity_by_group.get(group_of.get(material_id))
                for period, p in zip(periods, projected):
                    rows.append(
                        self._factory(
                            run_id=run.id, material_id=material_id, scenario=scenario, period=period,
                            opening_qty=p.opening_qty, receipt_qty=None, usage_qty=p.usage_qty,
                            order_qty=p.order_qty, ending_qty=p.ending_qty, shortage_qty=p.shortage_qty,
                            capacity_qty=group_capacity,
                            utilization_opening_pct=p.utilization_opening_pct,
                            utilization_ending_pct=p.utilization_ending_pct,
                            is_within_capacity=p.is_within_capacity,
                        )
                    )
        return rows

    async def list_for_run(self, user_id: str, run_id: str, scenario: str | None = None):
        await self._require_run(user_id, run_id)
        rows = await self._repo.list_by_run(run_id)
        return [r for r in rows if scenario is None or r.scenario == scenario]

    async def _series(self, run_id: str):
        """Periode horizon + deret forecast & planning per produk (`planning_for_horizon`:
        bulan sama, fallback bulan sama tahun terakhir), + baris BOM."""
        periods: list[date] = []
        forecast_series: dict[str, list[float]] = {}
        planning_series: dict[str, list[float]] = {}
        bom_lines: list[BomLine] = []
        for result in await self._forecast.list_results(run_id):
            fdata = getattr(result, "forecast_data", None) or []
            if result.status != "COMPLETED" or not fdata or result.product_id is None:
                continue
            pid = str(result.product_id)
            dates = [pd.Timestamp(p["date"]).date() for p in fdata if p.get("date")]
            if not periods and len(dates) == len(fdata):
                periods = dates
            forecast_series[pid] = [float(p.get("value", 0)) for p in fdata]
            product = await self._products.get_by_id(pid)
            planning = {
                pd.Timestamp(str(r.period)).date(): float(r.planning)
                for r in await self._demand.list_for_product(pid, getattr(product, "code", None))
                if r.planning is not None
            }
            series = planning_for_horizon(planning, periods) if periods else None
            if series is not None:
                planning_series[pid] = series
            for bom in await self._boms.list(pid):
                bom_lines.append(BomLine(str(bom.product_id), str(bom.material_id), float(bom.qty_per_unit)))
        return periods, forecast_series, planning_series, bom_lines

    async def _require_run(self, user_id: str, run_id: str):
        # CR v3.5 §3.4 Opsi A: run terlihat semua role (single-tenant) — tidak ada cek
        # pemilik; pembatasan tulis lewat RBAC endpoint (app/utils/permissions.py).
        run = await self._forecast.get_run(run_id)
        if run is None:
            raise ForecastRunNotFoundError("Forecast run tidak ditemukan.")
        return run

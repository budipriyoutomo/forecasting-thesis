"""
ReorderService — safety stock & reorder point (Fase 5), docs/ARCHITECTURE.md §4.

`compute_reorder` adalah FUNGSI MURNI (mudah diverifikasi manual, AGENTS.md §3):

  SS  = manual_safety_stock jika diisi, else Z · σ_harian · sqrt(lead_time)
  B   = buffer stock = max(0, faktor waste − 1) × kebutuhan periode (Fase 11.1)
  ROP = μ_harian · lead_time + SS (+ B)      ← `compute_rop`, rumus dari master data
  S   = order-up-to = ROP + μ_harian · lead_time
  current ≤ ROP      → urgent   (qty = `compute_order_qty`, kebijakan dari master data)
  ROP < current ≤ S  → safe     (qty = 0)
  current > S        → overstock (qty = 0)

Fase 11.9 (v3.3) — SUMBER TUNGGAL titik pesan & qty pesan. Tabel Reorder dan Proyeksi
Stok (`stock_projection_service`) sama-sama memakai `compute_rop` / `compute_order_qty`
(via `OrderPolicy`), dikonfigurasi lewat Pengaturan Forecast:
  rop_formula       standard (μ·L + SS) | with_buffer (μ·L + SS + B, default)
  order_qty_policy  eoq (n × EOQ, n ≥ 1 terkecil s.d. current + n·EOQ ≥ ROP;
                           EOQ ≤ 0 → fallback order_up_to) — default sejak 23 Nov 2026
                    | order_up_to (max(MOQ, ceil(S − current)))
EOQ dihitung dari total kebutuhan = MRP + SS + B (`eoq_requirement_series`, 23 Nov 2026).

6 Des 2026 (keputusan user): EOQ TIDAK dihitung lagi di `ReorderService` — qty pesan = total
kebutuhan (kebijakan order-up-to; metode EOQ & kebijakan "eoq" di Pengaturan Forecast diabaikan).
Biaya per material dari rumus kebutuhan (`requirement_costs`):
  biaya pesan  = (Σ MRP + SS + B) × harga beli master material (harga 0 → 0, TIC = overhead saja)
  biaya simpan = (SS + B) × H × bulan/periode × jumlah periode, H = tarif overhead gudang per
                 unit (`holding_rate`: Saran H template ÷ pcs per dus)
  i (%)/tahun  = biaya simpan setahun ÷ biaya pesan × 100
Isian manual S/H/i template tidak dipakai. Fungsi EOQ (`compute_eoq`, `choose_eoq`, …) tetap
ada sebagai rumus murni thesis.

Fase 11.17 — adjust kapasitas gudang (`capacity_adjustment_service`): SS/Buffer yang berlaku
untuk (run, material) menimpa nilai sistem SEBELUM `compute_reorder`, sehingga ROP & S ikut
turun. Nilai sistem disimpan di `safety_stock_system`/`buffer_stock_system`; skenario baseline
proyeksi memakai `system_policy_from_rec`. `compute_for_run` = hitung tanpa menyimpan (simulasi).

Orkestrasi (`ReorderService`) menghitung μ/σ dari deret kebutuhan material
hasil breakdown BOM atas forecast produk, dan mengambil lead_time/MOQ/manual SS
dari master data material.

Fase 11.0 (REVISI_V2 §3.7): deret forecast berskala PERIODE (bulanan di data
thesis), sedangkan lead time dalam HARI. μ/σ dikonversi ke harian dulu:
  μ_d = μ_p / days_in_period,  σ_d = σ_p / √days_in_period  (asumsi demand
  harian independen). Z = Φ⁻¹(service level / 100); service level dari master data
  Pengaturan Forecast (Fase 11.4, default 95).

CR 1 Des 2026 — σ harian safety stock dari PEMAKAIAN AKTUAL vs STANDAR (template upload
pemakaian aktual, Menu Persediaan Material), bukan lagi dari deret forecast:
  σ_d = (Σ actual usage − Σ standard usage) ÷ (jumlah periode historis × 30 hari)
(`compute_daily_usage_deviation`). Material tanpa data pemakaian → fallback σ forecast di atas.
"""
import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import NormalDist, median

import numpy as np

from app.models.reorder_recommendation import ReorderRecommendation
from app.services.bom_service import BomLine, breakdown_requirements_series, compute_buffer_qty
from app.services.capacity_adjustment_service import effective_service_level
from app.services.holding_rate import (
    holding_per_unit_month,
    load_holding_rate,
    load_pcs_per_dus,
    material_pcs_per_dus,
)
from app.utils.exceptions import ForecastRunNotFoundError


def _dec(value) -> Decimal:
    return Decimal(str(round(float(value), 4)))


def period_to_daily(mu: float, sigma: float, days: float) -> tuple[float, float]:
    """μ/σ per periode → per hari: μ/days, σ/√days (demand harian independen)."""
    days = float(days)
    if days <= 0:
        raise ValueError("days harus > 0")
    return float(mu) / days, float(sigma) / math.sqrt(days)


# CR 1 Des 2026: hari per bulan pada rumus deviasi pemakaian harian (keputusan user).
USAGE_DAYS_PER_MONTH = 30


def compute_daily_usage_deviation(
    actual_total: float, standard_total: float, periods: int, days_per_month: float = USAGE_DAYS_PER_MONTH
) -> float | None:
    """σ harian = (Σ aktual − Σ standar) ÷ (jumlah periode × hari per bulan).

    Tanpa periode → None (tak terdefinisi). Aktual < standar → 0 (SS tidak negatif).
    """
    denom = int(periods) * float(days_per_month)
    if denom <= 0:
        return None
    return max(0.0, (float(actual_total) - float(standard_total)) / denom)


def days_in_period(dates) -> float:
    """Jumlah hari per periode = median selisih tanggal; < 2 tanggal valid → 1 (harian)."""
    parsed = sorted(date.fromisoformat(str(d)[:10]) for d in dates if d)
    if len(parsed) < 2:
        return 1
    return float(median((b - a).days for a, b in zip(parsed, parsed[1:])))


def z_from_service_level(pct: float) -> float:
    """Faktor Z dari target service level (%), mis. 95 → 1.6449, 99 → 2.3263."""
    pct = float(pct)
    if not 50 < pct < 100:
        raise ValueError("service level harus di antara 50 dan 100 (%)")
    return NormalDist().inv_cdf(pct / 100)


@dataclass
class ReorderComputation:
    safety_stock: Decimal
    reorder_point: Decimal
    recommended_order_qty: Decimal
    status: str
    order_up_to_level: Decimal | None = None


@dataclass
class EOQResult:
    n: int  # jumlah pemesanan optimal pada horizon
    eoq_qty: Decimal  # ukuran pesanan ekonomis (belum dibulatkan ke MOQ)
    total_cost: Decimal  # TC = n·S + Σ(Iₜ·H)


def _split_cycles(n_periods: int, n_orders: int) -> list[tuple[int, int]]:
    """Bagi `n_periods` jadi `n_orders` siklus kontigu sebanyak-mungkin merata."""
    base, extra = divmod(n_periods, n_orders)
    cycles, start = [], 0
    for i in range(n_orders):
        length = base + (1 if i < extra else 0)
        if length == 0:
            continue
        cycles.append((start, start + length))
        start += length
    return cycles


def compute_eoq(demands: list[float], ordering_cost: float, holding_cost: float) -> EOQResult:
    """
    EOQ dinamis (Bab III thesis): TC = n·S + Σ(Iₜ·H), Iₜ = persediaan akhir periode t.
    Simulasikan tiap kandidat jumlah pemesanan n (1..T): tiap order menutup demand
    siklusnya, hitung total biaya, pilih n dengan TC minimum. Fungsi murni,
    diverifikasi manual di test (AGENTS.md §3).
    """
    demands = [float(d) for d in demands]
    horizon = len(demands)
    total = sum(demands)
    if horizon == 0 or total <= 0:
        return EOQResult(n=1, eoq_qty=_dec(0), total_cost=_dec(ordering_cost))

    best_n, best_cost = 1, None
    for n in range(1, horizon + 1):
        inventory, holding = 0.0, 0.0
        for start, end in _split_cycles(horizon, n):
            inventory += sum(demands[start:end])  # order menutup demand siklus ini
            for t in range(start, end):
                inventory -= demands[t]
                holding += inventory * holding_cost  # biaya simpan persediaan akhir periode
        total_cost = n * ordering_cost + holding
        if best_cost is None or total_cost < best_cost:
            best_n, best_cost = n, total_cost

    return EOQResult(n=best_n, eoq_qty=_dec(total / best_n), total_cost=_dec(best_cost))


def round_to_moq(qty: float, moq: float) -> Decimal:
    """Bulatkan qty ke kelipatan MOQ ke atas (MOQ sebagai batas bawah)."""
    qty, moq = float(qty), float(moq)
    if moq <= 0:
        return _dec(qty)
    return _dec(math.ceil(round(qty / moq, 6)) * moq)


# ── EOQ klasik thesis (Fase 11.4, REVISI_V2 §3.5) ──

DEFAULT_SERVICE_LEVEL_PCT = 95.0
DEFAULT_EOQ_METHOD = "classic"


def periods_per_year(days: float) -> float:
    """Periode per tahun: bulanan (28–31 hari) → 12, selain itu 365 ÷ hari."""
    days = float(days)
    return 12.0 if 28 <= days <= 31 else 365.0 / days


def annual_demand(series, days: float) -> float:
    """A = rata-rata kebutuhan per periode horizon × periode per tahun (Σ ÷ n × 12)."""
    values = [float(v) for v in series]
    if not values:
        return 0.0
    return sum(values) / len(values) * periods_per_year(days)


@dataclass
class ClassicEOQ:
    eoq_qty: float
    n_orders: float
    ordering_cost: float  # (A/Q)·S per tahun
    holding_cost: float  # (Q/2)·i·C per tahun
    total_cost: float


def compute_eoq_classic(annual_demand: float, ordering_cost: float, holding_rate, unit_price) -> ClassicEOQ:
    """EOQ = √(2AS / iC); TC = (A/Q)S + (Q/2)iC. `holding_rate` pecahan (0,2 = 20%).
    i atau C kosong/≤ 0 → ValueError (EOQ klasik tak terdefinisi)."""
    if holding_rate is None or unit_price is None or float(holding_rate) <= 0 or float(unit_price) <= 0:
        raise ValueError("EOQ klasik butuh i (%) dan harga material > 0.")
    a, s, ic = float(annual_demand), float(ordering_cost), float(holding_rate) * float(unit_price)
    if a <= 0:
        return ClassicEOQ(0.0, 0.0, 0.0, 0.0, 0.0)
    q = math.sqrt(2 * a * s / ic)
    if q == 0:  # S = 0 → tak ada biaya pesan, EOQ teoritis 0
        return ClassicEOQ(0.0, 0.0, 0.0, 0.0, 0.0)
    ordering, holding = a / q * s, q / 2 * ic
    return ClassicEOQ(q, a / q, ordering, holding, ordering + holding)


def suggest_holding_rate(annual_holding_cost: float, avg_inventory_value: float) -> float | None:
    """Keputusan #5: i (%) = Σ biaya simpan tahunan ÷ rata-rata nilai persediaan (Rp) × 100."""
    if float(avg_inventory_value) <= 0:
        return None
    return float(annual_holding_cost) / float(avg_inventory_value) * 100


MISSING_COST = "MISSING_COST"  # 6 Des 2026 — S/H/i·C belum lengkap: EOQ tidak dihitung
_MONTH_DAYS = 365 / 12


def months_per_period(days: float) -> float:
    """Bulan per periode: bulanan (28–31 hari) → 1, selain itu hari ÷ (365/12)."""
    days = float(days)
    return 1.0 if 28 <= days <= 31 else days / _MONTH_DAYS


@dataclass
class EoqChoice:
    method: str | None  # classic | dynamic (yang benar-benar dipakai); None = tidak dihitung
    status: str  # COMPLETED | MISSING_UNIT_PRICE | MISSING_HOLDING_RATE | MISSING_COST
    eoq_qty: float | None
    ordering_cost: float | None
    holding_cost: float | None
    total_cost: float | None
    annual_demand: float
    holding_cost_per_period: float | None = None  # H dinamis yang dipakai (per unit per periode)


def _positive(value) -> bool:
    return value is not None and float(value) > 0


def choose_eoq(series, days: float, method: str, unit_price, holding_rate_pct, cost) -> EoqChoice:
    """Pilih EOQ per material (dipakai reorder usulan & baseline supaya simetris).

    `classic` hanya bila S, harga C & i (%) > 0 → biaya TAHUNAN (A tahunan, i·C per tahun).
    Selain itu EOQ dinamis atas horizon dengan status per item (bukan menggagalkan run,
    REVISI_V2 §3.5); H template = per unit per BULAN → diskalakan ke panjang periode.
    6 Des 2026: S ≤ 0, atau dinamis dengan H ≤ 0 → MISSING_COST, EOQ & biaya None (dulu
    S = H = 0 membuat semua n berbiaya 0 → n = 1 → EOQ = seluruh kebutuhan, TIC 0).
    """
    a = annual_demand(series, days)
    status = "COMPLETED"
    if not _positive(cost.ordering_cost):
        return EoqChoice(None, MISSING_COST, None, None, None, None, a)
    if method == "classic":
        if not _positive(unit_price):
            status = "MISSING_UNIT_PRICE"
        elif not _positive(holding_rate_pct):
            status = "MISSING_HOLDING_RATE"
        else:
            r = compute_eoq_classic(a, cost.ordering_cost, float(holding_rate_pct) / 100, unit_price)
            return EoqChoice("classic", status, r.eoq_qty, r.ordering_cost, r.holding_cost, r.total_cost, a)
    if not _positive(cost.holding_cost):
        return EoqChoice(None, MISSING_COST, None, None, None, None, a)
    h = float(cost.holding_cost) * months_per_period(days)
    dyn = compute_eoq(series, cost.ordering_cost, h)
    ordering = dyn.n * float(cost.ordering_cost)
    holding = float(dyn.total_cost) - ordering
    return EoqChoice("dynamic", status, float(dyn.eoq_qty), ordering, holding, float(dyn.total_cost), a, h)


@dataclass
class RequirementCost:
    """Biaya inventory satu material dari rumus kebutuhan (6 Des 2026). None = tidak dihitung."""

    total_requirement: float  # Σ MRP + SS + B
    ordering_cost: float  # total kebutuhan × harga beli; harga 0/kosong → 0
    ending_stock: float  # stok akhir per periode (lot-for-lot) = SS + B
    holding_cost: float | None
    total_cost: float | None
    holding_rate_pct: float | None  # i (%) per tahun = simpan setahun ÷ pembelian × 100
    holding_cost_per_period: float | None  # H per unit per periode
    status: str  # COMPLETED | MISSING_UNIT_PRICE | MISSING_COST


def requirement_costs(series, safety_stock, buffer, unit_price, holding_per_unit_month, days) -> RequirementCost:
    """Biaya pesan, simpan, i (%) & TIC dari total kebutuhan (keputusan user 6 Des 2026).

    biaya pesan  = (Σ MRP + SS + B) × harga beli master material (harga 0 → 0: TIC = overhead saja)
    biaya simpan = (SS + B) × H × bulan/periode × jumlah periode — qty pesan = kebutuhan periode
                   (lot-for-lot), jadi stok akhir tiap periode = SS + B
    i (%)        = (biaya simpan ÷ bulan horizon × 12) ÷ biaya pesan × 100
    Isian manual S/H/i template tidak dipakai; H berasal dari overhead gudang (`holding_rate`).
    """
    values = [float(v or 0) for v in series]
    ending = float(safety_stock or 0) + float(buffer or 0)
    need = sum(values) + ending
    has_price = _positive(unit_price)
    ordering = need * float(unit_price) if has_price else 0.0

    months = months_per_period(days)
    h = float(holding_per_unit_month) * months if holding_per_unit_month is not None else None
    holding = ending * h * len(values) if h is not None else None

    rate = None
    if holding is not None and ordering > 0 and values:
        rate = holding / (months * len(values)) * 12 / ordering * 100

    if holding is None:
        status = MISSING_COST
        total = ordering if has_price else None
    else:
        status = "COMPLETED" if has_price else "MISSING_UNIT_PRICE"
        total = ordering + holding
    return RequirementCost(need, ordering, ending, holding, total, rate, h, status)


def eoq_requirement_series(series, safety_stock, buffer) -> list[float]:
    """Deret kebutuhan untuk EOQ = MRP + SS + B (23 Nov 2026, keputusan user).

    SS + B (level stok, bukan aliran per periode) dibagi rata ke tiap periode horizon,
    sehingga Σ deret = total kebutuhan material (Σ MRP + SS + B). Dipakai EOQ klasik
    (A = rata-rata × periode/tahun) maupun dinamis, usulan maupun baseline.
    """
    values = [float(v) for v in series]
    if not values:
        return []
    extra = (float(safety_stock or 0) + float(buffer or 0)) / len(values)
    return [v + extra for v in values]


def compute_tic(ordering_cost_total: float, holding_cost_total: float) -> Decimal:
    """Total Inventory Cost = Ordering Cost + Holding Cost."""
    return _dec(float(ordering_cost_total) + float(holding_cost_total))


def compute_savings_pct(tic_actual: float, tic_proposed: float) -> Decimal:
    """% penghematan = (TIC aktual − TIC usulan) / TIC aktual × 100."""
    tic_actual = float(tic_actual)
    if tic_actual == 0:
        return _dec(0)
    return _dec((tic_actual - float(tic_proposed)) / tic_actual * 100)


ROP_FORMULAS = ("standard", "with_buffer")
ORDER_QTY_POLICIES = ("eoq", "order_up_to")
DEFAULT_ROP_FORMULA = "with_buffer"
# 23 Nov 2026 (keputusan user): default kelipatan EOQ — qty pembelian = hasil EOQ.
DEFAULT_ORDER_QTY_POLICY = "eoq"
LEGACY_ORDER_QTY_POLICY = "order_up_to"  # kebijakan baris reorder sebelum v3.3 (kolom NULL)


def compute_rop(mu_daily: float, lead_time_days: float, ss: float, buffer: float, formula: str) -> float:
    """Titik pesan. standard = μ·L + SS; with_buffer = μ·L + SS + B."""
    if formula not in ROP_FORMULAS:
        raise ValueError(f"rop_formula tidak dikenal: {formula}")
    rop = float(mu_daily) * float(lead_time_days) + float(ss)
    return rop + float(buffer) if formula == "with_buffer" else rop


def compute_order_qty(
    policy: str, current: float, rop: float, order_up_to: float, eoq_qty: float, moq: float
) -> float:
    """Qty pesan saat stok `current` (0 bila current > ROP). Dipakai Reorder & Proyeksi Stok."""
    if policy not in ORDER_QTY_POLICIES:
        raise ValueError(f"order_qty_policy tidak dikenal: {policy}")
    current, rop, eoq = float(current), float(rop), float(eoq_qty or 0)
    if current > rop:
        return 0.0
    if policy == "eoq" and eoq > 0:
        # round sebelum ceil supaya galat float tidak menambah satu kelipatan
        n = max(1, math.ceil(round((rop - current) / eoq, 9)))
        return float(n * eoq)
    need = round(float(order_up_to) - current, 6)
    return max(float(moq or 0), float(math.ceil(need)))


@dataclass(frozen=True)
class OrderPolicy:
    """Kebijakan pesan satu material — dibangun sekali, dipakai Reorder & Proyeksi Stok."""

    policy: str
    reorder_point: float
    order_up_to: float
    eoq_qty: float
    moq: float

    def order_qty(self, current: float) -> float:
        return compute_order_qty(self.policy, current, self.reorder_point, self.order_up_to, self.eoq_qty, self.moq)


def _shifted_policy(rec, shift: float) -> OrderPolicy:
    p = order_policy_from_rec(rec)
    return OrderPolicy(p.policy, p.reorder_point + shift, p.order_up_to + shift, p.eoq_qty, p.moq)


def system_policy_from_rec(rec) -> OrderPolicy:
    """Kebijakan pesan SEBELUM adjust kapasitas (Fase 11.17) — dipakai skenario baseline.
    ROP & S digeser kembali sebesar (SS sistem − SS) + (B sistem − B) [B hanya bila rumus
    ROP memakai buffer]. Baris tanpa adjust → sama dengan `order_policy_from_rec`."""
    ss_sys = getattr(rec, "safety_stock_system", None)
    b_sys = getattr(rec, "buffer_stock_system", None)
    shift = 0.0
    if ss_sys is not None:
        shift += float(ss_sys) - float(rec.safety_stock or 0)
    formula = getattr(rec, "rop_formula_used", None) or DEFAULT_ROP_FORMULA
    if b_sys is not None and formula == "with_buffer":
        shift += float(b_sys) - float(getattr(rec, "buffer_stock", 0) or 0)
    return _shifted_policy(rec, shift)


def order_policy_from_rec(rec) -> OrderPolicy:
    """OrderPolicy dari baris `reorder_recommendations`. Baris sebelum v3.3 (kolom NULL) →
    order_up_to, S = 2·ROP − SS − B (rumus lama with_buffer), MOQ 0."""
    rop = float(rec.reorder_point or 0)
    s_level = getattr(rec, "order_up_to_level", None)
    if s_level is None:
        ss, buffer = float(rec.safety_stock or 0), float(getattr(rec, "buffer_stock", 0) or 0)
        s_level = 2 * rop - ss - buffer
    return OrderPolicy(
        # Baris sebelum v3.3 dihitung dengan order-up-to — bukan default baru (23 Nov 2026).
        policy=getattr(rec, "order_qty_policy_used", None) or LEGACY_ORDER_QTY_POLICY,
        reorder_point=rop,
        order_up_to=float(s_level),
        eoq_qty=float(rec.eoq_qty or 0),
        moq=float(getattr(rec, "moq_used", None) or 0),
    )


def compute_safety_stock(z: float, sigma: float, lead_time_days: float, manual_ss: float | None) -> float:
    """SS = SS manual bila diisi, else Z · σ_harian · √L."""
    if manual_ss is not None:
        return float(manual_ss)
    return float(z) * float(sigma) * math.sqrt(float(lead_time_days))


def compute_reorder(
    mu: float,
    sigma: float,
    lead_time_days: float,
    moq: float,
    z: float,
    manual_ss: float | None,
    current_stock: float,
    buffer: float = 0.0,
    formula: str = DEFAULT_ROP_FORMULA,
    policy: str = DEFAULT_ORDER_QTY_POLICY,
    eoq_qty: float = 0.0,
) -> ReorderComputation:
    mu, sigma = float(mu), float(sigma)
    lt, moq, current = float(lead_time_days), float(moq), float(current_stock)

    ss = compute_safety_stock(z, sigma, lt, manual_ss)
    demand_over_lt = mu * lt
    # Buffer stock (antisipasi waste, Fase 11.1) disimpan di atas safety stock (with_buffer).
    rop = compute_rop(mu, lt, ss, buffer, formula)
    order_up_to = rop + demand_over_lt

    if current <= rop:
        status = "urgent"
    elif current <= order_up_to:
        status = "safe"
    else:
        status = "overstock"
    qty = compute_order_qty(policy, current, rop, order_up_to, eoq_qty, moq)

    return ReorderComputation(_dec(ss), _dec(rop), _dec(qty), status, _dec(order_up_to))



class ReorderService:
    """
    v3.0: reorder dihitung PER MATERIAL dari hasil breakdown BOM atas forecast
    produk jadi (bukan lagi dari consumption_history material). Deret kebutuhan
    material per periode = Σ_produk (forecast_produk[t] × qty_per_unit) → μ/σ untuk
    safety stock, dan sebagai demand EOQ.
    """

    def __init__(
        self,
        reorder_repo,
        forecast_repo,
        boms,
        materials,
        cost_templates=None,
        usage=None,
        settings=None,
        stock=None,
        overrides=None,
        adjustments=None,
        warehouse_configs=None,
    ):
        self._repo = reorder_repo
        self._forecast = forecast_repo
        self._boms = boms
        self._materials = materials
        # 6 Des 2026: template aktif hanya sumber OVERHEAD gudang (tarif simpan), bukan S/H/i manual.
        self._cost_templates = cost_templates
        self._warehouse = warehouse_configs  # kapasitas gudang (dus) & pcs per dus grup material
        # Fase 11.1: MaterialUsageService → faktor waste per material untuk buffer stock.
        self._usage = usage
        # Fase 11.4: ForecastSettingsService → service level & metode EOQ (master data, bukan env).
        self._settings = settings
        # Fase 11.5: StockSnapshotService → stok terakhir dari ERP; `current_stock` request = fallback.
        self._stock = stock
        # Fase 11.14: OverrideService → qty override planner yang berlaku per material.
        self._overrides = overrides
        # Fase 11.17: pembaca adjust kapasitas (SS & Buffer) yang berlaku per material di run ini.
        self._adjustments = adjustments

    async def generate_for_run(self, user_id: str, run_id: str, current_stock: dict | None = None):
        recommendations = await self.compute_for_run(user_id, run_id, current_stock)
        await self._repo.replace_for_run(str(run_id), recommendations)
        return recommendations

    async def compute_for_run(
        self, user_id: str, run_id: str, current_stock: dict | None = None, adjustments: dict | None = None
    ):
        """Hitung rekomendasi TANPA menyimpan. `adjustments` None → adjust kapasitas tersimpan
        run ini; dict (termasuk {}) → dipakai apa adanya (simulasi usulan, Fase 11.17)."""
        run = await self._require_run(user_id, run_id)
        if adjustments is None:
            adjustments = await self._adjustments.adjustments_by_material(run_id) if self._adjustments else {}
        current_stock = current_stock or {}
        service_level = await self._settings.service_level_pct() if self._settings else DEFAULT_SERVICE_LEVEL_PCT
        rop_formula = await self._settings.rop_formula() if self._settings else DEFAULT_ROP_FORMULA
        # 6 Des 2026 (keputusan user): EOQ tidak dihitung — qty pesan = total kebutuhan (order-up-to);
        # metode EOQ & kebijakan "eoq" di Pengaturan Forecast diabaikan.
        qty_policy = LEGACY_ORDER_QTY_POLICY
        z = z_from_service_level(service_level)
        holding_rate = await load_holding_rate(self._cost_templates, self._warehouse)
        pcs_by_group = await load_pcs_per_dus(self._warehouse)

        # Deret forecast per produk (hanya yang COMPLETED & punya data).
        product_series: dict[str, list[float]] = {}
        forecast_dates: list = []
        for result in await self._forecast.list_results(run_id):
            if result.status != "COMPLETED":
                continue
            fdata = getattr(result, "forecast_data", None) or []
            if fdata:
                product_series[str(result.product_id)] = [float(p.get("value", 0)) for p in fdata]
                if not forecast_dates:
                    forecast_dates = [p.get("date") for p in fdata]
        # Satu run = satu granularitas periode; semua produk berbagi tanggal horizon.
        period_days = days_in_period(forecast_dates)

        # Breakdown BOM → deret kebutuhan per material.
        bom_lines: list[BomLine] = []
        for pid in product_series:
            for bom in await self._boms.list(pid):
                bom_lines.append(BomLine(str(bom.product_id), str(bom.material_id), float(bom.qty_per_unit)))
        material_series = breakdown_requirements_series(product_series, bom_lines)

        waste = await self._usage.waste_factors(list(material_series)) if self._usage else {}
        deviations = await self._usage.usage_deviations(list(material_series)) if self._usage else {}
        snapshots = await self._stock.latest_stock() if self._stock else {}

        recommendations = []
        for material_id, series in material_series.items():
            material = await self._materials.get_by_id(material_id)
            if material is None:
                continue
            arr = np.asarray(series, dtype=float)
            mu_p = float(np.mean(arr)) if len(arr) else 0.0
            sigma_p = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
            mu, sigma = period_to_daily(mu_p, sigma_p, period_days)
            # CR 1 Des 2026: σ harian dari pemakaian aktual vs standar bila datanya ada.
            dev = deviations.get(str(material_id))
            sigma_source = "forecast"
            if dev is not None and dev.sigma_daily is not None:
                sigma, sigma_source = float(dev.sigma_daily), "usage"
            if str(material_id) in snapshots:
                stock_qty, stock_source = snapshots[str(material_id)][1], "snapshot"
            else:
                stock_qty, stock_source = float(current_stock.get(material_id, 0)), "request"
            waste_factor = waste.get(str(material_id))
            buffer = compute_buffer_qty(waste_factor, mu_p)
            manual_ss = float(material.manual_safety_stock) if material.manual_safety_stock is not None else None
            system_ss = compute_safety_stock(z, sigma, material.lead_time_days, manual_ss)
            ss, buffer_used = system_ss, buffer
            adj = adjustments.get(str(material_id))
            if adj is not None:
                if adj.safety_stock is not None:
                    ss = float(adj.safety_stock)
                elif adj.service_level_pct is not None and manual_ss is None:
                    ss = compute_safety_stock(
                        z_from_service_level(float(adj.service_level_pct)), sigma, material.lead_time_days, None
                    )
                if adj.buffer_stock is not None:
                    buffer_used = float(adj.buffer_stock)
            sigma_lt = sigma * math.sqrt(float(material.lead_time_days))
            alpha = effective_service_level(ss, sigma_lt)

            # 6 Des 2026 (keputusan user): biaya dari TOTAL KEBUTUHAN = MRP + SS + B yang berlaku —
            # biaya pesan = kebutuhan × harga beli master; biaya simpan & i (%) dari overhead gudang.
            price = getattr(material, "unit_price", None)
            h_month = holding_per_unit_month(holding_rate, material_pcs_per_dus(material, pcs_by_group))
            rc = requirement_costs(series, ss, buffer_used, price, h_month, period_days)

            comp = compute_reorder(
                mu=mu,
                sigma=sigma,
                lead_time_days=material.lead_time_days,
                moq=float(material.moq),
                z=z,
                manual_ss=ss,
                current_stock=stock_qty,
                buffer=buffer_used,
                formula=rop_formula,
                policy=qty_policy,
            )

            recommendations.append(
                ReorderRecommendation(
                    run_id=run.id,
                    material_id=material.id,
                    safety_stock=comp.safety_stock,
                    buffer_stock=_dec(buffer_used),
                    waste_factor=_dec(waste_factor) if waste_factor is not None else None,
                    reorder_point=comp.reorder_point,
                    recommended_order_qty=comp.recommended_order_qty,
                    status=comp.status,
                    eoq_qty=None,
                    ordering_cost=_dec(rc.ordering_cost),
                    holding_cost=_dec(rc.holding_cost) if rc.holding_cost is not None else None,
                    total_inventory_cost=_dec(rc.total_cost) if rc.total_cost is not None else None,
                    eoq_method=None,
                    item_status=rc.status,
                    annual_demand=_dec(annual_demand(eoq_requirement_series(series, ss, buffer_used), period_days)),
                    unit_price_used=price,
                    holding_rate_used=_dec(rc.holding_rate_pct) if rc.holding_rate_pct is not None else None,
                    current_stock_used=_dec(stock_qty),
                    stock_source=stock_source,
                    rop_formula_used=rop_formula,
                    order_qty_policy_used=qty_policy,
                    order_up_to_level=comp.order_up_to_level,
                    moq_used=_dec(material.moq),
                    safety_stock_system=_dec(system_ss) if adj is not None else None,
                    buffer_stock_system=_dec(buffer) if adj is not None else None,
                    service_level_effective=_dec(alpha) if alpha is not None else None,
                    adjustment_source=adj.source if adj is not None else None,
                    mu_period=_dec(mu_p),
                    sigma_period=_dec(sigma_p),
                    sigma_daily=_dec(sigma),
                    sigma_source=sigma_source,
                    usage_actual_total=_dec(dev.actual_total) if sigma_source == "usage" else None,
                    usage_standard_total=_dec(dev.standard_total) if sigma_source == "usage" else None,
                    usage_periods=int(dev.periods) if sigma_source == "usage" else None,
                    period_days=_dec(period_days),
                    lead_time_days_used=_dec(material.lead_time_days),
                    z_value=_dec(z),
                    service_level_pct_used=_dec(service_level),
                    eoq_raw_qty=None,
                    ordering_cost_per_order=None,  # S per pesanan tidak dipakai lagi (6 Des 2026)
                    # H overhead per unit per PERIODE (tarif per dus per bulan ÷ pcs per dus × bulan/periode).
                    holding_cost_per_unit=(
                        _dec(rc.holding_cost_per_period) if rc.holding_cost_per_period is not None else None
                    ),
                )
            )
        return recommendations

    async def override_map(self, run_id: str) -> dict:
        """{material_id: (qty, Override)} override reorder yang berlaku; {} tanpa OverrideService."""
        return await self._overrides.reorder_qty_by_material(run_id) if self._overrides else {}

    async def list_for_run(self, user_id: str, run_id: str, status: str | None = None):
        await self._require_run(user_id, run_id)
        recs = await self._repo.list_by_run(run_id)
        if status:
            recs = [r for r in recs if r.status == status]
        return recs

    async def _require_run(self, user_id: str, run_id: str):
        # CR v3.5 §3.4 Opsi A: run terlihat semua role (single-tenant) — tidak ada cek
        # pemilik; pembatasan tulis lewat RBAC endpoint (app/utils/permissions.py).
        run = await self._forecast.get_run(run_id)
        if run is None:
            raise ForecastRunNotFoundError("Forecast run tidak ditemukan.")
        return run

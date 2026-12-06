"""
Pydantic schemas untuk endpoint reorder — docs/ARCHITECTURE.md §4/§5.
"""
from decimal import Decimal

from pydantic import BaseModel, Field


class ReorderGenerateRequest(BaseModel):
    run_id: str
    # Stok saat ini per material (opsional) — menentukan status urgent/safe/overstock.
    # Default 0 kalau tidak dikirim (dianggap perlu reorder).
    current_stock: dict[str, float] = Field(default_factory=dict)


class ReorderRecommendationOut(BaseModel):
    id: str | None = None  # target_id untuk override planner (v3.3)
    material_id: str
    safety_stock: Decimal
    reorder_point: Decimal
    recommended_order_qty: Decimal
    status: str  # urgent / safe / overstock
    # v3.0 — buffer stock, EOQ dinamis & total biaya (opsional; null bila belum dihitung)
    buffer_stock: Decimal | None = None
    waste_factor: Decimal | None = None
    eoq_method: str | None = None  # Fase 11.4 — classic | dynamic
    item_status: str | None = None  # COMPLETED | MISSING_UNIT_PRICE | MISSING_HOLDING_RATE | MISSING_COST (biaya belum lengkap)
    annual_demand: Decimal | None = None
    unit_price_used: Decimal | None = None
    holding_rate_used: Decimal | None = None
    current_stock_used: Decimal | None = None
    stock_source: str | None = None  # snapshot | request
    eoq_qty: Decimal | None = None
    ordering_cost: Decimal | None = None
    holding_cost: Decimal | None = None
    total_inventory_cost: Decimal | None = None
    # Fase 11.9 (v3.3) — kebijakan pesan yang dipakai; null = rekomendasi sebelum v3.3
    rop_formula_used: str | None = None  # standard | with_buffer
    order_qty_policy_used: str | None = None  # eoq | order_up_to
    order_up_to_level: Decimal | None = None
    moq_used: Decimal | None = None
    # Fase 11.17 — adjust kapasitas gudang: nilai SISTEM sebelum adjust (null = tidak di-adjust),
    # α efektif (%) = Φ(SS ÷ σ_d·√L), sumber adjust (suggested | custom).
    safety_stock_system: Decimal | None = None
    buffer_stock_system: Decimal | None = None
    service_level_effective: Decimal | None = None
    adjustment_source: str | None = None
    # 23 Nov 2026 — input perhitungan (μ/σ per periode, hari/periode, L, Z, service level,
    # EOQ sebelum MOQ, S & H) untuk menampilkan perhitungan; null = rekomendasi lama.
    mu_period: Decimal | None = None
    sigma_period: Decimal | None = None
    period_days: Decimal | None = None
    lead_time_days_used: Decimal | None = None
    z_value: Decimal | None = None
    service_level_pct_used: Decimal | None = None
    eoq_raw_qty: Decimal | None = None
    ordering_cost_per_order: Decimal | None = None
    holding_cost_per_unit: Decimal | None = None
    # CR 1 Des 2026 — σ harian yang dipakai SS & sumbernya (usage | forecast) + input rumus
    # deviasi pemakaian: Σ aktual, Σ standar, jumlah periode (σ = (a − b) ÷ (periode × 30)).
    sigma_daily: Decimal | None = None
    sigma_source: str | None = None
    usage_actual_total: Decimal | None = None
    usage_standard_total: Decimal | None = None
    usage_periods: int | None = None
    # Fase 11.14 — override planner yang BERLAKU untuk (run, material); angka sistem tetap
    # di `recommended_order_qty`. null = belum di-override.
    override_qty: Decimal | None = None
    override_reason: str | None = None
    override_at: str | None = None

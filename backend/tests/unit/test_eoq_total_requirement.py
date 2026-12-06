"""
23 Nov 2026 (keputusan user) — EOQ dihitung dari TOTAL KEBUTUHAN material = MRP + SS + buffer
(bukan MRP saja), dan kebijakan qty pesan default = kelipatan EOQ. SS + B dibagi rata ke tiap
periode horizon supaya Σ deret EOQ = total kebutuhan (tab "3. Total kebutuhan").

6 Des 2026 (keputusan user): EOQ tidak dihitung lagi — biaya dari rumus kebutuhan
(`requirement_costs`, test_requirement_cost.py); qty pesan = order-up-to. Total kebutuhan tetap
dasar A (kebutuhan tahunan) & biaya pesan, usulan maupun baseline.
"""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.cost_service import CostService
from app.services.reorder_service import (
    DEFAULT_ORDER_QTY_POLICY,
    ReorderService,
    eoq_requirement_series,
)
from tests.unit.test_cost_service import (
    FakeBomRepo as CostBomRepo,
    FakeCostTemplateRepo as CostTemplateRepo,
    FakeDemandRepo,
    FakeForecastRepo as CostForecastRepo,
    FakeMaterialRepo as CostMaterialRepo,
    FakeProductRepo,
    FakeReorderRepo as CostReorderRepo,
    _demand_row,
)
from tests.unit.test_reorder_service import (
    USER,
    FakeBomRepo,
    FakeCostTemplateRepo,
    FakeForecastRepo,
    FakeMaterialRepo,
    FakePlanningSettings,
    FakeReorderRepo,
    FakeUsage,
    _bom,
    _dated_result,
    _priced,
    _run,
    _tpl_rate,
)


def test_deret_eoq_mrp_plus_ss_dan_buffer_dibagi_rata():
    out = eoq_requirement_series([900, 1000, 1100], safety_stock=300, buffer=60)
    assert out == pytest.approx([1020, 1120, 1220])
    assert sum(out) == pytest.approx(3000 + 300 + 60)  # = total kebutuhan
    assert eoq_requirement_series([], 10, 5) == []


def test_default_kebijakan_qty_pesan_eoq():
    assert DEFAULT_ORDER_QTY_POLICY == "eoq"


@pytest.mark.asyncio
async def test_kebutuhan_tahunan_dan_biaya_pesan_dari_total_kebutuhan():
    m1 = _priced("M1", "CAP", Decimal("1500"))
    m1.manual_safety_stock = Decimal("300")
    svc = ReorderService(
        reorder_repo=FakeReorderRepo(),
        forecast_repo=FakeForecastRepo(_run(), [_dated_result("p1", [900, 1000, 1100])]),
        boms=FakeBomRepo({"p1": [_bom("p1", "M1", 1)]}),
        materials=FakeMaterialRepo([m1]),
        cost_templates=FakeCostTemplateRepo(_tpl_rate(Decimal("250000"), Decimal("10"), Decimal("20"))),
        usage=FakeUsage({"M1": 1.05}),  # B = 0,05 × 1000 = 50
        settings=FakePlanningSettings("classic"),
    )
    r = (await svc.generate_for_run(USER, "r1", current_stock={"M1": 0}))[0]

    a = (3000 + 300 + 50) / 3 * 12  # total kebutuhan rata-rata per bulan × 12 = 13.400
    assert float(r.annual_demand) == pytest.approx(a)
    assert float(r.ordering_cost) == pytest.approx(3350 * 1500)  # total kebutuhan × harga beli
    assert r.eoq_raw_qty is None  # EOQ tidak dihitung
    assert float(r.mu_period) == pytest.approx(1000)  # SS/ROP tetap dari MRP


@pytest.mark.asyncio
async def test_baseline_tic_ikut_ss_dan_buffer_sistem():
    tpl = SimpleNamespace(name="T", ordering_cost=Decimal("250000"), holding_cost=Decimal("0"),
                          holding_cost_rate_pct=Decimal("20"))
    # SS di-adjust kapasitas jadi 100 → baseline memakai nilai SISTEM (300) + B 60
    rec = SimpleNamespace(material_id="M1", ordering_cost=Decimal("0"), holding_cost=Decimal("0"),
                          total_inventory_cost=Decimal("0"), safety_stock=Decimal("100"),
                          safety_stock_system=Decimal("300"), buffer_stock=Decimal("60"), buffer_stock_system=None)
    svc = CostService(
        forecast_repo=CostForecastRepo(SimpleNamespace(id="r1", user_id=USER),
                                       [SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])]),
        reorder_repo=CostReorderRepo([rec]),
        demand_repo=FakeDemandRepo({"P1": [_demand_row("SKU1", f"2026-0{i}-01", v) for i, v in ((1, 900), (2, 1000), (3, 1100))]}),
        boms=CostBomRepo({"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]}),
        products=FakeProductRepo([SimpleNamespace(id="P1", code="SKU1")]),
        cost_templates=CostTemplateRepo(tpl),
        materials=CostMaterialRepo([SimpleNamespace(id="M1", unit_price=Decimal("1500"))]),
    )
    summary = await svc.get_cost_summary(USER, "r1")
    # (Σ planning 3.000 + SS sistem 300 + B 60) × Rp1.500; template tanpa overhead → simpan 0
    assert float(summary.baseline_ordering_cost) == pytest.approx(3360 * 1500)
    assert float(summary.baseline_holding_cost) == 0
    assert float(summary.baseline_inventory_cost) == pytest.approx(3360 * 1500)

"""
Fase 7 v3.0 — ringkasan total biaya persediaan (TIC) & % penghematan.
TIC & savings pakai rumus ARCHITECTURE §6.8 (fungsi murni di reorder_service,
di-reuse — RECONCILIATION §Fase 7). Angka diverifikasi manual (AGENTS.md §3).
"""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.cost_service import CostService, aggregate_proposed
from app.utils.exceptions import ForecastRunNotFoundError

USER = "u1"
OTHER = "u2"


def _rec(mid, ordering, holding, tic):
    return SimpleNamespace(
        material_id=mid,
        ordering_cost=Decimal(str(ordering)),
        holding_cost=Decimal(str(holding)),
        total_inventory_cost=Decimal(str(tic)),
    )


def test_aggregate_proposed_menjumlahkan():
    ordering, holding, tic = aggregate_proposed([_rec("M1", 100, 20, 120), _rec("M2", 100, 0, 100)])
    assert (ordering, holding, tic) == (Decimal("200"), Decimal("20"), Decimal("220"))


# ── Orkestrasi ──


def _demand_row(code, period, planning):
    return SimpleNamespace(product_code=code, period=period, planning=Decimal(str(planning)), actual=Decimal("0"))


class FakeForecastRepo:
    def __init__(self, run, results):
        self._run = run
        self._results = results

    async def get_run(self, run_id):
        return self._run if self._run and str(self._run.id) == str(run_id) else None

    async def list_results(self, run_id):
        return self._results


class FakeReorderRepo:
    def __init__(self, recs):
        self._recs = recs

    async def list_by_run(self, run_id):
        return self._recs


class FakeDemandRepo:
    def __init__(self, rows_by_pid):
        self._rows = rows_by_pid

    async def list_for_product(self, product_id, product_code):
        return self._rows.get(str(product_id), [])


class FakeBomRepo:
    def __init__(self, lines_by_pid):
        self._by_pid = lines_by_pid

    async def list(self, product_id):
        return self._by_pid.get(str(product_id), [])


class FakeProductRepo:
    def __init__(self, products):
        self._by_id = {str(p.id): p for p in products}

    async def get_by_id(self, pid):
        return self._by_id.get(str(pid))


def _service(run=None, results=None, recs=None, demand=None, boms=None, products=None, S=100, H=0,
             materials=None, template=None, warehouse=None):
    return CostService(
        forecast_repo=FakeForecastRepo(run, results or []),
        reorder_repo=FakeReorderRepo(recs or []),
        demand_repo=FakeDemandRepo(demand or {}),
        boms=FakeBomRepo(boms or {}),
        products=FakeProductRepo(products or []),
        ordering_cost=S,
        holding_cost=H,
        materials=FakeMaterialRepo(materials) if materials is not None else None,
        cost_templates=FakeCostTemplateRepo(template) if template is not None else None,
        warehouse_configs=FakeWarehouseRepo(warehouse) if warehouse is not None else None,
    )


class FakeWarehouseRepo:
    def __init__(self, configs):
        self._configs = configs

    async def list(self):
        return self._configs


@pytest.mark.asyncio
async def test_cost_summary_savings():
    run = SimpleNamespace(id="r1", user_id=USER)
    # 6 Des 2026 — baseline dari rumus kebutuhan: planning [10,10,10] → M1 (qty 1), SS = B = 0
    #   biaya pesan = 30 × Rp10 = 300; tanpa template overhead → simpan 0 → baseline 300
    #   (S = 100 env diabaikan). proposed: rec M1 tic 240 → savings (300−240)/300 = 20%
    svc = _service(
        run=run,
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])],
        recs=[_rec("M1", 240, 0, 240)],
        demand={"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]},
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
        materials=[SimpleNamespace(id="M1", unit_price=Decimal("10"))],
    )
    out = await svc.get_cost_summary(USER, "r1")
    assert out.total_inventory_cost == Decimal("240")
    assert out.baseline_inventory_cost == Decimal("300")
    assert out.savings_pct == Decimal("20")


@pytest.mark.asyncio
async def test_cost_summary_baseline_tanpa_harga_dan_overhead_nol():
    # Harga beli kosong & tanpa template overhead → tidak ada biaya yang bisa dihitung (bukan S env).
    run = SimpleNamespace(id="r1", user_id=USER)
    svc = _service(
        run=run,
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])],
        recs=[_rec("M1", 0, 0, 0)],
        demand={"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]},
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
        S=100,
        H=1000,
    )
    out = await svc.get_cost_summary(USER, "r1")
    assert out.baseline_inventory_cost == Decimal("0")


@pytest.mark.asyncio
async def test_cost_summary_baseline_nol_savings_nol():
    run = SimpleNamespace(id="r1", user_id=USER)
    svc = _service(run=run, results=[], recs=[_rec("M1", 0, 0, 50)], demand={}, boms={}, products=[])
    out = await svc.get_cost_summary(USER, "r1")
    assert out.baseline_inventory_cost == Decimal("0")
    assert out.savings_pct == Decimal("0")


@pytest.mark.asyncio
async def test_run_tidak_ada_404():
    svc = _service(run=None)
    with pytest.raises(ForecastRunNotFoundError):
        await svc.get_cost_summary(USER, "ghost")


@pytest.mark.asyncio
async def test_run_milik_user_lain_tetap_bisa_dibaca():
    # CR v3.5 §3.4 Opsi A.
    run = SimpleNamespace(id="r1", user_id=OTHER)
    svc = _service(run=run)
    assert await svc.get_cost_summary(USER, "r1") is not None


# ── Template biaya aktif & biaya pembelian (Fase 10.6) ──


class FakeCostTemplateRepo:
    def __init__(self, active=None):
        self._active = active

    async def get_active(self):
        return self._active


class FakeMaterialRepo:
    def __init__(self, materials):
        self._by_id = {str(m.id): m for m in materials}

    async def get_by_id(self, mid):
        return self._by_id.get(str(mid))


def _service_v10(template=None, materials=None, forecast_values=(10, 10)):
    run = SimpleNamespace(id="r1", user_id=USER)
    fdata = [{"value": v} for v in forecast_values]
    return CostService(
        forecast_repo=FakeForecastRepo(run, [SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=fdata)]),
        reorder_repo=FakeReorderRepo([_rec("M1", 80, 0, 80)]),
        demand_repo=FakeDemandRepo({"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]}),
        boms=FakeBomRepo(
            {
                "P1": [
                    SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=2),
                    SimpleNamespace(product_id="P1", material_id="M2", qty_per_unit=1),
                ]
            }
        ),
        products=FakeProductRepo([SimpleNamespace(id="P1", code="SKU1")]),
        ordering_cost=999,  # fallback (env) — harus kalah oleh template aktif
        holding_cost=1000,
        cost_templates=FakeCostTemplateRepo(template),
        materials=FakeMaterialRepo(materials or []),
    )


_PRICED = [SimpleNamespace(id="M1", unit_price=Decimal("5")), SimpleNamespace(id="M2", unit_price=Decimal("1"))]


@pytest.mark.asyncio
async def test_cost_summary_s_manual_template_diabaikan():
    # 6 Des 2026: S/H manual template tidak dipakai. Planning [10,10,10] → M1 (qty 2) 60 × Rp5 = 300,
    # M2 (qty 1) 30 × Rp1 = 30 → baseline 330; template tanpa overhead → simpan 0.
    tpl = SimpleNamespace(name="Template 2026", ordering_cost=Decimal("100"), holding_cost=Decimal("1000"))
    out = await _service_v10(template=tpl, materials=_PRICED).get_cost_summary(USER, "r1")
    assert out.baseline_inventory_cost == Decimal("330")
    assert out.cost_source == "template"
    assert out.cost_template_name == "Template 2026"


@pytest.mark.asyncio
async def test_cost_summary_tanpa_template_s_env_diabaikan():
    out = await _service_v10(template=None, materials=_PRICED).get_cost_summary(USER, "r1")
    assert out.baseline_inventory_cost == Decimal("330")  # bukan 2 material × 3 pesanan × S=999
    assert out.cost_source == "env"
    assert out.cost_template_name is None


@pytest.mark.asyncio
async def test_cost_summary_biaya_pembelian_informasi():
    # forecast P1 [10, 10] → M1 (qty 2) = 40 unit × Rp1.500 = Rp60.000; M2 tanpa harga
    materials = [
        SimpleNamespace(id="M1", unit_price=Decimal("1500")),
        SimpleNamespace(id="M2", unit_price=None),
    ]
    out = await _service_v10(materials=materials).get_cost_summary(USER, "r1")
    assert out.purchase_cost == Decimal("60000")
    assert out.n_materials_without_price == 1
    assert out.total_inventory_cost == Decimal("80")  # TIC tidak ikut biaya pembelian


@pytest.mark.asyncio
async def test_cost_summary_tanpa_repo_material_semua_dianggap_tanpa_harga():
    run = SimpleNamespace(id="r1", user_id=USER)
    svc = _service(
        run=run,
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[{"value": 5}])],
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
    )
    out = await svc.get_cost_summary(USER, "r1")
    assert out.purchase_cost == Decimal("0")
    assert out.n_materials_without_price == 1
    assert out.cost_source == "env"


@pytest.mark.asyncio
async def test_cost_summary_shortage_cost_dari_metrik_material():
    class Metrics:
        async def list_by_run(self, run_id):
            return [
                SimpleNamespace(target_type="material", scope="forecastiq", shortage_cost=Decimal("700000")),
                SimpleNamespace(target_type="material", scope="baseline", shortage_cost=Decimal("2100000")),
                SimpleNamespace(target_type="product", scope="forecastiq", shortage_cost=Decimal("1")),
            ]

    run = SimpleNamespace(id="r1", user_id=USER)
    svc = CostService(
        forecast_repo=FakeForecastRepo(run, []), reorder_repo=FakeReorderRepo([]), demand_repo=FakeDemandRepo({}),
        boms=FakeBomRepo({}), products=FakeProductRepo([]), ordering_cost=0, holding_cost=0, metrics_repo=Metrics(),
    )
    s = await svc.get_cost_summary(USER, "r1")
    assert float(s.shortage_cost) == 700000 and float(s.baseline_shortage_cost) == 2100000


@pytest.mark.asyncio
async def test_baseline_dirinci_biaya_pesan_dan_simpan():
    """6 Des 2026 — baseline = biaya pesan + biaya simpan dari rumus kebutuhan (dirinci di tab Evaluasi).
    Planning [10,10,10], SS sistem 5 + B 5, harga Rp10 → pesan (30 + 10) × 10 = 400.
    Overhead Rp1.000.000/bln ÷ 500 dus = Rp2.000/dus; Cap 100 pcs/dus → H = Rp20/unit/bln →
    simpan = stok akhir (SS + B) 10 × 20 × 3 bulan = 600."""
    rec = _rec("M1", 80, 0, 80)
    rec.safety_stock, rec.buffer_stock = Decimal("5"), Decimal("5")
    overhead = SimpleNamespace(item_type="OVERHEAD", monthly_amount=Decimal("1000000"), qty=Decimal(1),
                               period_basis="monthly", purchase_price=None, salvage_value=None, useful_life_months=None)
    group = SimpleNamespace(item_type="material_group", material_group="Cap", capacity_mode="DUS",
                            dus_qty=Decimal("500"), pallet_qty=Decimal(0), dus_per_pallet=None, pcs_per_dus=Decimal("100"))
    svc = _service(
        run=SimpleNamespace(id="r1", user_id=USER),
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])],
        recs=[rec],
        demand={"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]},
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
        materials=[SimpleNamespace(id="M1", unit_price=Decimal("10"), category="Cap", unit="PCS")],
        template=SimpleNamespace(name="T", ordering_cost=Decimal("0"), holding_cost=Decimal("0"), items=[overhead]),
        warehouse=[group],
    )
    out = await svc.get_cost_summary(USER, "r1")
    assert out.baseline_ordering_cost == Decimal("400")
    assert out.baseline_holding_cost == Decimal("600")
    assert out.baseline_inventory_cost == out.baseline_ordering_cost + out.baseline_holding_cost


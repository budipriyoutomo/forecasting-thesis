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


def _service(run=None, results=None, recs=None, demand=None, boms=None, products=None, S=100, H=0):
    return CostService(
        forecast_repo=FakeForecastRepo(run, results or []),
        reorder_repo=FakeReorderRepo(recs or []),
        demand_repo=FakeDemandRepo(demand or {}),
        boms=FakeBomRepo(boms or {}),
        products=FakeProductRepo(products or []),
        ordering_cost=S,
        holding_cost=H,
    )


@pytest.mark.asyncio
async def test_cost_summary_savings():
    run = SimpleNamespace(id="r1", user_id=USER)
    # baseline: planning [10,10,10] → material M1 (qty 1), S=100, H=1.000/unit/bulan:
    #   n = 3 → 3·100 + stok akhir 0 = 300 (n = 1: 100 + (20+10)·1.000 = 30.100) → EOQ cost = 300
    #   (6 Des 2026: dulu H = 0 → n = 1 → 100; H = 0 kini = biaya belum lengkap)
    # proposed: rec M1 tic 240 → savings (300−240)/300 = 20%
    svc = _service(
        run=run,
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])],
        recs=[_rec("M1", 240, 0, 240)],
        demand={"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]},
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
        S=100,
        H=1000,
    )
    out = await svc.get_cost_summary(USER, "r1")
    assert out.total_inventory_cost == Decimal("240")
    assert out.baseline_inventory_cost == Decimal("300")
    assert out.savings_pct == Decimal("20")


@pytest.mark.asyncio
async def test_cost_summary_baseline_biaya_belum_lengkap_tidak_dihitung():
    # 6 Des 2026: S = 100, H = 0, tanpa i → MISSING_COST → baseline material dilewati (bukan n = 1).
    run = SimpleNamespace(id="r1", user_id=USER)
    svc = _service(
        run=run,
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])],
        recs=[_rec("M1", 0, 0, 0)],
        demand={"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]},
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
        S=100,
        H=0,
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


@pytest.mark.asyncio
async def test_cost_summary_baseline_pakai_s_template_aktif():
    tpl = SimpleNamespace(name="Template 2026", ordering_cost=Decimal("100"), holding_cost=Decimal("1000"))
    out = await _service_v10(template=tpl).get_cost_summary(USER, "r1")
    # baseline: 2 material × 3 pesanan (H besar → pesan tiap periode) × S=100 = 600
    assert out.baseline_inventory_cost == Decimal("600")
    assert out.cost_source == "template"
    assert out.cost_template_name == "Template 2026"


@pytest.mark.asyncio
async def test_cost_summary_tanpa_template_fallback_ke_biaya_default():
    out = await _service_v10(template=None).get_cost_summary(USER, "r1")
    assert out.baseline_inventory_cost == Decimal("5994")  # 2 material × 3 pesanan × S=999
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


# ── Fase 11.4: baseline memakai metode EOQ yang sama dengan usulan (klasik bila bisa) ──


class FakePlanningSettings:
    def __init__(self, method):
        self._m = method

    async def eoq_method(self):
        return self._m


@pytest.mark.asyncio
async def test_baseline_eoq_klasik_tahunan():
    import math

    tpl = SimpleNamespace(name="T", ordering_cost=Decimal("250000"), holding_cost=Decimal("0"),
                          holding_cost_rate_pct=Decimal("20"))
    material = SimpleNamespace(id="M1", unit_price=Decimal("1500"))
    run = SimpleNamespace(id="r1", user_id=USER)
    svc = CostService(
        forecast_repo=FakeForecastRepo(run, [SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])]),
        reorder_repo=FakeReorderRepo([]),
        demand_repo=FakeDemandRepo({"P1": [_demand_row("SKU1", f"2026-0{i}-01", v) for i, v in ((1, 900), (2, 1000), (3, 1100))]}),
        boms=FakeBomRepo({"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]}),
        products=FakeProductRepo([SimpleNamespace(id="P1", code="SKU1")]),
        cost_templates=FakeCostTemplateRepo(tpl),
        materials=FakeMaterialRepo([material]),
        settings=FakePlanningSettings("classic"),
    )
    summary = await svc.get_cost_summary(USER, "r1")

    q = math.sqrt(2 * 12_000 * 250_000 / (0.2 * 1500))  # A planning = 1000/bulan × 12
    assert float(summary.baseline_inventory_cost) == pytest.approx(2 * 12_000 / q * 250_000, rel=1e-4)
    assert summary.eoq_method == "classic"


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
    """23 Nov 2026 — TIC baseline = biaya pesan + biaya simpan (dirinci untuk tab Evaluasi).
    Planning [10,10,10], S=100, H=1 → EOQ dinamis: n=1 → 100 + (20+10+0)·1 = 130;
    n=2 → 200 + ...; n=1 minimum. Pesan 100, simpan 30."""
    svc = _service(
        run=SimpleNamespace(id="r1", user_id=USER),
        results=[SimpleNamespace(product_id="P1", status="COMPLETED", forecast_data=[])],
        recs=[_rec("M1", 80, 0, 80)],
        demand={"P1": [_demand_row("SKU1", f"2026-0{i}-01", 10) for i in (1, 2, 3)]},
        boms={"P1": [SimpleNamespace(product_id="P1", material_id="M1", qty_per_unit=1)]},
        products=[SimpleNamespace(id="P1", code="SKU1")],
        S=100,
        H=1,
    )
    out = await svc.get_cost_summary(USER, "r1")
    assert out.baseline_ordering_cost == Decimal("100")
    assert out.baseline_holding_cost == Decimal("30")
    assert out.baseline_inventory_cost == out.baseline_ordering_cost + out.baseline_holding_cost


"""6 Des 2026 (keputusan user) — biaya inventory tab 4 dari RUMUS, bukan isian manual template.

  total kebutuhan = Σ MRP horizon + SS + B
  biaya pesan     = total kebutuhan × harga beli (master material); harga 0/kosong → 0
  H               = tarif simpan overhead (Rp/dus/bulan, "Saran H" template) ÷ pcs per dus
  biaya simpan    = Σ stok akhir per periode × H × bulan/periode; lot-for-lot → stok akhir = SS + B
  i (%) per tahun = biaya simpan setahun ÷ biaya pembelian × 100 (harga 0 → tak terdefinisi)
  TIC             = biaya pesan + biaya simpan (harga 0 → hanya biaya simpan overhead)
EOQ tidak dihitung — qty pesan = total kebutuhan (order-up-to).
"""
import pytest

from app.services.holding_rate import holding_per_unit_month, material_pcs_per_dus
from app.services.reorder_service import MISSING_COST, months_per_period, requirement_costs


def test_kasus_normal_dihitung_manual():
    # kebutuhan = 100 + 100 + SS 30 + B 20 = 250; pesan = 250 × 1.000 = 250.000
    # stok akhir tiap periode = SS + B = 50 → simpan = 50 × H 2 × 1 bulan × 2 periode = 200
    # i = (200 ÷ 2 bulan × 12) ÷ 250.000 × 100 = 1.200 ÷ 250.000 × 100 = 0,48 %
    r = requirement_costs([100, 100], 30, 20, 1000, 2, 30)
    assert r.total_requirement == pytest.approx(250)
    assert r.ordering_cost == pytest.approx(250_000)
    assert r.ending_stock == pytest.approx(50)
    assert r.holding_cost == pytest.approx(200)
    assert r.total_cost == pytest.approx(250_200)
    assert r.holding_rate_pct == pytest.approx(0.48)
    assert r.holding_cost_per_period == pytest.approx(2)
    assert r.status == "COMPLETED"


@pytest.mark.parametrize("price", [0, None])
def test_harga_master_nol_hanya_biaya_overhead(price):
    r = requirement_costs([100, 100], 30, 20, price, 2, 30)
    assert r.ordering_cost == 0
    assert r.holding_cost == pytest.approx(200)
    assert r.total_cost == pytest.approx(200)  # TIC = biaya simpan overhead saja
    assert r.holding_rate_pct is None  # i tak terdefinisi tanpa nilai pembelian
    assert r.status == "MISSING_UNIT_PRICE"


def test_tarif_simpan_tidak_ada_biaya_belum_lengkap():
    r = requirement_costs([100, 100], 30, 20, 1000, None, 30)
    assert r.ordering_cost == pytest.approx(250_000)
    assert r.holding_cost is None
    assert r.total_cost == pytest.approx(250_000)
    assert r.holding_rate_pct is None
    assert r.status == MISSING_COST


def test_harga_dan_tarif_kosong_tic_tidak_dihitung():
    r = requirement_costs([100, 100], 30, 20, 0, None, 30)
    assert r.total_cost is None
    assert r.status == MISSING_COST


def test_periode_mingguan_tarif_diskalakan():
    r = requirement_costs([10, 10, 10], 5, 0, 100, 4, 7)
    assert r.holding_cost_per_period == pytest.approx(4 * months_per_period(7))
    assert r.holding_cost == pytest.approx(5 * 4 * months_per_period(7) * 3)


def test_tanpa_mrp_kebutuhan_hanya_ss_dan_buffer():
    r = requirement_costs([], 30, 20, 1000, 2, 30)
    assert r.total_requirement == pytest.approx(50)
    assert r.holding_cost == 0  # tanpa periode horizon tak ada stok akhir


def test_holding_per_unit_month():
    assert holding_per_unit_month(2000, 100) == pytest.approx(20)
    assert holding_per_unit_month(None, 100) is None
    assert holding_per_unit_month(2000, None) is None
    assert holding_per_unit_month(2000, 0) is None


class _M:
    def __init__(self, category, unit):
        self.category, self.unit = category, unit


def test_pcs_per_dus_material():
    pcs = {"cap": 500, "dus": None}
    assert material_pcs_per_dus(_M("CAP", "pcs"), pcs) == 500
    assert material_pcs_per_dus(_M("dus", "dus"), pcs) == 1  # unit dus → 1 pcs per dus
    assert material_pcs_per_dus(_M("lain", "pcs"), pcs) is None

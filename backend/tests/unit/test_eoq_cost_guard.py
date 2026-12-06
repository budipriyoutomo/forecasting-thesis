"""
6 Des 2026 — EOQ tidak boleh dihitung dengan biaya nol.

Bug: template aktif S = 0, H = 0, i kosong → EOQ dinamis dengan S = H = 0 → semua n berbiaya 0 →
n = 1 → EOQ = seluruh kebutuhan, biaya/TIC 0. Aturan baru (`choose_eoq`):
  - klasik   : butuh S > 0, C > 0, i > 0  → TC tahunan = (A/Q)·S + (Q/2)·i·C
  - dinamis  : butuh S > 0, H > 0          → H template (per unit per BULAN) diskalakan ke
               panjang periode: H_periode = H × bulan/periode (bulanan = 1)
  - selain itu → status MISSING_COST ("biaya belum lengkap"): EOQ & biaya None, tidak dihitung.
Angka diverifikasi manual (AGENTS.md §3).
"""
import math
from types import SimpleNamespace

import pytest

from app.services.reorder_service import MISSING_COST, choose_eoq, months_per_period

MONTHLY = 30
YEAR = [1000.0] * 12  # A = 1000 × 12 = 12.000 / tahun


def _cost(s, h):
    return SimpleNamespace(ordering_cost=s, holding_cost=h)


# ── Biaya belum lengkap ──


def test_s_nol_biaya_belum_lengkap_walau_klasik_lengkap():
    r = choose_eoq(YEAR, MONTHLY, "classic", 1000, 20, _cost(0, 5))
    assert r.status == MISSING_COST
    assert r.method is None
    assert r.eoq_qty is None and r.ordering_cost is None and r.holding_cost is None and r.total_cost is None
    assert r.annual_demand == pytest.approx(12_000)  # tetap informatif


def test_h_nol_dan_i_kosong_biaya_belum_lengkap():
    # Gejala run fa000354: harga ada, i kosong → dinamis, tetapi H = 0 → jangan n = 1.
    r = choose_eoq(YEAR, MONTHLY, "classic", 1000, None, _cost(500_000, 0))
    assert r.status == MISSING_COST
    assert r.eoq_qty is None and r.total_cost is None


def test_s_dan_h_nol_tidak_jatuh_ke_n_satu():
    r = choose_eoq(YEAR, MONTHLY, "dynamic", None, None, _cost(0, 0))
    assert r.status == MISSING_COST and r.eoq_qty is None


def test_c_kosong_h_nol_biaya_belum_lengkap():
    r = choose_eoq(YEAR, MONTHLY, "classic", None, 20, _cost(500_000, 0))
    assert r.status == MISSING_COST


# ── Fallback dinamis dengan biaya lengkap ──


def test_i_kosong_fallback_dinamis_hitung_manual():
    # [100, 100], S = 50, H = 1/unit/bulan:
    #   n = 1: pesan 200, stok akhir [100, 0] → 1·50 + 100·1 = 150
    #   n = 2: pesan 100 + 100, stok akhir [0, 0] → 2·50 + 0 = 100  ← minimum
    r = choose_eoq([100, 100], MONTHLY, "classic", 1000, None, _cost(50, 1))
    assert (r.method, r.status) == ("dynamic", "MISSING_HOLDING_RATE")
    assert r.eoq_qty == pytest.approx(100)
    assert r.ordering_cost == pytest.approx(100)
    assert r.holding_cost == pytest.approx(0)
    assert r.total_cost == pytest.approx(100)


def test_c_kosong_fallback_dinamis():
    r = choose_eoq([100, 100], MONTHLY, "classic", None, 20, _cost(50, 1))
    assert (r.method, r.status) == ("dynamic", "MISSING_UNIT_PRICE")
    assert r.total_cost == pytest.approx(100)


# ── Kasus normal ──


def test_klasik_normal_hitung_manual():
    # A = 12.000, S = 500.000, i·C = 20% × 1.000 = 200/unit/tahun
    # Q = √(2·12.000·500.000 / 200) = √60.000.000 = 7.745,967
    # pesan = A/Q·S = 774.596,67 ; simpan = Q/2·iC = 774.596,67 ; TC = 1.549.193,34
    r = choose_eoq(YEAR, MONTHLY, "classic", 1000, 20, _cost(500_000, 0))
    q = math.sqrt(60_000_000)
    assert (r.method, r.status) == ("classic", "COMPLETED")
    assert r.eoq_qty == pytest.approx(q)
    assert r.ordering_cost == pytest.approx(12_000 / q * 500_000)
    assert r.holding_cost == pytest.approx(q / 2 * 200)
    assert r.total_cost == pytest.approx(2 * q / 2 * 200)


# ── Satuan H: per bulan → per periode ──


def test_h_bulanan_diskalakan_ke_periode_mingguan():
    # Mingguan: H_periode = 1 × 7/(365/12) = 0,2301. [100, 100], S = 30:
    #   n = 1: 30 + 100·0,2301 = 53,01 ← minimum (tanpa skala: 30 + 100 = 130 > n=2 = 60)
    #   n = 2: 60
    f = months_per_period(7)
    assert f == pytest.approx(7 / (365 / 12))
    r = choose_eoq([100, 100], 7, "dynamic", None, None, _cost(30, 1))
    assert r.eoq_qty == pytest.approx(200)
    assert r.holding_cost == pytest.approx(100 * f)
    assert r.total_cost == pytest.approx(30 + 100 * f)


def test_h_bulanan_periode_bulanan_tidak_diskalakan():
    assert months_per_period(31) == 1 and months_per_period(28) == 1

"""
CR 1 Des 2026 — σ harian safety stock dari pemakaian aktual vs standar (template upload
pemakaian aktual, Menu Persediaan Material):

  σ_harian = (Σ actual usage − Σ standard usage) ÷ (jumlah periode historis × hari per bulan)

hari per bulan = 30. Contoh user PF01 (Preform White) Jan 2024–Des 2025:
  (36.442.747 − 35.831.688) ÷ (24 × 30) = 848,69 ≈ 849.
"""
import pytest

from app.services.reorder_service import USAGE_DAYS_PER_MONTH, compute_daily_usage_deviation


def test_contoh_pf01_preform_white():
    assert USAGE_DAYS_PER_MONTH == 30
    sigma = compute_daily_usage_deviation(36_442_747, 35_831_688, 24)
    assert sigma == pytest.approx(611_059 / 720)
    assert round(sigma) == 849


def test_hari_per_bulan_bisa_diganti():
    assert compute_daily_usage_deviation(1300, 1000, 10, days_per_month=10) == pytest.approx(3.0)


def test_tanpa_periode_none():
    assert compute_daily_usage_deviation(100, 90, 0) is None


def test_aktual_lebih_kecil_dari_standar_nol():
    # Pemakaian lebih hemat dari standar → tak ada deviasi lebih → σ 0 (SS tidak negatif).
    assert compute_daily_usage_deviation(900, 1000, 12) == 0.0

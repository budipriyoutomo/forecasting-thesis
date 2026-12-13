"""TDD Double Exponential Smoothing (Brown, satu parameter α) — 13 Des 2026.

Rumus (manual, bukan statsmodels):
  S'ₜ  = αDₜ + (1−α)S'ₜ₋₁            S''ₜ = αS'ₜ + (1−α)S''ₜ₋₁
  aₜ   = 2S'ₜ − S''ₜ                  bₜ   = α/(1−α) · (S'ₜ − S''ₜ)
  Fₜ₊ₘ = aₜ + bₜ·m
Inisialisasi default umum: S'₁ = S''₁ = D₁ (RECONCILIATION §"Double Exponential Smoothing").
"""
import math

import numpy as np
import pandas as pd
import pytest

from app.services.forecasting.engines.des_brown_engine import _best_alpha, _brown, forecast_des_brown
from app.services.forecasting.types import THESIS_ALPHA_GRID, EngineOptions


def _monthly_df(values):
    dates = pd.date_range("2024-01-01", periods=len(values), freq="MS")
    return pd.DataFrame({"date": dates, "quantity": values})


TREND = [10 + 2 * i + (i % 3) for i in range(24)]


def test_rumus_brown_hitung_manual():
    # D = 10, 12, 14; α = 0,5
    # t1: S'=10 S''=10 → a=10 b=0 → F2=10
    # t2: S'=11 S''=10,5 → a=11,5 b=0,5 → F3=12
    # t3: S'=12,5 S''=11,5 → a=13,5 b=1 → F4=14,5 F5=15,5
    fitted, a, b = _brown(np.array([10.0, 12.0, 14.0]), 0.5)
    assert fitted.tolist() == pytest.approx([10.0, 10.0, 12.0])
    assert (a, b) == pytest.approx((13.5, 1.0))


def test_konstan_menghasilkan_konstan():
    res = forecast_des_brown(_monthly_df([50.0] * 20), horizon=3)
    assert len(res.forecast) == 3
    for pt in res.forecast:
        assert pt.value == pytest.approx(50.0, abs=1e-6)
    assert res.mape == pytest.approx(0.0, abs=1e-6)


def test_tren_naik_proyeksi_ikut_naik():
    res = forecast_des_brown(_monthly_df(TREND), horizon=3)
    values = [pt.value for pt in res.forecast]
    assert values[0] < values[1] < values[2]  # bukan flat seperti SES


def test_alpha_terbaik_berdasarkan_mad_in_sample():
    values = np.asarray(TREND, dtype=float)

    def err(a):
        fitted, _, _ = _brown(values, a)
        return np.mean(np.abs(values[1:] - fitted[1:]))

    assert _best_alpha(values, THESIS_ALPHA_GRID, "mad") == min(THESIS_ALPHA_GRID, key=err)


def test_alpha_dari_grid_opsi_dan_tercatat():
    opts = EngineOptions(es_alpha_grid=(0.2,), es_alpha_metric="mape")
    res = forecast_des_brown(_monthly_df(TREND), 3, options=opts)
    assert res.hyperparameters == {"variant": "brown", "alpha": 0.2, "alpha_metric": "mape"}
    assert "α=0.2" in res.explanation
    assert "Brown" in res.explanation


def test_metrik_lengkap():
    res = forecast_des_brown(_monthly_df(TREND), horizon=3)
    for m in (res.mad, res.mfe, res.mse, res.mape):
        assert not math.isnan(m)


def test_tren_turun_tidak_negatif():
    res = forecast_des_brown(_monthly_df([100 - 8 * i for i in range(13)]), horizon=6)
    assert all(pt.value >= 0 for pt in res.forecast)

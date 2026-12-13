"""TDD Double Exponential Smoothing (Holt, dua parameter α & β) — 13 Des 2026.

Rumus (manual, bukan statsmodels):
  Lₜ   = αDₜ + (1−α)(Lₜ₋₁ + Tₜ₋₁)
  Tₜ   = β(Lₜ − Lₜ₋₁) + (1−β)Tₜ₋₁
  Fₜ₊ₘ = Lₜ + Tₜ·m
Inisialisasi default umum: L₁ = D₁, T₁ = D₂ − D₁. Grid β = grid α (keputusan user).
Galat in-sample dihitung mulai t = 3 (F₂ = L₁ + T₁ = D₂ selalu tepat karena inisialisasi).
"""
import itertools
import math

import numpy as np
import pandas as pd
import pytest

from app.services.forecasting.engines.des_holt_engine import _best_params, _holt, forecast_des_holt
from app.services.forecasting.types import THESIS_ALPHA_GRID, EngineOptions


def _monthly_df(values):
    dates = pd.date_range("2024-01-01", periods=len(values), freq="MS")
    return pd.DataFrame({"date": dates, "quantity": values})


TREND = [10 + 2 * i + (i % 3) for i in range(24)]


def test_rumus_holt_hitung_manual():
    # D = 10, 12, 15; α = β = 0,5
    # t1: L=10 T=2
    # t2: F2=12; L=0,5·12+0,5·12=12; T=0,5·2+0,5·2=2
    # t3: F3=14; L=0,5·15+0,5·14=14,5; T=0,5·2,5+0,5·2=2,25 → F4=16,75 F5=19
    fitted, level, trend = _holt(np.array([10.0, 12.0, 15.0]), 0.5, 0.5)
    assert fitted.tolist() == pytest.approx([10.0, 12.0, 14.0])
    assert (level, trend) == pytest.approx((14.5, 2.25))


def test_konstan_menghasilkan_konstan():
    res = forecast_des_holt(_monthly_df([50.0] * 20), horizon=3)
    for pt in res.forecast:
        assert pt.value == pytest.approx(50.0, abs=1e-6)
    assert res.mape == pytest.approx(0.0, abs=1e-6)


def test_tren_linear_sempurna_diikuti():
    res = forecast_des_holt(_monthly_df([10.0 + 5 * i for i in range(15)]), horizon=3)
    assert [pt.value for pt in res.forecast] == pytest.approx([85.0, 90.0, 95.0])


def test_alpha_beta_terbaik_berdasarkan_mad_in_sample():
    values = np.asarray(TREND, dtype=float)

    def err(ab):
        fitted, _, _ = _holt(values, *ab)
        return np.mean(np.abs(values[2:] - fitted[2:]))

    expected = min(itertools.product(THESIS_ALPHA_GRID, THESIS_ALPHA_GRID), key=err)
    assert _best_params(values, THESIS_ALPHA_GRID, "mad") == expected


def test_alpha_beta_dari_grid_opsi_dan_tercatat():
    opts = EngineOptions(es_alpha_grid=(0.2,))
    res = forecast_des_holt(_monthly_df(TREND), 3, options=opts)
    assert res.hyperparameters == {"variant": "holt", "alpha": 0.2, "beta": 0.2, "alpha_metric": "mad"}
    assert "α=0.2" in res.explanation and "β=0.2" in res.explanation
    assert "Holt" in res.explanation


def test_metrik_lengkap():
    res = forecast_des_holt(_monthly_df(TREND), horizon=3)
    for m in (res.mad, res.mfe, res.mse, res.mape):
        assert not math.isnan(m)


def test_tren_turun_tidak_negatif():
    res = forecast_des_holt(_monthly_df([100 - 8 * i for i in range(13)]), horizon=6)
    assert all(pt.value >= 0 for pt in res.forecast)

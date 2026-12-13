"""
Double Exponential Smoothing — varian Holt (dua parameter α & β), 1 fungsi (13 Des 2026).

  Lₜ   = αDₜ + (1−α)(Lₜ₋₁ + Tₜ₋₁)
  Tₜ   = β(Lₜ − Lₜ₋₁) + (1−β)Tₜ₋₁
  Fₜ₊ₘ = Lₜ + Tₜ·m

Inisialisasi default umum L₁ = D₁, T₁ = D₂ − D₁ (thesis tidak menentukan). α & β dicoba
seluruh kombinasi grid Pengaturan Forecast (`es_alpha_grid`; grid β = grid α, keputusan user)
dan dipilih dengan galat in-sample one-step terendah (`es_alpha_metric`), dihitung mulai
t = 3 karena F₂ = L₁ + T₁ = D₂ selalu tepat akibat inisialisasi. Proyeksi negatif dipotong
ke 0. Implementasi manual, bukan statsmodels. RECONCILIATION §"Double Exponential Smoothing".

Kontrak: docs/ARCHITECTURE.md §6.4 dan engines/README.md.
"""
import itertools

import numpy as np

from app.config import get_settings
from app.services.forecasting.engines._common import build_points, resid_std
from app.services.forecasting.evaluation import backtest_metrics, mad, mape
from app.services.forecasting.metrics import train_test_split_series
from app.services.forecasting.preprocessing import to_period_series
from app.services.forecasting.types import EngineOptions, EngineResult

_METRICS = {"mad": mad, "mape": mape}
_SKIP = 2  # titik awal yang tidak dinilai (D₁ = L₁, D₂ = L₁ + T₁)


def _holt(values: np.ndarray, alpha: float, beta: float) -> tuple[np.ndarray, float, float]:
    """Ramalan one-step in-sample + (Lₜ, Tₜ) periode terakhir."""
    level = float(values[0])
    trend = float(values[1] - values[0]) if len(values) > 1 else 0.0
    fitted = np.zeros(len(values))
    fitted[0] = values[0]
    for t in range(1, len(values)):
        fitted[t] = level + trend
        prev = level
        level = alpha * values[t] + (1 - alpha) * (level + trend)
        trend = beta * (level - prev) + (1 - beta) * trend
    return fitted, level, trend


def _best_params(values: np.ndarray, grid, metric: str = "mad") -> tuple[float, float]:
    """(α, β) dengan galat in-sample terendah. Seri → kombinasi pertama (urutan grid)."""
    err_fn = _METRICS.get(metric, mad)
    best, best_err = (grid[0], grid[0]), float("inf")
    for alpha, beta in itertools.product(grid, grid):
        fitted, _, _ = _holt(values, alpha, beta)
        err = err_fn(values[_SKIP:], fitted[_SKIP:]) if len(values) > _SKIP else 0.0
        if err < best_err:
            best, best_err = (alpha, beta), err
    return best


def _project(level: float, trend: float, steps: int) -> np.ndarray:
    return np.maximum(level + trend * np.arange(1, steps + 1), 0.0)


def forecast_des_holt(df, horizon: int, options: EngineOptions | None = None) -> EngineResult:
    settings = get_settings()
    options = options or EngineOptions()
    metric = options.es_alpha_metric if options.es_alpha_metric in _METRICS else "mad"
    series = to_period_series(df)
    train, test = train_test_split_series(series, horizon)

    train_values = train.to_numpy(dtype=float)
    alpha, beta = _best_params(train_values, options.es_alpha_grid, metric)
    _, level_train, trend_train = _holt(train_values, alpha, beta)
    test_pred = _project(level_train, trend_train, len(test))
    metrics = backtest_metrics(
        test.to_numpy(), test_pred, train_values, compute_mase=settings.COMPUTE_MASE
    )

    _, level, trend = _holt(series.to_numpy(dtype=float), alpha, beta)
    values = _project(level, trend, horizon)

    std = resid_std(test.to_numpy(), test_pred, series)
    points = build_points(series, values, std)
    n = len(options.es_alpha_grid)
    explanation = (
        f"Double Exponential Smoothing Holt (α={alpha}, β={beta}, dipilih dari {n * n} kombinasi "
        f"α × β dengan {metric.upper()} terendah) memuluskan level dan tren terpisah; "
        f"level {level:.2f}, tren {trend:+.2f} per periode. MAPE backtest: {metrics['mape']:.2f}%."
    )
    return EngineResult(
        forecast=points,
        explanation=explanation,
        hyperparameters={"variant": "holt", "alpha": alpha, "beta": beta, "alpha_metric": metric},
        **metrics,
    )

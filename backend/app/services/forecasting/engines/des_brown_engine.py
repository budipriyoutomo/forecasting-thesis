"""
Double Exponential Smoothing — varian Brown (satu parameter α), 1 fungsi (13 Des 2026).

  S'ₜ  = αDₜ + (1−α)S'ₜ₋₁            S''ₜ = αS'ₜ + (1−α)S''ₜ₋₁
  aₜ   = 2S'ₜ − S''ₜ                  bₜ   = α/(1−α) · (S'ₜ − S''ₜ)
  Fₜ₊ₘ = aₜ + bₜ·m

Inisialisasi default umum S'₁ = S''₁ = D₁ (thesis tidak menentukan). α dipilih dari grid
Pengaturan Forecast (`es_alpha_grid`, sama dengan SES) dengan galat in-sample one-step
terendah (`es_alpha_metric`). Proyeksi negatif dipotong ke 0 (demand tidak mungkin negatif).
Implementasi manual, bukan statsmodels. Keputusan: RECONCILIATION §"Double Exponential Smoothing".

Kontrak: docs/ARCHITECTURE.md §6.4 dan engines/README.md.
"""
import numpy as np

from app.config import get_settings
from app.services.forecasting.engines._common import build_points, resid_std
from app.services.forecasting.evaluation import backtest_metrics, mad, mape
from app.services.forecasting.metrics import train_test_split_series
from app.services.forecasting.preprocessing import to_period_series
from app.services.forecasting.types import EngineOptions, EngineResult

_METRICS = {"mad": mad, "mape": mape}


def _brown(values: np.ndarray, alpha: float) -> tuple[np.ndarray, float, float]:
    """Ramalan one-step in-sample + (aₜ, bₜ) periode terakhir."""
    s1 = s2 = float(values[0])
    a, b = s1, 0.0
    fitted = np.zeros(len(values))
    fitted[0] = values[0]
    for t in range(1, len(values)):
        fitted[t] = a + b
        s1 = alpha * values[t] + (1 - alpha) * s1
        s2 = alpha * s1 + (1 - alpha) * s2
        a, b = 2 * s1 - s2, alpha / (1 - alpha) * (s1 - s2)
    return fitted, a, b


def _best_alpha(values: np.ndarray, grid, metric: str = "mad") -> float:
    """α dengan galat in-sample one-step terendah (mulai t = 2). Seri → α pertama di grid."""
    err_fn = _METRICS.get(metric, mad)
    best_alpha, best_err = grid[0], float("inf")
    for alpha in grid:
        fitted, _, _ = _brown(values, alpha)
        err = err_fn(values[1:], fitted[1:]) if len(values) > 1 else 0.0
        if err < best_err:
            best_alpha, best_err = alpha, err
    return best_alpha


def _project(a: float, b: float, steps: int) -> np.ndarray:
    return np.maximum(a + b * np.arange(1, steps + 1), 0.0)


def forecast_des_brown(df, horizon: int, options: EngineOptions | None = None) -> EngineResult:
    settings = get_settings()
    options = options or EngineOptions()
    metric = options.es_alpha_metric if options.es_alpha_metric in _METRICS else "mad"
    series = to_period_series(df)
    train, test = train_test_split_series(series, horizon)

    train_values = train.to_numpy(dtype=float)
    alpha = _best_alpha(train_values, options.es_alpha_grid, metric)
    _, a_train, b_train = _brown(train_values, alpha)
    test_pred = _project(a_train, b_train, len(test))
    metrics = backtest_metrics(
        test.to_numpy(), test_pred, train_values, compute_mase=settings.COMPUTE_MASE
    )

    _, a, b = _brown(series.to_numpy(dtype=float), alpha)
    values = _project(a, b, horizon)

    std = resid_std(test.to_numpy(), test_pred, series)
    points = build_points(series, values, std)
    explanation = (
        f"Double Exponential Smoothing Brown (α={alpha}, dipilih dari {len(options.es_alpha_grid)} "
        f"kandidat α dengan {metric.upper()} terendah) memuluskan data dua kali untuk menangkap "
        f"tren; level {a:.2f}, tren {b:+.2f} per periode. MAPE backtest: {metrics['mape']:.2f}%."
    )
    return EngineResult(
        forecast=points,
        explanation=explanation,
        hyperparameters={"variant": "brown", "alpha": alpha, "alpha_metric": metric},
        **metrics,
    )

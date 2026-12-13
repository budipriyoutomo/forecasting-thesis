"""
Moving Average — 1 fungsi (v3.0). Fₜ₊₁ = rata-rata `n` periode terakhir;
proyeksi multi-periode REKURSIF (13 Des 2026): forecast periode sebelumnya ikut
masuk window periode berikutnya (Fₜ₊₂ = rata-rata(Dₜ₋ₙ₊₂..Dₜ, Fₜ₊₁)), sesuai
hitungan manual thesis — bukan flat;
n dari master data Pengaturan Forecast (`options.ma_window`, default 3; sebelum
19 Nov 2026 dari env MOVING_AVERAGE_WINDOW). Window lebih panjang dari data train →
seluruh data train dirata-rata. Baseline konvensional
pembanding metode ML (Bab III thesis).

Kontrak: docs/ARCHITECTURE.md §6.4 dan engines/README.md.
"""
import numpy as np

from app.config import get_settings
from app.services.forecasting.engines._common import build_points, resid_std
from app.services.forecasting.evaluation import backtest_metrics
from app.services.forecasting.metrics import train_test_split_series
from app.services.forecasting.preprocessing import to_period_series
from app.services.forecasting.types import EngineOptions, EngineResult


def _rolling_ma(history, window: int, steps: int) -> np.ndarray:
    """Proyeksi rekursif: tiap forecast ditambahkan ke histori sebelum langkah berikutnya."""
    hist = [float(v) for v in history[-window:]]
    out = []
    for _ in range(steps):
        nxt = float(np.mean(hist[-window:]))
        out.append(nxt)
        hist.append(nxt)
    return np.array(out, dtype=float)


def forecast_moving_average(df, horizon: int, options: EngineOptions | None = None) -> EngineResult:
    settings = get_settings()
    options = options or EngineOptions()
    window = max(1, int(options.ma_window))

    series = to_period_series(df)
    train, test = train_test_split_series(series, horizon)

    # Backtest: proyeksi rekursif dari data train, dibandingkan holdout.
    test_pred = _rolling_ma(train.to_numpy(), window, len(test))
    metrics = backtest_metrics(
        test.to_numpy(), test_pred, train.to_numpy(), compute_mase=settings.COMPUTE_MASE
    )

    # Forecast final: proyeksi rekursif dari SELURUH data sepanjang horizon.
    values = _rolling_ma(series.to_numpy(), window, horizon)
    final_ma = float(values[0])

    std = resid_std(test.to_numpy(), test_pred, series)
    points = build_points(series, values, std)
    explanation = (
        f"Moving Average (window {window}): periode pertama = rata-rata {window} periode "
        f"terakhir ({final_ma:.2f}); periode berikutnya rekursif (forecast sebelumnya "
        f"ikut dirata-rata). MAPE backtest: {metrics['mape']:.2f}% — "
        f"makin kecil makin akurat."
    )
    return EngineResult(
        forecast=points, explanation=explanation, hyperparameters={"window": window}, **metrics
    )

"""7 Des 2026 (pilihan A user) — satu baris demand per periode bila produk punya beberapa upload.

Sebelumnya seluruh baris upload ikut terbaca dan `to_period_series` MENJUMLAH actual per bulan →
histori 2–3× (run a2319333: YD03 dibaca dari 3 upload). Aturan: actual = upload terbaru;
planning & forecast_existing = upload terbaru yang MENGISI kolom itu.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.services.demand_rows import latest_per_period


def _row(period, actual, planning=None, forecast_existing=None, code="YD03", session="s"):
    return SimpleNamespace(
        period=period, actual=Decimal(actual), product_code=code, upload_session_id=session,
        planning=None if planning is None else Decimal(planning),
        forecast_existing=None if forecast_existing is None else Decimal(forecast_existing),
    )


def test_satu_upload_tidak_berubah_dan_urut_periode():
    rows = [_row(date(2024, 2, 1), 20, 21), _row(date(2024, 1, 1), 10, 11)]
    out = latest_per_period(rows)
    assert [(r.period, r.actual, r.planning) for r in out] == [
        (date(2024, 1, 1), Decimal(10), Decimal(11)), (date(2024, 2, 1), Decimal(20), Decimal(21)),
    ]


def test_beberapa_upload_actual_terbaru_planning_dari_yang_mengisi():
    # urut upload lama → baru: KBY (punya planning) lalu YD (tanpa planning) dua kali
    rows = [
        _row(date(2024, 1, 1), 100, planning=105, forecast_existing=90, code="KBYBB 200", session="kby"),
        _row(date(2024, 1, 1), 102, code="YD03", session="yd1"),
        _row(date(2024, 1, 1), 103, code="YD03", session="yd2"),
    ]
    [r] = latest_per_period(rows)
    assert r.actual == Decimal(103)  # dipakai SEKALI, bukan 100 + 102 + 103
    assert r.planning == Decimal(105) and r.forecast_existing == Decimal(90)
    assert r.product_code == "YD03" and r.upload_session_id == "yd2"


def test_planning_upload_terbaru_menang_bila_keduanya_mengisi():
    rows = [_row(date(2024, 1, 1), 100, planning=105, session="a"), _row(date(2024, 1, 1), 100, planning=99, session="b")]
    assert latest_per_period(rows)[0].planning == Decimal(99)


def test_baris_asli_tidak_diubah():
    old, new = _row(date(2024, 1, 1), 100, planning=105, session="a"), _row(date(2024, 1, 1), 103, session="b")
    out = latest_per_period([old, new])
    assert out[0] is not new and new.planning is None and old.actual == Decimal(100)


def test_kosong():
    assert latest_per_period([]) == []

"""
Swap v3.0 — endpoint /api/v1/forecast berbasis PRODUK jadi.

ForecastRunService dirakit dari fake in-memory (tanpa DB) lewat dependency_overrides.
Engine forecasting ASLI dipakai dengan fixture dense.
"""
import pytest

from app.api.deps import (
    get_forecast_run_service,
    get_forecast_selection_service,
    get_forecast_settings_service,
)
from app.main import app
from app.services.forecast_run_service import ForecastRunService
from app.services.forecast_selection_service import ForecastSelectionService
from app.services.override_service import OverrideService
from tests.unit.test_forecast_selection_service import FakeOverrideRepo
from app.services.forecast_settings_service import ForecastSettingsService
from tests.unit.test_forecast_settings_service import FakeSettingsRepo, _factory
from tests.unit.test_forecast_run_service import (
    FakeDemandRepo,
    FakeForecastRepo,
    FakeProductRepo,
    _product,
    _rows,
)


def _override(products, rows_by_product):
    repo = FakeForecastRepo()
    service = ForecastRunService(
        forecast_repo=repo,
        products=FakeProductRepo(products),
        demand=FakeDemandRepo(rows_by_product),
    )
    overrides = FakeOverrideRepo()
    selection = ForecastSelectionService(
        repo, overrides, OverrideService(overrides, {"forecast_result": repo.get_result})
    )
    app.dependency_overrides[get_forecast_run_service] = lambda: service
    app.dependency_overrides[get_forecast_selection_service] = lambda: selection
    return service


@pytest.fixture(autouse=True)
def _clear():
    yield
    app.dependency_overrides.pop(get_forecast_run_service, None)
    app.dependency_overrides.pop(get_forecast_selection_service, None)
    app.dependency_overrides.pop(get_forecast_settings_service, None)


def _override_settings(row=None):
    app.dependency_overrides[get_forecast_settings_service] = lambda: ForecastSettingsService(
        FakeSettingsRepo(row), factory=_factory
    )


@pytest.mark.asyncio
async def test_list_methods(client, auth_headers):
    _override_settings()
    res = await client.get("/api/v1/forecast/methods", headers=auth_headers)

    assert res.status_code == 200
    methods = res.json()["data"]["methods"]
    assert "moving_average" in methods and "xgboost" in methods  # metode aktif v3.0
    assert "ets" not in methods  # legacy, nonaktif default (docs §6.9)


@pytest.mark.asyncio
async def test_list_methods_dari_master_data(client, auth_headers):
    _override_settings(_factory(enabled_methods=["xgboost", "moving_average"]))
    res = await client.get("/api/v1/forecast/methods", headers=auth_headers)

    assert res.json()["data"]["methods"] == ["moving_average", "xgboost"]


@pytest.mark.asyncio
async def test_create_run_auto_mode(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1"], "horizon": 7, "method": None}

    res = await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)

    assert res.status_code == 201
    body = res.json()
    assert body["success"] is True
    assert body["data"]["run"]["status"] == "COMPLETED"
    assert body["data"]["run"]["n_completed"] == 1
    result = body["data"]["results"][0]
    assert result["selection_mode"] == "auto"
    assert result["product_id"] == "p1"
    assert result["id"]
    # 23 Nov 2026 — sistem memilih metode terbaik + analisis alasannya
    assert result["selection_status"] == "SELECTED"
    assert result["method_used"] == result["candidates_evaluated"][0]["method"]
    assert result["candidates_evaluated"][0]["rank"] == 1
    assert len(result["forecast"]) == 7
    assert all(len(c["forecast"]) == 7 for c in result["candidates_evaluated"])
    assert body["data"]["run"]["n_pending_selection"] == 0
    analysis = result["selection_analysis"]
    assert analysis["best_method"] == result["method_used"]
    assert analysis["summary"] and analysis["reasons"]
    assert "ranking_metric" not in body["data"]["run"]
    assert result["status_reason"] is None
    assert len(result["history"]) == 24 and set(result["history"][0]) == {"date", "value"}


@pytest.mark.asyncio
async def test_create_run_manual_mode(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1"], "horizon": 7, "method": "moving_average"}

    res = await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)

    assert res.status_code == 201
    assert res.json()["data"]["results"][0]["method_used"] == "moving_average"
    assert res.json()["data"]["results"][0]["selection_mode"] == "manual"
    assert res.json()["data"]["results"][0]["selection_status"] == "SELECTED"
    assert len(res.json()["data"]["results"][0]["forecast"]) == 7
    assert res.json()["data"]["run"]["n_pending_selection"] == 0
    assert res.json()["data"]["results"][0]["selection_analysis"] is None


@pytest.mark.asyncio
async def test_create_run_unsupported_method_400(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1"], "horizon": 7, "method": "prophet"}

    res = await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)

    assert res.status_code == 400
    assert res.json()["error"]["code"] == "UNSUPPORTED_FORECAST_METHOD"


@pytest.mark.asyncio
async def test_create_run_product_not_found_404(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1", "ghost"], "horizon": 7}

    res = await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)

    assert res.status_code == 404
    assert res.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


@pytest.mark.asyncio
async def test_create_run_insufficient_data_ditandai(client, auth_headers, too_short_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(too_short_df)})
    payload = {"product_ids": ["p1"], "horizon": 7}

    res = await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)

    assert res.status_code == 201  # run selesai; kegagalan per produk
    assert res.json()["data"]["results"][0]["status"] == "INSUFFICIENT_DATA"
    assert res.json()["data"]["run"]["n_failed"] == 1
    # CR v3.6 §7.1/§7.2 — alasan gagal & histori aktual ikut di result
    assert "minimal" in res.json()["data"]["results"][0]["status_reason"]
    assert len(res.json()["data"]["results"][0]["history"]) == 5


@pytest.mark.asyncio
async def test_create_run_validation_product_ids_kosong_422(client, auth_headers):
    _override([], {})
    res = await client.post(
        "/api/v1/forecast/runs", headers=auth_headers, json={"product_ids": [], "horizon": 7}
    )
    assert res.status_code == 422  # Pydantic (min_length=1)


@pytest.mark.asyncio
async def test_create_run_without_auth(client, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1"], "horizon": 7}

    res = await client.post("/api/v1/forecast/runs", json=payload)

    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_get_run_polling(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    created = await client.post(
        "/api/v1/forecast/runs", headers=auth_headers, json={"product_ids": ["p1"], "horizon": 7}
    )
    run_id = created.json()["data"]["run"]["run_id"]

    res = await client.get(f"/api/v1/forecast/runs/{run_id}", headers=auth_headers)

    assert res.status_code == 200
    assert res.json()["data"]["run"]["run_id"] == run_id


@pytest.mark.asyncio
async def test_get_run_not_found_404(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})

    res = await client.get("/api/v1/forecast/runs/ghost-run", headers=auth_headers)

    assert res.status_code == 404
    assert res.json()["error"]["code"] == "FORECAST_RUN_NOT_FOUND"


@pytest.mark.asyncio
async def test_list_results_per_product(client, auth_headers, smooth_df):
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    await client.post(
        "/api/v1/forecast/runs", headers=auth_headers, json={"product_ids": ["p1"], "horizon": 7}
    )

    res = await client.get("/api/v1/forecast/results?product_id=p1", headers=auth_headers)

    assert res.status_code == 200
    assert len(res.json()["data"]) == 1
    assert res.json()["data"][0]["product_id"] == "p1"


@pytest.mark.asyncio
async def test_endpoint_material_requirements_sudah_tidak_ada(client, auth_headers, smooth_df):
    """Guard regresi: forecast produk-only — rute breakdown BOM dihapus (404)."""
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    created = await client.post(
        "/api/v1/forecast/runs", headers=auth_headers, json={"product_ids": ["p1"], "horizon": 7}
    )
    run_id = created.json()["data"]["run"]["run_id"]

    res = await client.get(
        f"/api/v1/forecast/runs/{run_id}/material-requirements", headers=auth_headers
    )

    assert res.status_code == 404


# ── Fase 11.15: planner memilih metode per produk ──


async def _auto_run(client, auth_headers, smooth_df, pids=("p1",)):
    _override([_product(p, f"SKU-{p}") for p in pids], {p: _rows(smooth_df) for p in pids})
    res = await client.post(
        "/api/v1/forecast/runs", headers=auth_headers, json={"product_ids": list(pids), "horizon": 7}
    )
    return res.json()["data"]


@pytest.mark.asyncio
async def test_pilih_metode_per_hasil(client, auth_headers, smooth_df):
    data = await _auto_run(client, auth_headers, smooth_df)
    result_id = data["results"][0]["id"]

    res = await client.post(
        f"/api/v1/forecast/results/{result_id}/selection",
        headers=auth_headers,
        json={"method": "xgboost", "reason": "Pola musiman"},
    )

    assert res.status_code == 200
    out = res.json()["data"]
    assert out["method_used"] == "xgboost"
    assert out["selection_status"] == "SELECTED"
    assert out["selection_reason"] == "Pola musiman"
    assert len(out["forecast"]) == 7

    run = await client.get(f"/api/v1/forecast/runs/{data['run']['run_id']}", headers=auth_headers)
    assert run.json()["data"]["results"][0]["method_used"] == "xgboost"
    assert run.json()["data"]["run"]["n_pending_selection"] == 0
    # Ganti metode tidak menghilangkan histori & analisis pemilihan sistem
    assert len(out["history"]) == 24
    assert out["selection_analysis"]["best_method"] == data["results"][0]["method_used"]


@pytest.mark.asyncio
async def test_pilih_metode_tanpa_alasan_400(client, auth_headers, smooth_df):
    data = await _auto_run(client, auth_headers, smooth_df)

    res = await client.post(
        f"/api/v1/forecast/results/{data['results'][0]['id']}/selection",
        headers=auth_headers,
        json={"method": "xgboost", "reason": " "},
    )

    assert res.status_code == 400
    assert res.json()["error"]["code"] == "OVERRIDE_REASON_REQUIRED"


@pytest.mark.asyncio
async def test_pilih_metode_tidak_tersedia_400(client, auth_headers, smooth_df):
    data = await _auto_run(client, auth_headers, smooth_df)

    res = await client.post(
        f"/api/v1/forecast/results/{data['results'][0]['id']}/selection",
        headers=auth_headers,
        json={"method": "prophet", "reason": "coba"},
    )

    assert res.status_code == 400
    assert res.json()["error"]["code"] == "UNSUPPORTED_FORECAST_METHOD"


@pytest.mark.asyncio
async def test_pilih_metode_hasil_tidak_ada_404(client, auth_headers, smooth_df):
    await _auto_run(client, auth_headers, smooth_df)

    res = await client.post(
        "/api/v1/forecast/results/00000000-0000-0000-0000-00000000dead/selection",
        headers=auth_headers,
        json={"method": "xgboost", "reason": "coba"},
    )

    assert res.status_code == 404
    assert res.json()["error"]["code"] == "OVERRIDE_TARGET_NOT_FOUND"


@pytest.mark.asyncio
async def test_pilih_metode_tanpa_token_401(client, smooth_df, auth_headers):
    data = await _auto_run(client, auth_headers, smooth_df)

    res = await client.post(
        f"/api/v1/forecast/results/{data['results'][0]['id']}/selection",
        json={"method": "xgboost", "reason": "coba"},
    )

    assert res.status_code == 401


@pytest.mark.asyncio
async def test_pilih_metode_semua_produk(client, auth_headers, smooth_df):
    data = await _auto_run(client, auth_headers, smooth_df, pids=("p1", "p2"))
    run_id = data["run"]["run_id"]

    res = await client.post(
        f"/api/v1/forecast/runs/{run_id}/selection",
        headers=auth_headers,
        json={"method": "moving_average", "reason": "Standar planner"},
    )

    assert res.status_code == 200
    out = res.json()["data"]
    assert out["n_selected"] == 2
    assert out["skipped_product_ids"] == []
    assert {r["method_used"] for r in out["results"]} == {"moving_average"}


@pytest.mark.asyncio
async def test_pilih_metode_semua_produk_run_tidak_ada_404(client, auth_headers, smooth_df):
    await _auto_run(client, auth_headers, smooth_df)

    res = await client.post(
        "/api/v1/forecast/runs/ghost/selection",
        headers=auth_headers,
        json={"method": "moving_average", "reason": "x"},
    )

    assert res.status_code == 404
    assert res.json()["error"]["code"] == "FORECAST_RUN_NOT_FOUND"


@pytest.mark.asyncio
async def test_pilih_metode_semua_produk_validasi_422(client, auth_headers, smooth_df):
    data = await _auto_run(client, auth_headers, smooth_df)

    res = await client.post(
        f"/api/v1/forecast/runs/{data['run']['run_id']}/selection",
        headers=auth_headers,
        json={"reason": "x"},
    )

    assert res.status_code == 422


@pytest.mark.asyncio
async def test_list_runs_milik_user(client, auth_headers, smooth_df):
    # 20 Nov 2026 — pemilih run halaman Kedatangan Material
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1"], "horizon": 7, "method": "moving_average"}
    run_id = (await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)).json()["data"]["run"]["run_id"]

    res = await client.get("/api/v1/forecast/runs", headers=auth_headers)

    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert [r["run_id"] for r in body["data"]] == [run_id]
    # CR v3.6 §1 — counts per run (additive) untuk tabel daftar run
    assert set(body["data"][0]) == {
        "run_id", "status", "horizon", "horizon_unit", "created_at", "created_by",
        "n_products", "n_completed", "n_failed", "n_pending_selection", "has_planning",
        "external_variables",
    }
    assert body["data"][0]["n_products"] == 1
    assert body["data"][0]["n_completed"] == 1
    assert body["data"][0]["n_pending_selection"] == 0  # mode manual langsung berlaku
    assert body["data"][0]["has_planning"] is False
    assert body["data"][0]["external_variables"] == []  # Moving Average tidak memakai exog


@pytest.mark.asyncio
async def test_list_runs_menampilkan_run_user_lain_dengan_pembuat(client, auth_headers):
    # CR v3.5 §3.4 Opsi A: Purchasing/Viewer perlu melihat run buatan PPIC.
    from types import SimpleNamespace

    repo = _override([], {})._repo
    repo.runs["rx"] = SimpleNamespace(
        id="rx", user_id="someone-else", status="done", horizon=3, horizon_unit="months",
        created_at=None, created_by="PPIC Planner",
    )

    res = await client.get("/api/v1/forecast/runs", headers=auth_headers)

    assert res.json()["data"] == [
        {"run_id": "rx", "status": "done", "horizon": 3, "horizon_unit": "months",
         "created_at": None, "created_by": "PPIC Planner",
         "n_products": 0, "n_completed": 0, "n_failed": 0, "n_pending_selection": 0,
         "has_planning": False, "external_variables": []}
    ]


@pytest.mark.asyncio
async def test_list_runs_tanpa_token_401(client):
    res = await client.get("/api/v1/forecast/runs")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_list_runs_has_planning_dari_proyeksi_stok(client, auth_headers, smooth_df):
    # CR v3.6 §1 — has_planning = run sudah punya proyeksi stok (pipeline perencanaan).
    _override([_product("p1", "SKU-001")], {"p1": _rows(smooth_df)})
    payload = {"product_ids": ["p1"], "horizon": 3, "method": "moving_average"}
    run_id = (await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)).json()["data"]["run"]["run_id"]

    class FakeProjections:
        async def list_by_run(self, rid):
            return [object()] if str(rid) == run_id else []

    selection = app.dependency_overrides[get_forecast_selection_service]()
    selection._projections = FakeProjections()

    res = await client.get("/api/v1/forecast/runs", headers=auth_headers)

    assert res.json()["data"][0]["has_planning"] is True


@pytest.mark.asyncio
async def test_list_runs_external_variables_dari_metode_berlaku(client, auth_headers, smooth_df):
    # Gabungan unik lintas produk; mengikuti metode BERLAKU (penggantian planner ikut terbaca).
    service = _override(
        [_product("p1", "SKU-001"), _product("p2", "SKU-002")],
        {"p1": _rows(smooth_df), "p2": _rows(smooth_df)},
    )
    payload = {"product_ids": ["p1", "p2"], "horizon": 3, "method": "moving_average"}
    run_id = (await client.post("/api/v1/forecast/runs", headers=auth_headers, json=payload)).json()["data"]["run"]["run_id"]
    first, second = await service._repo.list_results(run_id)
    first.hyperparameters = {"exog_used": ["suhu", "promo"], "exog_dropped": {"inflasi": "constant"}}
    second.hyperparameters = {"exog_used": ["suhu", "gt_yogurt"], "exog_dropped": {}}

    async def listed():
        res = await client.get("/api/v1/forecast/runs", headers=auth_headers)
        return res.json()["data"][0]["external_variables"]

    assert await listed() == ["gt_yogurt", "promo", "suhu"]

    # Planner mengganti ke Moving Average (kandidat tanpa exog) → tidak ada variabel dipakai.
    res = await client.post(
        f"/api/v1/forecast/runs/{run_id}/selection",
        headers=auth_headers,
        json={"method": "moving_average", "reason": "uji"},
    )
    assert res.status_code == 200
    assert await listed() == []

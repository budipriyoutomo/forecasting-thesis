"""
Endpoint reorder — /api/v1/reorder (Fase 5), docs/ARCHITECTURE.md §4/§5.

POST /reorder/recommendations  → generate + persist untuk satu run.
GET  /reorder/recommendations  → list (filter status: urgent/safe/overstock).

Semua perhitungan lewat ReorderService (fungsi murni compute_reorder), tidak inline.
"""
from typing import Literal

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.api.deps import (
    CurrentUser,
    get_current_user,
    get_export_service,
    get_reorder_service,
    require_permission,
)
from app.schemas.reorder import ReorderGenerateRequest, ReorderRecommendationOut
from app.services.export_service import ExportService
from app.services.reorder_service import ReorderService

router = APIRouter(prefix="/reorder", tags=["reorder"])

# 23 Nov 2026 — input perhitungan SS/ROP/EOQ (lihat ReorderRecommendationOut)
CALC_INPUT_FIELDS = (
    "mu_period", "sigma_period", "period_days", "lead_time_days_used", "z_value",
    "service_level_pct_used", "eoq_raw_qty", "ordering_cost_per_order", "holding_cost_per_unit",
    # CR 1 Des 2026 — σ harian dari pemakaian aktual vs standar
    "sigma_daily", "sigma_source", "usage_actual_total", "usage_standard_total", "usage_periods",
)


def _out(rec, override=None) -> dict:
    """`override` = (qty, Override) yang berlaku untuk material ini, atau None."""
    rec_id = getattr(rec, "id", None)
    ov_qty, ov = override if override else (None, None)
    return ReorderRecommendationOut(
        id=str(rec_id) if rec_id is not None else None,
        material_id=str(rec.material_id),
        safety_stock=rec.safety_stock,
        reorder_point=rec.reorder_point,
        recommended_order_qty=rec.recommended_order_qty,
        status=rec.status,
        buffer_stock=getattr(rec, "buffer_stock", None),
        waste_factor=getattr(rec, "waste_factor", None),
        eoq_method=getattr(rec, "eoq_method", None),
        item_status=getattr(rec, "item_status", None),
        annual_demand=getattr(rec, "annual_demand", None),
        unit_price_used=getattr(rec, "unit_price_used", None),
        holding_rate_used=getattr(rec, "holding_rate_used", None),
        current_stock_used=getattr(rec, "current_stock_used", None),
        stock_source=getattr(rec, "stock_source", None),
        eoq_qty=getattr(rec, "eoq_qty", None),
        ordering_cost=getattr(rec, "ordering_cost", None),
        holding_cost=getattr(rec, "holding_cost", None),
        total_inventory_cost=getattr(rec, "total_inventory_cost", None),
        rop_formula_used=getattr(rec, "rop_formula_used", None),
        order_qty_policy_used=getattr(rec, "order_qty_policy_used", None),
        order_up_to_level=getattr(rec, "order_up_to_level", None),
        moq_used=getattr(rec, "moq_used", None),
        safety_stock_system=getattr(rec, "safety_stock_system", None),
        buffer_stock_system=getattr(rec, "buffer_stock_system", None),
        service_level_effective=getattr(rec, "service_level_effective", None),
        adjustment_source=getattr(rec, "adjustment_source", None),
        **{f: getattr(rec, f, None) for f in CALC_INPUT_FIELDS},
        override_qty=Decimal(str(ov_qty)) if ov_qty is not None else None,
        override_reason=getattr(ov, "reason", None),
        override_at=ov.created_at.isoformat() if getattr(ov, "created_at", None) else None,
    ).model_dump(mode="json")


@router.post("/recommendations", status_code=201)
async def generate_recommendations(
    payload: ReorderGenerateRequest,
    current_user: CurrentUser = Depends(require_permission("planning.run")),
    service: ReorderService = Depends(get_reorder_service),
):
    recs = await service.generate_for_run(current_user.user_id, payload.run_id, payload.current_stock)
    ovs = await service.override_map(payload.run_id)
    data = [_out(r, ovs.get(str(r.material_id))) for r in recs]
    return {"success": True, "data": data, "message": "Rekomendasi reorder dibuat"}


@router.get("/recommendations/export")
async def export_recommendations(
    run_id: str = Query(...),
    format: Literal["xlsx", "pdf"] = Query(default="xlsx"),
    current_user: CurrentUser = Depends(get_current_user),
    service: ExportService = Depends(get_export_service),
):
    content, filename, mime = await service.export_reorder(current_user.user_id, run_id, format)
    return Response(
        content=content,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/recommendations")
async def list_recommendations(
    run_id: str = Query(...),
    status: str | None = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    service: ReorderService = Depends(get_reorder_service),
):
    recs = await service.list_for_run(current_user.user_id, run_id, status)
    ovs = await service.override_map(run_id)
    return {"success": True, "data": [_out(r, ovs.get(str(r.material_id))) for r in recs]}

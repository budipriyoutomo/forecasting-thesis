"""
Shared FastAPI dependencies — auth, RBAC, service wiring.
"""
import jwt
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.repositories.bom_repository import SqlBomRepository
from app.repositories.capacity_adjustment_repository import SqlCapacityAdjustmentRepository
from app.repositories.cost_template_repository import SqlCostTemplateRepository
from app.repositories.demand_history_repository import SqlDemandHistoryRepository
from app.repositories.external_variable_repository import SqlExternalVariableRepository
from app.repositories.forecast_repository import SqlForecastRepository
from app.repositories.forecast_settings_repository import SqlForecastSettingsRepository
from app.repositories.inventory_metrics_repository import SqlInventoryMetricsRepository
from app.repositories.inventory_repository import SqlStockSnapshotRepository
from app.repositories.material_component_repository import SqlMaterialComponentRepository
from app.repositories.material_repository import SqlMaterialRepository
from app.repositories.material_usage_repository import SqlMaterialUsageRepository
from app.repositories.override_repository import SqlOverrideRepository
from app.repositories.product_repository import SqlProductRepository
from app.repositories.reorder_repository import SqlReorderRepository
from app.repositories.stock_projection_repository import SqlStockProjectionRepository
from app.repositories.upload_session_repository import (
    SqlUploadSessionRepository,
)
from app.repositories.user_repository import SqlUserRepository
from app.repositories.warehouse_repository import (
    SqlWarehouseConfigRepository,
    SqlWarehouseValidationRepository,
)
from app.services.auth_service import AuthService
from app.services.bom_service import BomService
from app.services.capacity_adjustment_service import CapacityAdjustmentReader, CapacityAdjustmentService
from app.services.cost_service import CostService
from app.services.cost_template_service import CostTemplateService
from app.services.dashboard_service import DashboardService
from app.services.inventory_data_service import StockSnapshotService
from app.services.inventory_metrics_service import InventoryMetricsService
from app.services.export_service import ExportService
from app.services.external_variable_service import ExternalVariableService
from app.services.forecast_run_service import ForecastRunService
from app.services.forecast_selection_service import ForecastSelectionService
from app.services.forecast_settings_service import ForecastSettingsService
from app.services.material_component_service import MaterialComponentService
from app.services.material_service import MaterialService
from app.services.material_usage_service import MaterialUsageService
from app.services.override_service import OverrideService
from app.services.planning_pipeline_service import PlanningPipelineService
from app.services.product_service import ProductService
from app.services.reorder_service import ReorderService
from app.services.stock_projection_service import StockProjectionService
from app.services.storage_service import StorageService, build_s3_client
from app.services.dev_auth import build_authenticator
from app.services.upload_service import UploadService
from app.services.user_service import UserService
from app.services.warehouse_service import WarehouseService
from app.utils.auth import decode_access_token
from app.utils.permissions import PERMISSIONS
from app.utils.exceptions import (
    AuthTokenExpiredError,
    AuthTokenMissingOrInvalidError,
    ForbiddenRoleError,
    StorageUploadFailedError,
)


class CurrentUser:
    def __init__(self, user_id: str, role: str):
        self.user_id = user_id
        self.role = role


async def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthTokenMissingOrInvalidError("Authorization header tidak ada atau tidak valid")

    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise AuthTokenExpiredError("Token sudah kadaluarsa")
    except jwt.InvalidTokenError:
        raise AuthTokenMissingOrInvalidError("Token tidak valid")

    return CurrentUser(user_id=payload["sub"], role=payload.get("role", "ppic"))


def require_role(*roles: str):
    """RBAC dependency (FR-8.2). Contoh: `Depends(require_role("admin", "ppic"))`.

    Role user diambil dari token; kalau tidak termasuk `roles` → 403 AUTH_FORBIDDEN.
    """

    async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise ForbiddenRoleError("Role Anda tidak diizinkan mengakses resource ini.")
        return user

    return checker


def require_permission(action: str):
    """RBAC per aksi (CR v3.5 §3.6) — role dibaca dari `app/utils/permissions.py`.

    Contoh: `dependencies=[Depends(require_permission("forecast.run"))]`. Action yang
    tidak terdaftar → KeyError saat import router (gagal cepat, bukan diam-diam terbuka).
    """
    return require_role(*PERMISSIONS[action])


def get_auth_service(session: AsyncSession = Depends(get_db)) -> AuthService:
    # Authenticator dipilih per-environment: Supabase Auth, atau dev login lokal
    # kalau ENVIRONMENT=development + DEV_AUTH_ENABLED (app/services/dev_auth.py).
    return AuthService(SqlUserRepository(session), build_authenticator())


def get_user_service(session: AsyncSession = Depends(get_db)) -> UserService:
    return UserService(SqlUserRepository(session))


def get_material_service(session: AsyncSession = Depends(get_db)) -> MaterialService:
    return MaterialService(SqlMaterialRepository(session))


def get_product_service(session: AsyncSession = Depends(get_db)) -> ProductService:
    return ProductService(SqlProductRepository(session), demand=SqlDemandHistoryRepository(session))


def get_bom_service(session: AsyncSession = Depends(get_db)) -> BomService:
    return BomService(
        repo=SqlBomRepository(session),
        products=SqlProductRepository(session),
        materials=SqlMaterialRepository(session),
    )


def optional_storage() -> StorageService | None:
    """Object storage bila dikonfigurasi, else None (best-effort: upload & export tetap jalan).
    Storage yang terkonfigurasi tapi gagal tetap STORAGE_UPLOAD_FAILED saat dipakai."""
    try:
        return StorageService(build_s3_client())
    except StorageUploadFailedError:
        return None


def get_upload_service(session: AsyncSession = Depends(get_db)) -> UploadService:
    # Dulu build_s3_client() di sini membuat SEMUA endpoint /uploads (termasuk GET riwayat)
    # gagal 503 bila S3_* kosong — sebelum file sempat divalidasi.
    return UploadService(
        storage=optional_storage(),
        sessions=SqlUploadSessionRepository(session),
        demand=SqlDemandHistoryRepository(session),
        products=SqlProductRepository(session),
    )


def get_forecast_run_service(session: AsyncSession = Depends(get_db)) -> ForecastRunService:
    return ForecastRunService(
        forecast_repo=SqlForecastRepository(session),
        products=SqlProductRepository(session),
        demand=SqlDemandHistoryRepository(session),
        settings=ForecastSettingsService(SqlForecastSettingsRepository(session)),
        external=ExternalVariableService(SqlExternalVariableRepository(session), SqlProductRepository(session)),
    )


def get_external_variable_service(session: AsyncSession = Depends(get_db)) -> ExternalVariableService:
    return ExternalVariableService(
        SqlExternalVariableRepository(session),
        SqlProductRepository(session),
        demand=SqlDemandHistoryRepository(session),
    )


def get_forecast_settings_service(session: AsyncSession = Depends(get_db)) -> ForecastSettingsService:
    return ForecastSettingsService(SqlForecastSettingsRepository(session))


def _material_usage(session: AsyncSession) -> MaterialUsageService:
    return MaterialUsageService(
        SqlMaterialUsageRepository(session),
        materials=SqlMaterialRepository(session),
        products=SqlProductRepository(session),
        boms=SqlBomRepository(session),
    )


def get_material_usage_service(session: AsyncSession = Depends(get_db)) -> MaterialUsageService:
    return _material_usage(session)


def get_material_component_service(session: AsyncSession = Depends(get_db)) -> MaterialComponentService:
    return MaterialComponentService(
        SqlMaterialComponentRepository(session),
        materials=SqlMaterialRepository(session),
        products=SqlProductRepository(session),
        boms=SqlBomRepository(session),
    )


def get_reorder_service(session: AsyncSession = Depends(get_db)) -> ReorderService:
    return ReorderService(
        reorder_repo=SqlReorderRepository(session),
        forecast_repo=_selected_forecast(session),
        boms=SqlBomRepository(session),
        materials=SqlMaterialRepository(session),
        cost_templates=SqlCostTemplateRepository(session),
        usage=_material_usage(session),
        settings=ForecastSettingsService(SqlForecastSettingsRepository(session)),
        stock=_stock(session),
        overrides=get_override_service(session),
        adjustments=CapacityAdjustmentReader(SqlCapacityAdjustmentRepository(session)),
        warehouse_configs=SqlWarehouseConfigRepository(session),
    )


def get_export_service(session: AsyncSession = Depends(get_db)) -> ExportService:
    # Storage best-effort: kalau object storage belum dikonfigurasi, export tetap jalan
    # (file diunduh langsung), arsip ke storage di-skip.
    storage = optional_storage()
    return ExportService(
        forecast_repo=_selected_forecast(session),
        reorder_repo=SqlReorderRepository(session),
        storage=storage,
        projections=SqlStockProjectionRepository(session),
        metrics_repo=SqlInventoryMetricsRepository(session),
        materials=SqlMaterialRepository(session),
        products=SqlProductRepository(session),
        overrides=get_override_service(session),
    )


def get_warehouse_service(session: AsyncSession = Depends(get_db)) -> WarehouseService:
    return WarehouseService(
        config_repo=SqlWarehouseConfigRepository(session),
        validation_repo=SqlWarehouseValidationRepository(session),
        forecast_repo=_selected_forecast(session),
        products=SqlProductRepository(session),
        materials=SqlMaterialRepository(session),
    )


def get_cost_template_service(session: AsyncSession = Depends(get_db)) -> CostTemplateService:
    return CostTemplateService(
        repo=SqlCostTemplateRepository(session),
        warehouse_configs=SqlWarehouseConfigRepository(session),
        stock=_stock(session),
    )


def _stock(session: AsyncSession) -> StockSnapshotService:
    return StockSnapshotService(SqlStockSnapshotRepository(session), SqlMaterialRepository(session))


def get_stock_snapshot_service(session: AsyncSession = Depends(get_db)) -> StockSnapshotService:
    return _stock(session)


def get_cost_service(session: AsyncSession = Depends(get_db)) -> CostService:
    return CostService(
        forecast_repo=_selected_forecast(session),
        reorder_repo=SqlReorderRepository(session),
        demand_repo=SqlDemandHistoryRepository(session),
        boms=SqlBomRepository(session),
        products=SqlProductRepository(session),
        cost_templates=SqlCostTemplateRepository(session),
        materials=SqlMaterialRepository(session),
        settings=ForecastSettingsService(SqlForecastSettingsRepository(session)),
        metrics_repo=SqlInventoryMetricsRepository(session),
        projections=SqlStockProjectionRepository(session),
        warehouse_configs=SqlWarehouseConfigRepository(session),
    )


def get_inventory_metrics_service(session: AsyncSession = Depends(get_db)) -> InventoryMetricsService:
    return InventoryMetricsService(
        forecast_repo=_selected_forecast(session),
        demand_repo=SqlDemandHistoryRepository(session),
        products=SqlProductRepository(session),
        metrics_repo=SqlInventoryMetricsRepository(session),
        projections=SqlStockProjectionRepository(session),
        boms=SqlBomRepository(session),
    )


def get_dashboard_service(session: AsyncSession = Depends(get_db)) -> DashboardService:
    return DashboardService(
        materials=SqlMaterialRepository(session),
        forecast_repo=_selected_forecast(session),
        reorder_repo=SqlReorderRepository(session),
        override_repo=SqlOverrideRepository(session),
        warehouse_repo=SqlWarehouseValidationRepository(session),
        inventory_metrics_repo=SqlInventoryMetricsRepository(session),
        # CR v3.6 §3 — produk melebihi kapasitas, periode kekurangan, TIC baseline
        products=SqlProductRepository(session),
        projections=SqlStockProjectionRepository(session),
        cost_service=get_cost_service(session),
    )


def _selected_forecast(session: AsyncSession) -> ForecastSelectionService:
    """Hasil forecast dengan metode pilihan planner diterapkan (Fase 11.15) — dipakai
    endpoint forecast & SEMUA service hilir sebagai `forecast_repo`."""
    return ForecastSelectionService(
        SqlForecastRepository(session),
        SqlOverrideRepository(session),
        get_override_service(session),
        projections=SqlStockProjectionRepository(session),
    )


def get_forecast_selection_service(session: AsyncSession = Depends(get_db)) -> ForecastSelectionService:
    return _selected_forecast(session)


def get_override_service(session: AsyncSession = Depends(get_db)) -> OverrideService:
    forecast_repo = SqlForecastRepository(session)
    reorder_repo = SqlReorderRepository(session)
    # Resolver polimorfik: target_type → cara mengambil objek target dari DB.
    resolvers = {
        "forecast_result": forecast_repo.get_result,
        "reorder_recommendation": reorder_repo.get_recommendation,
    }
    return OverrideService(SqlOverrideRepository(session), resolvers)


def get_stock_projection_service(session: AsyncSession = Depends(get_db)) -> StockProjectionService:
    return StockProjectionService(
        SqlStockProjectionRepository(session),
        forecast_repo=_selected_forecast(session),
        reorder_repo=SqlReorderRepository(session),
        boms=SqlBomRepository(session),
        demand_repo=SqlDemandHistoryRepository(session),
        products=SqlProductRepository(session),
        warehouse_configs=SqlWarehouseConfigRepository(session),
        stock=_stock(session),
        reorder_service=get_reorder_service(session),
        overrides=get_override_service(session),
        materials=SqlMaterialRepository(session),
    )


def get_planning_pipeline_service(session: AsyncSession = Depends(get_db)) -> PlanningPipelineService:
    return PlanningPipelineService(
        reorder=get_reorder_service(session),
        projection=get_stock_projection_service(session),
        metrics=get_inventory_metrics_service(session),
        cost=get_cost_service(session),
        capacity=get_capacity_adjustment_service(session),
    )


def get_capacity_adjustment_service(session: AsyncSession = Depends(get_db)) -> CapacityAdjustmentService:
    return CapacityAdjustmentService(
        SqlCapacityAdjustmentRepository(session),
        reorder=get_reorder_service(session),
        projection=get_stock_projection_service(session),
        settings=ForecastSettingsService(SqlForecastSettingsRepository(session)),
        materials=SqlMaterialRepository(session),
    )

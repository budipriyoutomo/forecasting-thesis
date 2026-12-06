"""
Pydantic schemas untuk endpoint upload — sesuai docs/ARCHITECTURE.md §4/§5.
"""
from pydantic import BaseModel


class UploadResponseData(BaseModel):
    session_id: str
    n_rows: int
    n_products_detected: int
    preview: list[dict]
    warnings: list[str]
    status: str  # "pending" | "validated"


class UploadSessionSummary(BaseModel):
    session_id: str
    file_name: str
    n_rows: int
    n_products_detected: int
    status: str
    created_at: str | None = None


def to_upload_response(session) -> UploadResponseData:
    return UploadResponseData(
        session_id=str(session.id),
        n_rows=session.n_rows,
        n_products_detected=session.n_products_detected,
        preview=list(session.preview_data or []),
        warnings=list(session.warnings or []),
        status=session.status,
    )


def to_upload_summary(session) -> UploadSessionSummary:
    return UploadSessionSummary(
        session_id=str(session.id),
        file_name=session.file_name,
        n_rows=session.n_rows,
        n_products_detected=session.n_products_detected,
        status=session.status,
        created_at=session.created_at.isoformat() if session.created_at else None,
    )


class UploadDemandRow(BaseModel):
    product_code: str
    period: str  # ISO date
    forecast_existing: float | None = None
    planning: float | None = None
    actual: float
    is_registered: bool  # product_code sudah ada di master data produk


class UploadRowsData(BaseModel):
    """Detail data demand satu upload — GET /uploads/{session_id}/rows (7 Des 2026)."""

    session_id: str
    file_name: str
    status: str
    n_rows: int
    n_products_detected: int
    created_at: str | None = None
    warnings: list[str]
    rows: list[UploadDemandRow]


def _num(value) -> float | None:
    return None if value is None else float(value)


def to_upload_rows(session, rows) -> UploadRowsData:
    return UploadRowsData(
        session_id=str(session.id),
        file_name=session.file_name,
        status=session.status,
        n_rows=session.n_rows,
        n_products_detected=session.n_products_detected,
        created_at=session.created_at.isoformat() if session.created_at else None,
        warnings=list(session.warnings or []),
        rows=[
            UploadDemandRow(
                product_code=r.product_code,
                period=r.period.isoformat() if hasattr(r.period, "isoformat") else str(r.period),
                forecast_existing=_num(r.forecast_existing),
                planning=_num(r.planning),
                actual=float(r.actual),
                is_registered=r.product_id is not None,
            )
            for r in rows
        ],
    )


class SuccessResponse(BaseModel):
    success: bool = True
    data: dict | UploadResponseData
    message: str | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    success: bool = False
    error: ErrorDetail

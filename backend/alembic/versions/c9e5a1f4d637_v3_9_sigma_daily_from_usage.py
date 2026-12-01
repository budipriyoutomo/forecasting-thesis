"""reorder_recommendations: σ harian dari pemakaian aktual vs standar (CR 1 Des 2026)

Rumus standar deviasi permintaan harian (safety stock) diganti:
  σ_d = (Σ actual usage − Σ standard usage) ÷ (jumlah periode historis × 30 hari)
dari data upload pemakaian aktual (Menu Persediaan Material). Material tanpa data pemakaian
tetap memakai σ forecast (σ_periode ÷ √hari). Kolom baru menyimpan σ harian yang dipakai,
sumbernya, dan input rumusnya. Semua NULLABLE — baris lama tetap valid. Additive.

Revision ID: c9e5a1f4d637
Revises: b8d4f0e3c526
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "c9e5a1f4d637"
down_revision: Union[str, None] = "b8d4f0e3c526"
branch_labels = None
depends_on = None

COLUMNS = (
    ("sigma_daily", sa.Numeric(18, 4)),
    ("sigma_source", sa.String(10)),
    ("usage_actual_total", sa.Numeric(20, 4)),
    ("usage_standard_total", sa.Numeric(20, 4)),
    ("usage_periods", sa.Integer()),
)


def upgrade() -> None:
    for name, type_ in COLUMNS:
        op.add_column("reorder_recommendations", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COLUMNS):
        op.drop_column("reorder_recommendations", name)

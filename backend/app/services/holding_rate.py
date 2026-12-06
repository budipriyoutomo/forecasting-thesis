"""Tarif biaya simpan dari OVERHEAD gudang — satu sumber untuk reorder (tab 4) & evaluasi inventory.

Tarif per dus per bulan = "Saran H" template biaya aktif = (Σ overhead + perawatan + depresiasi
aset per bulan) ÷ total kapasitas gudang (dus). Per unit material = tarif ÷ pcs per dus grup
materialnya (kapasitas grup material). Isian manual S/H/i template TIDAK dipakai (6 Des 2026).
"""
from decimal import Decimal

from app.services.cost_template_service import summarize_template
from app.services.warehouse_service import capacity_dus_of, is_dus_like, material_group_key


async def load_holding_rate(cost_templates, warehouse_configs) -> Decimal | None:
    """Tarif simpan (Rp/dus/bulan); tanpa template aktif / kapasitas gudang → None."""
    template = await cost_templates.get_active() if cost_templates is not None else None
    if template is None:
        return None
    configs = await warehouse_configs.list() if warehouse_configs is not None else []
    total_dus = sum((Decimal(str(capacity_dus_of(c))) for c in configs), Decimal(0))
    return summarize_template(getattr(template, "items", None) or [], total_dus).suggested_holding_cost


async def load_pcs_per_dus(warehouse_configs) -> dict:
    """{kunci grup material: pcs per dus | None (unit dus)} dari kapasitas grup material."""
    out = {}
    for c in await warehouse_configs.list() if warehouse_configs is not None else []:
        if getattr(c, "item_type", None) == "material_group":
            out[material_group_key(c.material_group)] = getattr(c, "pcs_per_dus", None)
    return out


def material_pcs_per_dus(material, pcs_by_group: dict) -> float | None:
    """pcs per dus material dari grupnya; grup tanpa pcs + unit dus → 1; grup tak terdaftar → None."""
    group = material_group_key(getattr(material, "category", None))
    if group not in pcs_by_group:
        return None
    pcs = pcs_by_group[group]
    if pcs is None and is_dus_like(getattr(material, "unit", None) or ""):
        return 1
    return pcs


def holding_per_unit_month(rate_per_dus_month, pcs_per_dus) -> float | None:
    """H per unit per bulan = tarif per dus ÷ pcs per dus; data tidak lengkap → None."""
    if rate_per_dus_month is None or pcs_per_dus is None or float(pcs_per_dus) <= 0:
        return None
    return float(rate_per_dus_month) / float(pcs_per_dus)

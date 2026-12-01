// Cocok dengan backend/app/schemas/metrics.py (Fase 7).
// Nilai Decimal diserialisasi backend sebagai string (envelope AGENTS.md §4).

export interface CostSummary {
  run_id: string;
  total_ordering_cost: string;
  total_holding_cost: string;
  total_inventory_cost: string; // usulan ForecastIQ
  baseline_inventory_cost: string; // existing (planning perusahaan)
  savings_pct: string;
  // Fase 10 (2 Okt 2026) — additive; opsional supaya respons lama tetap valid
  purchase_cost?: string; // Σ kebutuhan material × harga beli — informasi, bukan TIC
  n_materials_without_price?: number;
  cost_source?: "template" | "env"; // sumber S & H
  cost_template_name?: string | null;
  // Fase 11.4/11.7
  eoq_method?: "classic" | "dynamic";
  shortage_cost?: string | null; // Σ biaya kekurangan material, skenario ForecastIQ
  baseline_shortage_cost?: string | null;
  // 23 Nov 2026 — rincian TIC baseline (biaya pesan + biaya simpan)
  baseline_ordering_cost?: string | null;
  baseline_holding_cost?: string | null;
  // 28 Nov 2026 — basis biaya evaluasi: "projection" = biaya pesan total kebutuhan (MRP + SS + B) × harga
  // beli (CR 1 Des 2026; sebelumnya Σ qty pembelian × harga),
  // biaya simpan Σ stok akhir (dus) × tarif H; "eoq" = belum ada proyeksi (rumus EOQ lama)
  cost_basis?: "projection" | "eoq";
  holding_rate_per_dus?: string | null; // Rp/dus/bulan = Saran H template aktif
  n_materials_without_order_price?: number;
  n_materials_without_capacity?: number;
  materials?: MaterialCost[];
}

export interface MaterialCost {
  material_id: string;
  ordering_cost: string | null; // usulan
  holding_cost: string | null;
  baseline_ordering_cost: string | null; // existing
  baseline_holding_cost: string | null;
  // CR 1 Des 2026 — total kebutuhan = Σ MRP + SS + buffer (dasar biaya pesan)
  total_requirement?: string | null;
  baseline_total_requirement?: string | null;
}

export type MetricScope = "baseline" | "forecastiq";

export interface InventoryMetric {
  target_type: string; // product | material
  target_id: string;
  scope: MetricScope;
  service_level: string;
  fill_rate: string;
  stock_out_rate: string;
  inventory_turnover: string;
  inventory_days?: string | null; // Fase 11.7 — rata-rata persediaan ÷ pemakaian per hari
  shortage_cost?: string | null; // qty tak terpenuhi × harga produk (Rp)
}

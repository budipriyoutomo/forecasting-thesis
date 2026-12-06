import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CostTemplateSummaryPanel } from "@/components/cost-templates/CostTemplateSummaryPanel";
import type { Material } from "@/types/material";

import { SUMMARY, TEMPLATE } from "./fixtures";

const MATERIALS: Material[] = [
  { id: "m1", code: "RM-1", name: "Gula", category: null, unit: "kg", lead_time_days: 5, moq: "0", manual_safety_stock: null, unit_price: "14500" },
  { id: "m2", code: "RM-2", name: "Botol", category: null, unit: "pcs", lead_time_days: 5, moq: "0", manual_safety_stock: null, unit_price: null },
];

describe("CostTemplateSummaryPanel", () => {
  it("menampilkan depresiasi, overhead, dan saran H sebagai tarif biaya simpan yang dipakai (6 Des 2026)", () => {
    render(<CostTemplateSummaryPanel template={TEMPLATE} summary={SUMMARY} materials={MATERIALS} />);
    expect(screen.getByText("Rp 7.500.000")).toBeDefined();
    expect(screen.getByText("Rp 3.000.000")).toBeDefined();
    expect(screen.getByText("Rp 525")).toBeDefined(); // saran H
    expect(screen.getByText(/tarif biaya simpan perencanaan/i)).toBeDefined();
    expect(screen.queryByText(/dipakai eoq/i)).toBeNull(); // H manual tidak dipakai lagi
  });

  it("saran H tidak tersedia bila kapasitas gudang belum diisi", () => {
    render(
      <CostTemplateSummaryPanel
        template={TEMPLATE}
        summary={{ ...SUMMARY, suggested_holding_cost: null, total_capacity_dus: "0.0000" }}
        materials={MATERIALS}
      />,
    );
    expect(screen.getByText(/isi kapasitas gudang/i)).toBeDefined();
  });

  it("biaya pembelian: harga beli dari master material + jumlah yang belum berharga", () => {
    render(<CostTemplateSummaryPanel template={TEMPLATE} summary={SUMMARY} materials={MATERIALS} />);
    expect(screen.getByText("RM-1 — Gula")).toBeDefined();
    expect(screen.getByText("Rp 14.500 / kg")).toBeDefined();
    expect(screen.getByText(/1 material belum punya harga/i)).toBeDefined();
  });

  it("saran i (%) dari rata-rata nilai persediaan stok ERP (Keputusan #5)", () => {
    render(
      <CostTemplateSummaryPanel
        template={{ ...TEMPLATE, holding_cost_rate_pct: "18" }}
        summary={{ ...SUMMARY, total_annual: "48000000", avg_inventory_value: "240000000", suggested_holding_rate_pct: "20" }}
        materials={MATERIALS}
      />,
    );
    expect(screen.getByText(/saran i \(%\)/i)).toBeDefined();
    expect(screen.getByText("20.00%")).toBeDefined();
    expect(screen.queryByText(/18\.00%/)).toBeNull(); // i manual template tidak dipakai lagi
    expect(screen.getByText(/biaya simpan ÷ biaya pembelian/i)).toBeDefined();
  });
});

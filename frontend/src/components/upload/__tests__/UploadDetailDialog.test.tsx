import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { UploadHistory } from "@/components/upload/UploadHistory";
import { api } from "@/lib/api";
import type { UploadRowsData } from "@/types/upload";

beforeEach(() => {
  document.cookie = "fiq_token=tok; path=/";
});

afterEach(() => {
  vi.restoreAllMocks();
});

const DETAIL: UploadRowsData = {
  session_id: "s-1",
  file_name: "demand-2026.csv",
  status: "validated",
  n_rows: 3,
  n_products_detected: 2,
  created_at: "2026-12-01T08:00:00+00:00",
  warnings: ["1 kode produk belum terdaftar di master data: SKU-999"],
  rows: [
    { product_code: "SKU-001", period: "2026-01-01", forecast_existing: 90, planning: 95, actual: 100, is_registered: true },
    { product_code: "SKU-001", period: "2026-02-01", forecast_existing: null, planning: null, actual: 110, is_registered: true },
    { product_code: "SKU-999", period: "2026-01-01", forecast_existing: 5, planning: 6, actual: 7, is_registered: false },
  ],
};

function renderHistory() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <UploadHistory />
    </QueryClientProvider>,
  );
}

function mockList() {
  vi.spyOn(api.uploads, "list").mockResolvedValue({
    success: true,
    data: [
      {
        session_id: "s-1",
        file_name: "demand-2026.csv",
        n_rows: 3,
        n_products_detected: 2,
        status: "validated",
        created_at: "2026-12-01T08:00:00+00:00",
      },
    ],
  });
}

describe("Detail data demand upload", () => {
  it("klik Detail di riwayat menampilkan seluruh baris demand + status validasi", async () => {
    mockList();
    const rows = vi.spyOn(api.uploads, "rows").mockResolvedValue({ success: true, data: DETAIL });
    renderHistory();

    await userEvent.click(await screen.findByRole("button", { name: /detail demand-2026\.csv/i }));

    const dialog = await screen.findByRole("dialog");
    expect(rows).toHaveBeenCalledWith("s-1", "tok");
    expect((await within(dialog).findAllByText("Jan-26", { selector: "td" })).length).toBe(2);
    expect(within(dialog).getByText("validated")).toBeDefined();
    expect(within(dialog).getByText(/belum terdaftar di master data/i)).toBeDefined();
    expect(within(dialog).getAllByText("SKU-001").length).toBe(2);
    // Baris dengan kode belum terdaftar diberi penanda.
    expect(within(dialog).getByText("Belum terdaftar")).toBeDefined();
    // Rentang periode di ringkasan.
    expect(within(dialog).getByText(/Jan-26 – Feb-26/)).toBeDefined();
  });

  it("gagal memuat detail menampilkan pesan error", async () => {
    mockList();
    vi.spyOn(api.uploads, "rows").mockResolvedValue({
      success: false,
      error: { code: "SESSION_NOT_FOUND", message: "Upload session tidak ditemukan." },
    });
    renderHistory();

    await userEvent.click(await screen.findByRole("button", { name: /detail demand-2026\.csv/i }));

    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/Upload session tidak ditemukan/i)).toBeDefined();
  });
});

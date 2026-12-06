// Cocok dengan backend/app/schemas/upload.py — UploadResponseData
export interface UploadResponseData {
  session_id: string;
  n_rows: number;
  n_products_detected: number;
  preview: Record<string, unknown>[];
  warnings: string[];
  status: "pending" | "validated";
}

// Ringkasan satu upload di daftar riwayat (GET /uploads) — cocok dengan
// backend/app/schemas/upload.py UploadSessionSummary.
export interface UploadSessionSummary {
  session_id: string;
  file_name: string;
  n_rows: number;
  n_products_detected: number;
  status: string;
  created_at: string | null;
}

// Detail data demand satu upload (GET /uploads/{id}/rows, 7 Des 2026) — cocok dengan
// backend/app/schemas/upload.py UploadRowsData.
export interface UploadDemandRow {
  product_code: string;
  period: string;
  forecast_existing: number | null;
  planning: number | null;
  actual: number;
  /** product_code sudah terdaftar di master data produk. */
  is_registered: boolean;
}

export interface UploadRowsData {
  session_id: string;
  file_name: string;
  status: string;
  n_rows: number;
  n_products_detected: number;
  created_at: string | null;
  warnings: string[];
  rows: UploadDemandRow[];
}

// Envelope response ada di types/api.ts — di-re-export supaya import lama tetap jalan.
export type { ApiSuccess, ApiError, ApiResponse } from "./api";

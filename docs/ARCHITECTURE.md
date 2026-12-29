# Dokumen Arsitektur Teknis
## ForecastIQ — ML Forecasting, Inventory Decision & Warehouse Capacity Constraint (Produk Minuman RTD)

| | |
|---|---|
| **Versi** | 3.0 (pivot — implementasi metodologi Thesis Noviana Asmoro, lihat `RECONCILIATION.md`) |
| **Tanggal** | 25 Juli 2026 |
| **Terkait** | `PRD.md`, `AGENTS.md` (instruksi coding), `RECONCILIATION.md` |

---

## 1. Ringkasan Arsitektur

```
┌─────────────────────┐        HTTPS/REST (/api/v1)     ┌──────────────────────┐
│  Frontend (Next.js)  │ <──────────────────────────────> │  Backend (FastAPI)   │
│  VPS (Docker+Caddy)   │                                  │  VPS (Docker)         │
└─────────────────────┘                                  └──────────┬───────────┘
                                                                     │
                                    ┌────────────────────────────────┼─────────────────────────┐
                                    │                                │                         │
                          ┌─────────▼─────────┐          ┌───────────▼──────────┐   ┌───────────▼─────────┐
                          │ PostgreSQL (VPS/Supabase)│    │ Object Storage (S3)   │   │ Supabase Auth (JWT) │
                          │ products, materials,  │       │ temp/ + permanent/    │   │                     │
                          │ boms, forecast_runs/   │       │ CSV & export files    │   │                     │
                          │ results, reorder,      │       └───────────────────────┘   └─────────────────────┘
                          │ warehouse_config,      │
                          │ overrides              │
                          └───────────────────────┘
```

### Prinsip Arsitektur

- **Stateless backend** — semua state di database, tidak ada session di memory server.
- **Synchronous untuk MVP** — forecasting dijalankan sync; Celery/Redis ditambahkan hanya jika ada sinyal kebutuhan nyata (training LSTM untuk banyak SKU sekaligus bisa jadi trigger ini).
- **Registry pattern untuk model engine** — tambah engine baru = tambah fungsi + daftar di registry, tanpa ubah orchestrator/endpoint/test.
- **Orkestrasi terpusat** — semua proses forecasting wajib melalui `forecast_service.py`, tidak boleh inline di router.
- **Comparative selection, bukan classification** — beda dengan v2.0 (ADI/CV² → kuadran), v3.0 membandingkan seluruh metode aktif langsung via backtest dan memilih akurasi terbaik (selaras Bab III thesis).
- **BOM sebagai jembatan produk jadi → material, di luar hasil forecast** — hasil forecast murni produk. Modul downstream (reorder/buffer/EOQ, biaya, kapasitas gudang) yang membaca hasil forecast lalu menurunkannya lewat `bom_service.py` **di memori**; tidak ada tabel turunan per run (keputusan 24 Agustus 2026).
- **Data & Model Integrity** — data historis asli & hasil forecast/override tidak pernah di-overwrite secara silent.
- **TDD sebagai workflow wajib** — lihat `AGENTS.md` §3.

## 2. Tech Stack

| Layer | Teknologi | Hosting |
|---|---|---|
| Frontend | Next.js (App Router) + TypeScript + Tailwind v3 + shadcn/ui (Radix) + TanStack Query + TanStack Table v8 + Recharts + next-themes | VPS (Docker, di balik Caddy) |
| Backend | FastAPI (Python 3.11+) + Pydantic v2 + SQLAlchemy 2.0 async | VPS (Docker, di balik Caddy) |
| Database | PostgreSQL | VPS (Docker) — atau Supabase, cukup ganti `DATABASE_URL` |
| Object Storage | S3-compatible via boto3 (CSV upload & export) | IDCloudHost Object Storage |
| Auth | Supabase Auth (JWT) | Supabase |
| Forecasting — konvensional | pandas/numpy (Moving Average, Exponential Smoothing — implementasi manual sesuai rumus Bab III thesis, bukan statsmodels) | Backend (bundled) |
| Forecasting — ML | scikit-learn (`RandomForestRegressor`), `xgboost` (`XGBRegressor`), TensorFlow/Keras (`LSTM`) | Backend (bundled) |
| Forecasting — nonaktif default | statsmodels (ETS/ARIMA), Prophet, LightGBM, Croston/SBA custom — dipertahankan di registry, lihat §6.9 | Backend (bundled, tidak dipanggil default) |
| Testing | pytest + pytest-cov (backend), Vitest + RTL (frontend) | CI |

> **Catatan performa:** training LSTM (TensorFlow) jauh lebih berat dari Moving Average/ES. Pastikan `ENGINE_TIMEOUT_SECONDS` berbeda per kategori metode (lihat §6.8) dan pertimbangkan menjalankan training di process terpisah/worker jika volume SKU besar (lihat §Non-Functional di `PRD.md`).

## 3. Struktur Folder (Monorepo)

```
forecastiq/
├── AGENTS.md                        ← Instruksi wajib untuk AI coding assistant (final)
├── README.md
├── docs/
│   ├── PRD.md
│   ├── ARCHITECTURE.md              ← dokumen ini
│   ├── DEPLOYMENT.md                ← runbook deployment VPS (langkah demi langkah)
│   ├── TASK_BREAKDOWN.md
│   └── RECONCILIATION.md
│
├── frontend/                        ← Next.js
│   ├── src/
│   │   ├── app/
│   │   │   ├── (auth)/login/  register/
│   │   │   ├── (dashboard)/
│   │   │   │   ├── dashboard/
│   │   │   │   ├── products/           ← master data produk jadi
│   │   │   │   ├── materials/          ← master data material/packaging
│   │   │   │   ├── boms/               ← CRUD Bill of Materials
│   │   │   │   ├── warehouse/          ← master kapasitas gudang (pallet/dus/kombinasi)
│   │   │   │   ├── cost-templates/     ← master template biaya (S, H, overhead, depresiasi aset)
│   │   │   │   ├── forecast/           ← daftar run (CR v3.6 §1)
│   │   │   │   ├── forecast/new/       ← wizard Forecast baru: data demand → (config/) produk & parameter → generate
│   │   │   │   ├── forecast/runs/[id]/ ← detail run, stepper Forecast → Metode terbaik → Perencanaan → Evaluasi inventory → Reorder & gudang (?step=)
│   │   │   │   ├── inventory/          ← stok ERP & pemakaian aktual (input)
│   │   │   │   ├── material-arrivals/  ← kedatangan material hasil ROP per run (read-only, 20 Nov 2026)
│   │   │   │   └── settings/
│   │   │   └── layout.tsx
│   │   ├── components/
│   │   │   ├── ui/                     ← primitif shadcn/ui (hasil generate CLI, jangan tulis tangan)
│   │   │   ├── common/                 ← primitif lintas fitur: DataTable, PageHeader, EmptyState,
│   │   │   │                              TableSkeleton, FormError, ConfirmDialog
│   │   │   ├── layout/                 ← AppSidebar, AppHeader, Breadcrumbs, ThemeToggle, SkipLink
│   │   │   ├── providers/              ← QueryProvider, ThemeProvider
│   │   │   ├── auth/
│   │   │   ├── upload/
│   │   │   ├── config/
│   │   │   ├── forecast/
│   │   │   ├── products/
│   │   │   ├── materials/
│   │   │   ├── boms/                   ← visual breakdown produk → material
│   │   │   ├── warehouse/              ← indikator validasi kapasitas
│   │   │   ├── cost-templates/         ← form & ringkasan template biaya
│   │   │   ├── arrivals/               ← MaterialArrivalsTable (kedatangan hasil ROP)
│   │   │   ├── override/
│   │   │   └── dashboard/
│   │   ├── lib/{api.ts, auth.ts, download.ts, format.ts, navigation.ts, utils.ts}
│   │   │      ← navigation.ts = sumber tunggal struktur nav (dipakai sidebar + breadcrumb)
│   │   │        format.ts = formatter angka/persen/uang/tanggal terpusat (Decimal backend = string)
│   │   ├── hooks/{useAuth, useProducts, useMaterials, useBoms, useUploads, useForecast,
│   │   │          useReorder, useWarehouse, useOverrides, useMetrics, useDashboard,
│   │   │          useExport, use-mobile}
│   │   └── types/
│   ├── components.json                 ← konfigurasi shadcn/ui (style new-york, baseColor slate)
│   ├── tailwind.config.ts
│   ├── vitest.config.ts + vitest.setup.ts   ← setup men-stub matchMedia/ResizeObserver/pointer
│   │                                          capture yang tidak ada di jsdom tapi dipakai Radix
│   └── package.json
│
├── backend/                          ← FastAPI
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── api/v1/
│   │   │   ├── auth.py
│   │   │   ├── products.py
│   │   │   ├── materials.py
│   │   │   ├── boms.py
│   │   │   ├── uploads.py
│   │   │   ├── forecast.py
│   │   │   ├── reorder.py
│   │   │   ├── warehouse.py
│   │   │   ├── cost_templates.py
│   │   │   └── overrides.py
│   │   ├── services/
│   │   │   ├── forecasting/
│   │   │   │   ├── forecast_service.py     ← orkestrasi (satu-satunya entry point)
│   │   │   │   ├── evaluation.py           ← hitung MAD/MFE/MSE/MAPE (+ MASE opsional), pilih metode terbaik
│   │   │   │   ├── registry.py             ← MODEL_REGISTRY
│   │   │   │   ├── types.py                ← ForecastPoint, EngineResult
│   │   │   │   └── engines/
│   │   │   │       ├── README.md           ← kontrak base_engine, cara tambah engine baru
│   │   │   │       ├── moving_average_engine.py
│   │   │   │       ├── exponential_smoothing_engine.py
│   │   │   │       ├── des_brown_engine.py     ← Double Exponential Smoothing Brown (13 Des 2026)
│   │   │   │       ├── des_holt_engine.py      ← Double Exponential Smoothing Holt (13 Des 2026)
│   │   │   │       ├── random_forest_engine.py
│   │   │   │       ├── xgboost_engine.py
│   │   │   │       ├── lstm_engine.py
│   │   │   │       └── legacy/             ← dinonaktifkan default, lihat §6.9
│   │   │   │           ├── ets_engine.py
│   │   │   │           ├── arima_engine.py
│   │   │   │           ├── lightgbm_engine.py
│   │   │   │           ├── croston_engine.py
│   │   │   │           └── prophet_engine.py   ← TODO, belum diimplementasikan
│   │   │   ├── data_ingestion_service.py   ← parsing & validasi CSV (Forecast/Planning/Actual)
│   │   │   ├── bom_service.py              ← master data BOM + deret kebutuhan material untuk reorder/cost
│   │   │   ├── reorder_service.py          ← safety stock, buffer stock, reorder point, EOQ dinamis
│   │   │   ├── warehouse_service.py        ← kapasitas gudang & validasi muat/tidak
│   │   │   ├── cost_service.py             ← TIC (Ordering Cost + Holding Cost), % penghematan
│   │   │   ├── cost_template_service.py    ← CRUD template biaya, template aktif (S/H), depresiasi & saran H
│   │   │   ├── inventory_metrics_service.py ← service level, fill rate, stock out rate, inventory turnover
│   │   │   ├── override_service.py
│   │   │   ├── storage_service.py          ← object storage S3-compatible
│   │   │   └── auth_service.py
│   │   ├── models/                         ← SQLAlchemy ORM models
│   │   ├── schemas/                        ← Pydantic request/response
│   │   ├── db/{session.py, models.py}
│   │   └── utils/{auth.py, exceptions.py, explainer.py}
│   ├── alembic/
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── unit/
│   │   └── integration/
│   ├── pyproject.toml
│   └── Dockerfile
│
└── docker-compose.yml
```

## 4. Data Model (Final — v3.0)

### `users`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| email | VARCHAR(255) UNIQUE | |
| name | VARCHAR(100) | |
| role | VARCHAR(20) | admin / ppic / purchasing / viewer |
| is_verified | BOOLEAN | default false |
| is_active | BOOLEAN | default true — false = tidak bisa login (`AUTH_ACCOUNT_INACTIVE`); user tidak dihapus karena FK run/override (CR v3.7, migration `d3e4f5a6b7c8`) |
| created_at / updated_at | TIMESTAMPTZ | |

### `products` (baru — produk jadi, objek forecasting utama)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| code | VARCHAR unique | kode SKU, mis. `KBYPL 200` — unik, `PRODUCT_CODE_EXISTS` jika duplikat saat create/import |
| name | VARCHAR | mis. "KIN Yogurt Original 200ml" |
| category | VARCHAR | mis. "RTD Yogurt" |
| unit | VARCHAR | UOM, mis. "PCS" — juga menentukan konversi kapasitas gudang (unit dus-like vs lainnya, §6.7) |
| selling_price | NUMERIC(18,4), nullable | **harga produk** per unit, IDR (2 Okt 2026) — satu-satunya harga produk sejak 10 Nov 2026 (`cost_price`/HPP di-drop, migration `e8f9a0b1c2d3`) |
| created_at / updated_at | TIMESTAMPTZ | |

### `materials`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| code | VARCHAR unique | kode material/packaging — unik, `MATERIAL_CODE_EXISTS` jika duplikat saat create/import |
| name | VARCHAR | |
| category | VARCHAR | **Grup material** (UI: "Grup material", 19 Nov 2026) — mis. `cap`, `bottle`, `preform`. Dicocokkan tanpa beda besar/kecil huruf; kapasitas gudang material dicatat per grup (`warehouse_config.material_group`) |
| unit | VARCHAR | satuan |
| lead_time_days | INTEGER | |
| moq | NUMERIC | minimum order quantity |
| dimension | JSONB | `{length, width, height}` — dimensi fisik material. **Deprecated (CR v3.5 §5.5, 20 Nov 2026):** tidak dipakai perhitungan apa pun sejak kapasitas gudang per produk/grup material; tetap diterima API & import CSV (`length`/`width`/`height`) dan dikembalikan `GET /materials` demi kompatibilitas, tidak tampil di FE, kolom tidak di-drop |
| manual_safety_stock | NUMERIC, nullable | override manual |
| unit_price | NUMERIC(18,4), nullable | harga beli per `unit`, IDR (2 Okt 2026) — dasar biaya pembelian (informasi) & biaya material per produk via BOM |
| created_at / updated_at | TIMESTAMPTZ | |

### `boms` (baru — Bill of Materials)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| product_id | UUID FK → products, ON DELETE CASCADE | |
| material_id | UUID FK → materials | |
| qty_per_unit | NUMERIC | jumlah material dibutuhkan per 1 unit produk jadi |
| created_at / updated_at | TIMESTAMPTZ | |

> Biaya material per unit produk (read-only, tidak dipersist) = Σ `qty_per_unit × materials.unit_price` — ditampilkan berdampingan dengan `products.selling_price` (harga produk) sebagai pembanding (2 Okt 2026; sebelum 10 Nov 2026 pembandingnya HPP).

> **Level BOM (19 Nov 2026):** baris `boms` selalu **level 1** (produk → material dibeli; response `GET /boms` menyertakan `level = 1`). Level 2+ = `material_components` (informasi, tidak ikut breakdown). Tabel BOM di UI meratakan keduanya dengan kolom Level (komponen di bawah material induknya). `POST /boms/bulk` menambah banyak material untuk satu produk sekaligus.

> Satu `product` bisa punya banyak baris `boms` (banyak komponen material). Dipakai `bom_service.py` untuk menurunkan deret kebutuhan material yang jadi input reorder & cost (di memori, tidak dipersist), dan untuk hitung Standar Pemakaian Material (buffer stock, FR-4.2). **Hasil forecast sendiri tidak menyentuh BOM.**

### `upload_sessions`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| user_id | UUID FK → users | |
| file_name | VARCHAR | |
| file_url | TEXT | URL di object storage (temp atau permanent) |
| file_size_kb | INTEGER | |
| n_rows | INTEGER | |
| n_products_detected | INTEGER | |
| preview_data | JSONB | 5 baris pertama |
| warnings | JSONB, nullable | |
| status | VARCHAR(20) | pending / validated / failed / expired |
| created_at | TIMESTAMPTZ | |
| expires_at | TIMESTAMPTZ | created_at + 1 jam (jika belum divalidasi) |

### `demand_history` (revisi dari `consumption_history` v2.0 — 3 seri paralel)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| product_id | UUID FK → products ON DELETE SET NULL, **nullable** | null bila produk sumber sudah dihapus/di-rename setelah histori diupload — pola sama seperti `consumption_history.material_id` di v2.0 |
| product_code | VARCHAR | snapshot kode produk saat upload — fallback tampilan/laporan bila `product_id` null |
| period | DATE | biasanya awal bulan |
| forecast_existing | NUMERIC, nullable | angka forecast metode existing perusahaan (moving average manual) — dipakai sebagai baseline pembanding akurasi |
| planning | NUMERIC, nullable | rencana produksi aktual (setelah judgment planner) |
| actual | NUMERIC | realisasi produksi/penjualan — ini yang jadi target/label untuk training model ML |
| upload_session_id | UUID FK → upload_sessions | |

> Struktur 3-kolom ini (`forecast_existing`/`planning`/`actual`) mengikuti data riil di `Simulasi Thesis.xlsx` sheet "Bab I Plan vs Forecast" — dibutuhkan agar dashboard bisa menghitung gap akurasi ForecastIQ vs kondisi existing (FR-9.1/9.2 di `PRD.md`). Pola `product_id` nullable + `product_code` snapshot mengikuti keputusan git v2.0 (`RECONCILIATION.md` #14) — histori tidak boleh hilang/putus hanya karena master data produk berubah/dihapus.

### `forecast_runs`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| user_id | UUID FK → users | trigger by |
| horizon | INTEGER | |
| horizon_unit | VARCHAR(10) | days / weeks / months |
| status | VARCHAR(20) | PENDING / PROCESSING / COMPLETED / FAILED |
| ranking_metric | VARCHAR(10), nullable | **riwayat saja** — snapshot metrik penentu pemenang run Fase 11.2a–11.14. Sejak Fase 11.15 (tanpa pemenang) run baru selalu NULL |
| created_at / completed_at | TIMESTAMPTZ | |
| error_message | TEXT, nullable | |

> Satu `forecast_run` mencakup **banyak produk sekaligus** (bukan 1 run = 1 SKU).

### `forecast_results`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| run_id | UUID FK → forecast_runs | |
| product_id | UUID FK → products ON DELETE SET NULL | |
| method_used | VARCHAR(30), nullable | moving_average / exponential_smoothing / des_brown / des_holt / random_forest / xgboost / lstm. Mode manual = metode yang diminta. Mode otomatis = **metode terbaik pilihan sistem** (sejak 23 Nov 2026, §6.1b; run Fase 11.15 = NULL). Planner bisa mengganti lewat `overrides` (§6.1a) |
| selection_mode | VARCHAR(10) | `auto` (comparative) / `manual` |
| candidates_evaluated | JSONB | `[{method, mad, mfe, mse, mape, mase, forecast, explanation, feature_importance, hyperparameters}]` — semua metode yang dijalankan. `forecast` (deret per metode) sejak Fase 11.15 — dipakai saat planner memilih metode; run lama tanpa `forecast` tidak bisa ganti metode |
| mad / mfe / mse / mape | NUMERIC, nullable | metrik akurasi metode terpilih |
| mase | NUMERIC, nullable | dihitung bila `COMPUTE_MASE`; disimpan tapi **tidak ditampilkan** di UI (21 Nov 2026: metrik tampil hanya MAD, MFE, MAPE) |
| explanation | TEXT | penjelasan bahasa natural |
| forecast_data | JSONB, nullable | `[{date, value, lower, upper}]` — deret metode berlaku (manual / terbaik otomatis). Run Fase 11.15 NULL; deret diambil dari kandidat pilihan planner |
| metrics | JSONB | `{avg_forecast, trend_direction, trend_pct, gap_vs_existing_pct, history, status_reason, selection_analysis, ...}` — `selection_analysis` (23 Nov 2026, §6.1b) = analisis metode terbaik mode otomatis, diekspos sebagai `ForecastResultOut.selection_analysis` |
| created_at | TIMESTAMPTZ | |

### ~~`material_requirements`~~ — **DIHAPUS (24 Agustus 2026)**
> Hasil forecast berhenti di level **produk**. Tabel ini beserta endpoint & target override-nya dibuang lewat migrasi `d0e1f2a3b4c5_v3_drop_material_requirements`. Lihat `RECONCILIATION.md` §"Forecast produk-only". BOM tetap dipakai reorder & cost lewat `breakdown_requirements_series` (deret di memori, tidak dipersist).

### `reorder_recommendations`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| run_id | UUID FK → forecast_runs | |
| material_id | UUID FK → materials | |
| safety_stock | NUMERIC | SS = Z × σ_harian × √L (L hari). **Sejak 1 Des 2026** σ_d = (Σ actual usage − Σ standard usage) ÷ (jumlah periode historis × 30 hari) dari `material_usage_history` (upload pemakaian aktual, Menu Persediaan Material; periode = bulan distinct; aktual < standar → 0). Material tanpa data pemakaian → fallback σ_d = σ_p/√d (deret forecast, d = median selisih tanggal forecast, Fase 11.0). μ_d = μ_p/d tetap dari forecast. Z = Φ⁻¹(`forecast_settings.service_level_pct`/100) — master data sejak Fase 11.4 |
| buffer_stock | NUMERIC, nullable | max(0, faktor waste − 1) × μ_p (`bom_service.compute_buffer_qty`, Fase 11.1; `compute_buffer_stock` lama dihapus) |
| waste_factor | NUMERIC, nullable | Σ aktual ÷ Σ standar pemakaian; NULL = belum ada data pemakaian aktual |
| reorder_point | NUMERIC | `compute_rop`: μ_d·L + SS (`standard`) atau + B (`with_buffer`, default) — `forecast_settings.rop_formula` |
| recommended_order_qty | NUMERIC | `compute_order_qty` sesuai `forecast_settings.order_qty_policy` (0 bila stok > ROP) — **satu** qty pesan, dipakai juga Proyeksi Stok |
| eoq_qty | NUMERIC | hasil EOQ (klasik/dinamis), dibulatkan ke kelipatan MOQ — info, dan qty dasar kebijakan `eoq` |
| ordering_cost | NUMERIC | biaya pesan yang dipakai di perhitungan EOQ |
| holding_cost | NUMERIC | biaya simpan per unit per periode |
| total_inventory_cost | NUMERIC | TIC = Ordering Cost + Holding Cost |
| status | VARCHAR(20) | urgent / safe / overstock |
| rop_formula_used | VARCHAR(20), nullable | v3.3 (Fase 11.9) — `standard` \| `with_buffer` yang dipakai (audit); NULL = baris sebelum v3.3 |
| order_qty_policy_used | VARCHAR(20), nullable | `order_up_to` \| `eoq` yang dipakai |
| order_up_to_level | NUMERIC, nullable | S = ROP + μ_d·L — input kebijakan `order_up_to` di Proyeksi Stok |
| moq_used | NUMERIC, nullable | MOQ material saat generate — input Proyeksi Stok |
| safety_stock_system | NUMERIC, nullable | Fase 11.17 — SS SISTEM sebelum adjust kapasitas; NULL = tidak di-adjust |
| buffer_stock_system | NUMERIC, nullable | Fase 11.17 — Buffer sistem sebelum adjust; NULL = tidak di-adjust |
| service_level_effective | NUMERIC, nullable | Fase 11.17 — α efektif (%) = Φ(SS ÷ σ_d·√L); NULL bila σ_d·√L = 0 |
| adjustment_source | VARCHAR(10), nullable | Fase 11.17 — `suggested` \| `custom`; NULL = nilai sistem |
| mu_period, sigma_period | NUMERIC(18,4), nullable | 23 Nov 2026 — μ & σ (ddof 1) kebutuhan material per periode (MRP) yang dipakai SS/ROP; NULL = baris lama |
| period_days, lead_time_days_used | NUMERIC(9,4), nullable | 23 Nov 2026 — hari per periode & lead time (hari) yang dipakai konversi harian |
| z_value, service_level_pct_used | NUMERIC, nullable | 23 Nov 2026 — Z = Φ⁻¹(SL) & target service level (%) dari Pengaturan Forecast |
| eoq_raw_qty | NUMERIC(18,4), nullable | 23 Nov 2026 — EOQ hasil rumus sebelum pembulatan ke kelipatan MOQ (`eoq_qty` = sesudah) |
| sigma_daily, sigma_source | NUMERIC(18,4) / VARCHAR(10), nullable | 1 Des 2026 — σ harian yang DIPAKAI SS & sumbernya: `usage` (pemakaian aktual vs standar) \| `forecast` (fallback); NULL = baris lama |
| usage_actual_total, usage_standard_total, usage_periods | NUMERIC(20,4) / INTEGER, nullable | 1 Des 2026 — input rumus σ `usage`: Σ aktual, Σ standar, jumlah periode historis; NULL bila sumber `forecast` |
| ordering_cost_per_order, holding_cost_per_unit | NUMERIC(18,4), nullable | 23 Nov 2026 — S (Rp/pesanan) & H (Rp/unit/periode). **7 Des 2026:** `ordering_cost_per_order` = NULL (S per pesanan tidak dipakai); `holding_cost_per_unit` = H overhead (Saran H template ÷ pcs per dus) × bulan/periode; `holding_rate_used` = i (%) per tahun hasil hitung |

> `current_stock` **bukan** kolom persisten di tabel ini — dikirim sebagai parameter request saat `POST /api/v1/reorder/recommendations` (lihat §5), karena stok aktual berubah-ubah dan sumber kebenarannya ada di luar ForecastIQ (belum ada integrasi ERP/WMS di MVP, lihat `PRD.md` §Out-of-scope).

### `warehouse_config` (redesain 24 Agustus 2026 — kapasitas per PRODUK; input pallet/dus sejak 2 Oktober 2026)
> **Update 2 Oktober 2026:** input kapasitas kini lewat `capacity_mode`
> (`PALLET`/`DUS`/`COMBINED`). `capacity_qty` dan `uom` **tetap ada** tapi jadi
> kolom turunan yang dihitung server (§6.7) — validasi kapasitas tidak berubah.
> Lihat `RECONCILIATION.md` §"Konsolidasi Master Data".

> Sebelumnya satu baris global per kategori, kapasitas diturunkan dari luas gudang ÷
> footprint palet. Sekarang satu baris per **produk**, `capacity_qty` diisi planner
> langsung (unit sama dengan unit produk) — bukan turunan fisik apa pun. `uom`
> ditambahkan 24 Agustus 2026 sebagai isian bebas teks (mis. "Dus", "Pcs",
> "Karton") — **tidak ada tabel master UOM**, planner ketik langsung per baris.

| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| item_type | VARCHAR(20) | `product` / `material_group` (19 Nov 2026; menggantikan `material` per item dari Fase 11.6) |
| product_id | UUID FK → products ON DELETE CASCADE, nullable | target `product`; unik per produk (`WAREHOUSE_CONFIG_EXISTS` bila duplikat) |
| material_group | VARCHAR(100), nullable | target `material_group` = `materials.category`; unik `lower(material_group)`. Semua material di grup wajib ber-unit sama (`WAREHOUSE_CAPACITY_INVALID`), grup tanpa material → `MATERIAL_NOT_FOUND` |
| material_id | UUID, nullable | legacy (per material, Fase 11.6) — tidak diisi lagi, dipertahankan untuk downgrade |
| capacity_mode | VARCHAR(10) | `PALLET` / `DUS` / `COMBINED` |
| pallet_qty | NUMERIC(18,4) | jumlah pallet (0 bila mode `DUS`) |
| dus_qty | NUMERIC(18,4) | jumlah dus lepas (0 bila mode `PALLET`) |
| dus_per_pallet | NUMERIC(18,4), nullable | wajib > 0 bila mode `PALLET`/`COMBINED` |
| pcs_per_dus | NUMERIC(18,4), nullable | wajib > 0 bila `products.unit` bukan dus-like |
| capacity_qty | NUMERIC | **turunan server**: kapasitas efektif dalam unit produk (§6.7) — tidak diterima dari client |
| uom | VARCHAR(50) | **turunan server**: = `products.unit` |
| created_at / updated_at | TIMESTAMPTZ | |

### `warehouse_validations` (baru — hasil validasi per run, redesain 24 Agustus 2026)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| run_id | UUID FK → forecast_runs | |
| is_within_capacity | BOOLEAN | True hanya bila SEMUA produk yang dikonfigurasi muat |
| details | JSONB | `[{product_id, required_qty, capacity_qty, is_within_capacity}]` — satu entri per produk yang punya config DAN forecast COMPLETED di run ini |
| created_at | TIMESTAMPTZ | |

### `cost_templates` (baru — 2 Oktober 2026)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| name | VARCHAR(100) unique | `COST_TEMPLATE_NAME_EXISTS` jika duplikat |
| description | TEXT, nullable | |
| ordering_cost | NUMERIC(18,4) | **S** — biaya per kali pesan (IDR), dipakai EOQ bila template aktif |
| holding_cost | NUMERIC(18,4) | **H** — biaya simpan per unit per bulan (IDR), **isian manual** planner |
| is_active | BOOLEAN | maksimal satu `true` (partial unique index `WHERE is_active`) |
| created_at / updated_at | TIMESTAMPTZ | |

### `forecast_settings` (baru — Fase 11.2a, 29 Oktober 2026)
Master data Pengaturan Forecast — **satu baris global** (`CHECK id = 1`). Tanpa baris → default di kode.

| Kolom | Tipe | Keterangan |
|---|---|---|
| id | SMALLINT | PK, selalu 1 |
| display_metrics | VARCHAR(10)[], nullable | Fase 11.15 — metrik yang **ditampilkan** di hasil forecast (checkbox, ⊂ `mad`/`mfe`/`mape`, urutan baku — 21 Nov 2026; nilai lama `mse`/`mase` disaring saat dibaca). NULL = semua. Sejak 23 Nov 2026 juga **kriteria metode terbaik** otomatis (§6.1b) — `ranking_metric` tetap di-drop (migration `d7e8f9a0b1c2`) |
| enabled_methods | VARCHAR(50)[], nullable | metode aktif (kunci `MODEL_REGISTRY`, terurut). NULL = seluruh metode terdaftar; array kosong ditolak CHECK. Pengganti env `FORECAST_ENGINES_ENABLED` |
| es_alpha_grid, es_alpha_metric, ml_grid_search, ml_winsorize, service_level_pct, eoq_method | — | Fase 11.2/11.4, lihat §6.10 |
| ma_window | SMALLINT | 19 Nov 2026 — window Moving Average (CHECK 1–12), default 3. Pengganti env `MOVING_AVERAGE_WINDOW`; nilai yang dipakai tercatat di `candidates_evaluated[].hyperparameters.window` |
| rop_formula | VARCHAR(20) | v3.3 — `standard` \| `with_buffer` (CHECK), default `with_buffer` |
| order_qty_policy | VARCHAR(20) | v3.3 — `eoq` \| `order_up_to` (CHECK), default `eoq` sejak 23 Nov 2026 (migration `b8d4f0e3c526`; sebelumnya `order_up_to`) |
| updated_by | UUID, nullable | admin terakhir yang mengubah |
| updated_at | TIMESTAMPTZ | |

> Fase 11.15: kolom peringkat `rank_mad`/`rank_mfe`/`rank_mape` (Fase 11.2a) **dihapus**. **23 Nov 2026:** peringkat kembali di `candidates_evaluated` (`rank_<metrik>`, `rank`) untuk pemilihan metode terbaik otomatis (§6.1b); UI menampilkan kolom "Peringkat" + badge "terbaik" bila ada.

### `cost_template_items` (baru — 2 Oktober 2026)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| template_id | UUID FK → cost_templates, `ON DELETE CASCADE` | |
| position | INTEGER | urutan tampil item sesuai input (PUT menulis ulang 0..n) |
| item_type | VARCHAR(20) | `OVERHEAD` (listrik, air, keamanan, …) / `STORAGE_ASSET` (pallet, rak, alat handling, …) |
| name | VARCHAR(100) | mis. "Listrik", "Rak selektif", "Hand pallet" |
| monthly_amount | NUMERIC(18,4), nullable | wajib untuk `OVERHEAD` — biaya per bulan |
| purchase_price | NUMERIC(18,4), nullable | wajib untuk `STORAGE_ASSET` — harga beli per unit aset |
| salvage_value | NUMERIC(18,4), nullable | `STORAGE_ASSET`, default 0, ≤ `purchase_price` |
| useful_life_months | INTEGER, nullable | wajib > 0 untuk `STORAGE_ASSET` |
| qty | NUMERIC(18,4) | jumlah aset / pengali overhead (default 1) |

> Overhead & depresiasi aset **hanya referensi** untuk *saran H* (§6.8) — EOQ tetap memakai `holding_cost` manual. Biaya pembelian material tidak disimpan di template; diturunkan dari `materials.unit_price`.

### `inventory_metrics` (baru — per run, per produk/material)
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| run_id | UUID FK → forecast_runs | |
| target_type | VARCHAR(20) | `product` / `material` |
| target_id | UUID | |
| scope | VARCHAR(20) | `baseline` (actual vs planning existing) / `forecastiq` (actual vs forecast ForecastIQ) — memisahkan kinerja EXISTING dari ForecastIQ (RECONCILIATION §Fase 7) |
| service_level | NUMERIC | 1 − stock_out_rate |
| fill_rate | NUMERIC | 1 − Σ kekurangan / Σ demand |
| stock_out_rate | NUMERIC | proporsi periode kekurangan |
| inventory_turnover | NUMERIC | Σ demand ÷ persediaan rata-rata |

### `capacity_adjustments` (baru — Fase 11.17, 19 Nov 2026)
Adjust SS & Buffer per (run, material) agar stok akhir proyeksi muat kapasitas grup material. **Append-only**: yang berlaku = baris terbaru per (run, material); `reset` = kembali ke nilai sistem. Master data material tidak diubah.

| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| run_id | UUID FK → forecast_runs (CASCADE) | |
| material_id | UUID FK → materials (CASCADE) | |
| user_id | UUID | siapa yang menyimpan |
| source | VARCHAR(10) | `suggested` \| `custom` \| `reset` (CHECK) |
| service_level_pct | NUMERIC(6,3), nullable | anak tangga service level usulan (informasi) |
| safety_stock | NUMERIC, nullable | SS absolut yang dipakai ReorderService (menimpa SS sistem/manual) |
| buffer_stock | NUMERIC, nullable | Buffer absolut yang dipakai |
| previous_value | JSONB, nullable | snapshot rekomendasi saat disimpan (audit) |
| reason | TEXT NOT NULL | wajib untuk `custom` (`OVERRIDE_REASON_REQUIRED`); `suggested`/`reset` diisi default |
| created_at | TIMESTAMPTZ | |

### `overrides`
| Kolom | Tipe | Keterangan |
|---|---|---|
| id | UUID | PK |
| target_type | VARCHAR(20) | `forecast_result` / `reorder_recommendation` (nilai `material_requirement` dihapus 24 Agustus 2026) |
| target_id | UUID | FK dinamis ke salah satu tabel di atas — `OVERRIDE_TARGET_NOT_FOUND` jika `target_id` tidak ditemukan di tabel yang dirujuk `target_type` |
| user_id | UUID FK → users | siapa yang override |
| previous_value | JSONB | |
| new_value | JSONB | |
| reason | TEXT NOT NULL | wajib diisi — `OVERRIDE_REASON_REQUIRED` jika kosong |
| created_at | TIMESTAMPTZ | |
| run_id | UUID, nullable | v3.3 (Fase 11.14) — run target; diisi dari target saat create (backfill di `c6d7e8f9a0b1`) |
| material_id | UUID, nullable | v3.3 — material target (hanya `reorder_recommendation`) |

> Override **tidak menghapus** data asli — hanya menambah entri baru di `overrides` sebagai revisi.
> **Qty override yang berlaku (v3.3)** = override reorder terbaru untuk (run, material) yang `new_value.recommended_order_qty`-nya angka ≥ 0 (`override_service.latest_reorder_qty`). Dipakai: response reorder (`override_qty/override_reason/override_at`), Proyeksi Stok skenario `proposed` (pesanan **periode pertama** = qty override, periode berikutnya kebijakan sistem), export xlsx reorder (kolom akhir). TIC tetap berbasis EOQ. Dicari per (run, material) karena `replace_for_run` mengganti id rekomendasi saat generate ulang.

## 5. API Contract (`/api/v1`, v3.0)

```
POST   /api/v1/auth/login
GET    /api/v1/auth/me

GET    /api/v1/users                 → admin (user.manage), CR v3.7
POST   /api/v1/users                 → daftarkan profil + role (password tetap di Supabase Auth)
PUT    /api/v1/users/{id}            → ubah name / role / is_active

GET    /api/v1/products
POST   /api/v1/products
PUT    /api/v1/products/{id}
DELETE /api/v1/products/{id}
POST   /api/v1/products/import   # internal: seed/migrasi via API, tanpa UI (CR v3.5 §5.1)

GET    /api/v1/materials
POST   /api/v1/materials
PUT    /api/v1/materials/{id}
DELETE /api/v1/materials/{id}
POST   /api/v1/materials/import   # internal: seed/migrasi via API, tanpa UI (CR v3.5 §5.1)

GET    /api/v1/boms?product_id=...
POST   /api/v1/boms
POST   /api/v1/boms/bulk          # {product_id, items:[{material_id, qty_per_unit}]} — 19 Nov 2026
PUT    /api/v1/boms/{id}
DELETE /api/v1/boms/{id}
POST   /api/v1/boms/import   # internal: seed/migrasi via API, tanpa UI (CR v3.5 §5.1)

POST   /api/v1/uploads                    # upload Forecast/Planning/Actual historis
GET    /api/v1/uploads/{session_id}       # API-only (CR v3.5 §5.2): FE memakai daftar GET /uploads yang sudah memuat ringkasan sesi
GET    /api/v1/uploads
GET    /api/v1/uploads/{session_id}/rows  # detail data demand tersimpan (7 Des 2026): ringkasan sesi + warnings + seluruh baris demand_history
                                           #   rows[]: product_code, period, forecast_existing, planning, actual, is_registered

POST   /api/v1/forecast/runs              # trigger forecast run (horizon, method opsional)
GET    /api/v1/forecast/runs                  # daftar SEMUA run (semua user, CR v3.5 §3.4), terbaru dulu (?limit=, maks 200) + `created_by` (nama, fallback email) — 20 Nov 2026; CR v3.6 §1 + n_products, n_completed, n_failed, n_pending_selection, has_planning (ada proyeksi stok); + external_variables (30 Des 2026: kode variabel eksternal yang dipakai metode berlaku, gabungan semua produk)
GET    /api/v1/forecast/runs/{run_id}         # CR v3.6 §7: tiap result + `history` [{date,value}] (≤24 periode terakhir, snapshot saat run, disimpan di metrics JSONB) & `status_reason` (alasan gagal)
GET    /api/v1/products/demand-coverage       # CR v3.6 §5 — [{product_id, n_periods, last_period}] cakupan histori demand per produk (pemilihan produk sebelum run)
GET    /api/v1/forecast/results?product_id=...
POST   /api/v1/forecast/results/{result_id}/selection  # Fase 11.15 — planner memilih metode 1 produk {method, reason}; alasan kosong → 400 OVERRIDE_REASON_REQUIRED; metode bukan kandidat (atau run lama tanpa deret) → 400 UNSUPPORTED_FORECAST_METHOD; hasil tak ada → 404 OVERRIDE_TARGET_NOT_FOUND; role selain admin/ppic → 403 AUTH_FORBIDDEN (`forecast.select`)
POST   /api/v1/forecast/runs/{run_id}/selection        # Fase 11.15 — satu metode untuk semua produk di run {method, reason} → {n_selected, skipped_product_ids, results}; produk tanpa metode itu dilewati
GET    /api/v1/forecast/runs/{run_id}/method-comparison  # CR v3.7 (§6.1c) — hasil per metode format thesis: {run_id, periods[], criteria[], methods[{method,label,rows[{product_id,status OK|FAILED|NO_SERIES,forecast{periode→qty},total,mad,mape,mfe,reason}],average{mad,mape,mfe,n,n_total}}], run_selection{best_method,criteria,ranking_basis all|common,n_common,n_completed,excluded_methods,ranking[],decided_by,summary,reasons}|null, product_methods[{product_id,status,system_method,method_used,is_overridden}]}; semua role (get_current_user); run tak ada → 404 FORECAST_RUN_NOT_FOUND

POST   /api/v1/reorder/recommendations    # generate & persist rekomendasi (body: run_id, current_stock per material — lihat catatan di §4 `reorder_recommendations`)
GET    /api/v1/reorder/recommendations
GET    /api/v1/reorder/recommendations/export?format=xlsx|pdf

GET    /api/v1/warehouse/config                    # daftar kapasitas (semua produk)
GET    /api/v1/warehouse/config/{id}
POST   /api/v1/warehouse/config                    # tambah kapasitas produk (admin)
PUT    /api/v1/warehouse/config/{id}                # ubah capacity_qty (admin)
DELETE /api/v1/warehouse/config/{id}                # hapus (admin)
GET    /api/v1/forecast/runs/{run_id}/warehouse-validation

GET    /api/v1/forecast-settings                   # pengaturan forecast + available_methods (semua role; default semua metrik & semua metode bila belum disimpan)
PUT    /api/v1/forecast-settings                   # ubah display_metrics & enabled_methods (admin); display_metrics di luar mad|mfe|mape atau [] → 422; enabled_methods [] → 422; nama metode tak dikenal → 400 UNSUPPORTED_FORECAST_METHOD; field absen = tidak diubah; ma_window bukan bilangan bulat 1–12 → 422 (19 Nov 2026)
GET    /api/v1/cost-templates                      # daftar template biaya
GET    /api/v1/cost-templates/active               # template aktif (404 COST_TEMPLATE_NOT_FOUND bila belum ada)
GET    /api/v1/cost-templates/{id}                 # detail + items
GET    /api/v1/cost-templates/{id}/summary         # Σ depresiasi/bln, Σ overhead/bln, saran H
POST   /api/v1/cost-templates                      # buat (admin) — items nested, TIDAK otomatis aktif
PUT    /api/v1/cost-templates/{id}                 # ubah (admin) — items replace-all
POST   /api/v1/cost-templates/{id}/activate        # jadikan satu-satunya aktif (admin)
POST   /api/v1/cost-templates/{id}/deactivate      # nonaktifkan, idempoten (admin); tanpa template aktif → EOQ & TIC pakai DEFAULT_* env (21 Nov 2026)
DELETE /api/v1/cost-templates/{id}                 # hapus (admin); bila aktif → EOQ kembali ke fallback env

GET    /api/v1/forecast/runs/{run_id}/inventory-metrics
GET    /api/v1/forecast/runs/{run_id}/cost-summary          # TIC & % penghematan

POST   /api/v1/overrides
GET    /api/v1/overrides?target_id=...
GET    /api/v1/overrides/reorder?run_id=...&material_id=...   # v3.3 — riwayat per (run, material)

GET    /api/v1/dashboard/summary         # latest_run = run terbaru organisasi; latest_run.n_products = jumlah produk di run (CR v3.5 §4, dulu n_materials); n_materials level atas = jumlah master material
                                         # CR v3.6 (additive): latest_run.{avg_mad, avg_mfe (21 Nov 2026), created_at, created_by, n_pending_selection, total_inventory_cost_baseline, savings_pct}; warehouse.products_over [{product_id, code, name, excess_qty}] (maks 10); attention {n_failed_products, n_missing_cost_data, n_shortage_periods}
```

> **Perubahan 2 Oktober 2026 (Konsolidasi Master Data):**
> - `POST/PUT /warehouse/config` menerima `capacity_mode`, `pallet_qty`, `dus_qty`, `dus_per_pallet`, `pcs_per_dus`; `capacity_qty` & `uom` di response jadi turunan server (§6.7).
> - `products` menerima/mengembalikan `selling_price` (harga produk; `cost_price` dihapus 10 Nov 2026 — bila masih dikirim klien/CSV lama, diabaikan); `materials` menerima/mengembalikan `unit_price` (nullable, ≥ 0; juga kolom opsional di import CSV).
> - `GET /boms` menambah field read-only `line_cost` (= `qty_per_unit × unit_price`, null bila material tanpa harga).
> - `GET /forecast/runs/{run_id}/cost-summary` menambah `purchase_cost`, `n_materials_without_price`, dan `cost_source` (`template` / `env`) — additive, TIC tidak berubah.
> - **23 Nov 2026:** `cost-summary` menambah `baseline_ordering_cost` & `baseline_holding_cost` (rincian TIC baseline; `baseline_inventory_cost` = jumlah keduanya) untuk langkah "4. Evaluasi usulan inventory" — additive.
> - **1 Des 2026:** `cost-summary.materials[]` menambah `total_requirement` & `baseline_total_requirement` (Σ MRP + SS + B, dasar biaya pesan) — additive.
> - **28 Nov 2026:** `cost-summary` menambah `cost_basis` (`projection`/`eoq`), `holding_rate_per_dus`, `n_materials_without_order_price`, `n_materials_without_capacity`, `materials[]` — additive. Dengan basis `projection`, nilai `total_*`/`baseline_*` memakai rumus proyeksi stok (§6.8).

> **Pola `POST` sebelum `GET` untuk resource yang di-generate** (bukan sekadar CRUD): `reorder_recommendations` di-generate dari hasil forecast + BOM + `current_stock` request-time, jadi wajib ada `POST` yang menghitung & menyimpan, baru `GET` yang memfilter/menampilkan hasil tersimpan. Ikuti pola yang sama bila menambah resource turunan baru di masa depan — lihat `AGENTS.md` §11.

### Response Standard

```json
// Success
{ "success": true, "data": {}, "message": "string (optional)" }
// Error
{ "success": false, "error": { "code": "ERROR_CODE", "message": "Human readable" } }
```

### HTTP Status Code

200 berhasil · 201 resource dibuat · 400 validation error · 401 unauthorized · 403 forbidden · 404 not found · 422 invalid secara bisnis · 429 rate limit · 500 internal error · 503 dependency eksternal (Supabase/object storage) unavailable

### Error Codes (v3.1, final — merge dengan implementasi git aktual)

```
AUTH_INVALID_CREDENTIALS     AUTH_TOKEN_EXPIRED           AUTH_EMAIL_NOT_VERIFIED
AUTH_FORBIDDEN                PRODUCT_CODE_EXISTS          MATERIAL_CODE_EXISTS
PRODUCT_NOT_FOUND            MATERIAL_NOT_FOUND           BOM_NOT_FOUND
UPLOAD_INVALID_FORMAT        UPLOAD_FILE_TOO_LARGE
SESSION_NOT_FOUND            SESSION_EXPIRED               INSUFFICIENT_DATA
MODEL_SELECTION_FAILED       FORECAST_RUN_NOT_FOUND         BACKTEST_FAILED
UNSUPPORTED_FORECAST_METHOD  WAREHOUSE_CONFIG_NOT_FOUND     WAREHOUSE_CAPACITY_EXCEEDED
OVERRIDE_REASON_REQUIRED     OVERRIDE_TARGET_NOT_FOUND      STORAGE_UPLOAD_FAILED
RATE_LIMIT_EXCEEDED          WAREHOUSE_CONFIG_EXISTS        COST_TEMPLATE_NOT_FOUND
COST_TEMPLATE_NAME_EXISTS    WAREHOUSE_CAPACITY_INVALID
VALIDATION_ERROR             INTERNAL_ERROR                 HTTP_<status>
AUTH_ACCOUNT_INACTIVE        USER_NOT_FOUND                 USER_EMAIL_EXISTS
USER_SELF_LOCKOUT
```

> **Tambahan 21 Nov 2026 (CR v3.7 User Management):** `AUTH_ACCOUNT_INACTIVE` (403), `USER_NOT_FOUND` (404), `USER_EMAIL_EXISTS` (409), `USER_SELF_LOCKOUT` (422).

> **Tambahan 20 Nov 2026 (CR v3.5 §1):** exception handler global di `app/main.py` menjamin **semua** response memakai envelope — `RequestValidationError` → 422 `VALIDATION_ERROR` (pesan `"<field>: <pesan>"`, prefix `Value error, ` dibuang supaya pesan validator berbahasa Indonesia sampai ke user), `HTTPException` Starlette → `HTTP_<status>` (404 route tidak ada, 405 method salah), exception lain → 500 `INTERNAL_ERROR` generik (stack trace hanya di log). Frontend `request()` menormalisasi body non-envelope jadi `HTTP_<status>` dan fetch gagal jadi `NETWORK_ERROR` (client-only).

> **Tambahan 2 Oktober 2026:** `WAREHOUSE_CONFIG_EXISTS` (409, produk sudah punya baris kapasitas — sudah dipakai di kode sejak 24 Agustus 2026, baru didokumentasikan), `COST_TEMPLATE_NOT_FOUND` (404), `COST_TEMPLATE_NAME_EXISTS` (409), `WAREHOUSE_CAPACITY_INVALID` (400 — field yang diwajibkan mode/unit produk kosong atau ≤ 0, qty negatif, atau kapasitas efektif 0). Lihat `RECONCILIATION.md` §"Konsolidasi Master Data".

> `WAREHOUSE_CAPACITY_EXCEEDED` bukan hard-block (400) melainkan flag di response 200 (`warehouse_validations.is_within_capacity = false`) — keputusan akhir tetap di tangan planner via override, sesuai FR-6.4 di `PRD.md`. `BOM_NOT_FOUND` dipakai saat baris BOM yang dirujuk tidak ada (CRUD/import, atau saat reorder/cost butuh BOM produk). `AUTH_FORBIDDEN` (403) dipakai saat user terautentikasi tapi tidak berhak atas resource yang diminta (beda dengan `AUTH_INVALID_CREDENTIALS`/`AUTH_TOKEN_EXPIRED` yang 401). `PRODUCT_CODE_EXISTS`/`MATERIAL_CODE_EXISTS` dipakai saat `code` duplikat pada create/import produk atau material. `OVERRIDE_TARGET_NOT_FOUND` dipakai saat `target_id` pada `POST /api/v1/overrides` tidak ditemukan di tabel yang dirujuk `target_type`. Empat code ini diwarisi dari implementasi v2.0 di git (lihat `RECONCILIATION.md` §"Rekonsiliasi v3.1").

### 5.1 RBAC per endpoint & visibilitas run (CR v3.5 §3, 20 Nov 2026)

Sumber tunggal: `backend/app/utils/permissions.py` (`PERMISSIONS: action → roles`), dipakai router lewat
`Depends(require_permission("<action>"))` (`app/api/deps.py`). Cermin frontend: `frontend/src/lib/permissions.ts`
(`can()` / `useCan()` menyembunyikan tombol tulis). `tests/unit/test_rbac.py` memastikan: peta = matriks,
setiap operasi non-GET di OpenAPI terdaftar (endpoint tulis baru tidak bisa lolos tanpa RBAC), setiap endpoint
tulis × 4 role → 403/lolos sesuai matriks, dan peta backend = frontend.

| Action | Role | Endpoint |
|---|---|---|
| `master.write` | admin | `POST/PUT/DELETE /products*`, `/materials*`, `/boms*` (termasuk `/import`, `/bulk`), `POST /materials/{id}/components`, `DELETE /material-components/{id}`, `/warehouse/config*`, `/cost-templates*` (termasuk `/activate`, `/deactivate`) |
| `settings.write` | admin | `PUT /forecast-settings` |
| `extvar.define` | admin | `POST /external-variables`, `PUT/DELETE /external-variables/{id}`, `DELETE /external-variables/{id}/values` |
| `extvar.import` | admin, ppic | `POST /external-variables/values/import` (+ `?dry_run=true`), `PUT /external-variables/{id}/values` |
| `data.upload` | admin, ppic | `POST /uploads` |
| `data.import_stock` | admin, ppic | `POST /stock-snapshots/import`, `POST /material-usage/import` |
| `forecast.run` | admin, ppic | `POST /forecast/runs` |
| `forecast.select` | admin, ppic | `POST /forecast/results/{id}/selection`, `POST /forecast/runs/{id}/selection` |
| `override.create` | admin, ppic | `POST /overrides` |
| `planning.run` | admin, ppic | `POST /reorder/recommendations`, `POST /forecast/runs/{id}/plan`, `POST /forecast/runs/{id}/stock-projection` |
| `capacity.adjust` | admin, ppic | `POST /forecast/runs/{id}/capacity-adjustments`, `/suggest`, `/reset` |
| `user.manage` | admin | `GET/POST /users`, `PUT /users/{id}` — **termasuk GET** (data pribadi), pengecualian aturan baris di bawah (CR v3.7) |
| (baca) | semua | seluruh `GET` lain, termasuk `/export` & `/template` |

**Visibilitas run (Opsi A, MVP single-tenant):** tidak ada cek pemilik run di service mana pun — run cukup
harus ada (`FORECAST_RUN_NOT_FOUND`). Dashboard "run terakhir" = run terbaru organisasi
(`get_latest_run()`), `GET /forecast/runs` = semua run + `created_by`. `user_id` tetap dicatat sebagai pelaku
(run, override, capacity adjustment). Upload session tetap per user (riwayat upload milik sendiri).
Post-MVP (Opsi B): `forecast_runs.approval_status` (`DRAFT`/`FINAL`), `approved_by/at`,
`POST /forecast/runs/{id}/finalize`; Purchasing & Viewer default hanya melihat run FINAL.

Frontend: halaman tetap bisa dibuka semua role (baca); tombol tulis tidak dirender tanpa izin;
`/forecast/new` & `/forecast/new/config` menampilkan "Hanya PPIC/Admin yang dapat menjalankan forecast"
+ link ke daftar forecast run (`/forecast`, CR v3.6) untuk Purchasing/Viewer; detail run `/forecast/runs/[id]`
terbaca semua role dengan tombol aksi disembunyikan `useCan`. Middleware (`src/middleware.ts`) memproteksi
setiap prefix `href` di `lib/navigation.ts` — halaman baru di sidebar otomatis butuh login.
Sesi berakhir (CR v3.5 §5.3): response **401 pada request yang membawa Bearer token** (`lib/api.ts` `request()`,
`lib/download.ts`) → `lib/session.ts` `handleSessionExpired()` menghapus cookie dan full-navigate ke
`/login?next=<path>&reason=expired` (sekali walau banyak query gagal). Deteksi pakai status + header, bukan kode
saja, karena backend memakai `AUTH_INVALID_CREDENTIALS` baik untuk token invalid maupun login salah. Setelah login,
`LoginForm` kembali ke `next` lewat `safeNext()` (hanya path relatif internal, bukan `/login`).

Pemakaian endpoint baca di FE (CR v3.5 §5.2/§5.4/§5.6):
- `GET /stock-snapshots?material_id=` & `GET /material-usage?material_id=` → bagian "Riwayat stok ERP" / "Riwayat
  pemakaian" di halaman Persediaan Material (dimuat setelah material dipilih).
- `GET /external-variables/{id}/values` → dialog "Lihat nilai" per variabel (semua role) dan tab "Nilai per periode"
  di dialog "Ubah"; `PUT /external-variables/{id}/values` menyimpan sel yang diubah/ditambah (21 Nov 2026).
- `GET /uploads/{session_id}` → API-only.
- `GET /uploads/{session_id}/rows` → dialog "Detail" per baris Riwayat Upload dan tombol "Lihat seluruh data" di
  hasil validasi halaman `/forecast/new` (7 Des 2026): status validasi, peringatan, rentang periode, dan seluruh
  baris demand (penanda "Belum terdaftar" untuk kode yang belum ada di master produk). Guard sama dengan detail
  sesi: 404 `SESSION_NOT_FOUND`, 403 `AUTH_FORBIDDEN` untuk upload milik user lain.
- `POST /products|materials|boms/import` → **internal** (seed/migrasi data awal oleh Admin lewat API, tanpa UI):
  tag OpenAPI `internal` + `x-internal: true` (`app/api/openapi.py`), RBAC tetap `master.write`. Input harian lewat form CRUD.
- Tabel reorder menampilkan kolom "Biaya persediaan" per material dari `total_inventory_cost`, `ordering_cost`,
  `holding_cost`, `unit_price_used` (C), `holding_rate_used` (i %, hanya EOQ klasik).
- Batasan thesis "pesanan ROP tiba di periode yang sama" hanya valid bila lead time < 1 periode: material dengan
  `lead_time_days ≥ 30` (`frontend/src/lib/leadTime.ts`) diberi badge "Lead time ≥ 1 periode" di halaman Kedatangan
  Material & tabel proyeksi stok, plus ringkasan jumlah material terdampak. Murni peringatan — hitungan tidak berubah.

## 6. Forecasting Engine — Comparative Selection (Final v3.0)

> **Perubahan mendasar dari v2.0:** tidak ada lagi klasifikasi pola demand (ADI/CV² → kuadran Syntetos-Boylan). v3.0 mengikuti Bab III thesis: jalankan seluruh metode aktif, uji akurasinya, pilih yang terbaik. Lihat `RECONCILIATION.md` §"Rekonsiliasi v3.0" untuk alasan.
>
> **Fase 11.15 (10 Nov 2026):** langkah "pilih yang terbaik" sempat **dihapus** atas keputusan user (planner memilih metode per produk, §6.1a).
>
> **23 Nov 2026 — dibalik lagi atas permintaan user:** forecast run tidak lagi menawarkan pilihan metode; sistem menjalankan semua metode aktif, **memilih yang terbaik berdasarkan pengujian peramalan** (§6.1b) dan menyimpan analisis alasannya. Planner tetap bisa mengganti (override, §6.1a). Lihat `RECONCILIATION.md` §"Metode Terbaik Otomatis".

### 6.0 Kontrak Engine — Fungsional, 1 Fungsi per Metode (tidak berubah dari v2.0)

```python
# app/services/forecasting/types.py
@dataclass
class ForecastPoint:
    date: str
    value: float
    lower: float
    upper: float

@dataclass
class EngineResult:
    forecast: list[ForecastPoint]
    mad: float
    mfe: float
    mse: float
    mape: float
    explanation: str

# Signature wajib untuk SETIAP metode — 1 file = 1 metode = 1 fungsi:
def forecast_<method>(df: pd.DataFrame, horizon: int) -> EngineResult: ...
```

Fungsi itu sendiri melakukan **holdout backtest** (hitung MAD/MFE/MSE/MAPE dari data yang di-hold out), fit ulang di seluruh data, lalu predict `horizon` ke depan — self-contained, satu fungsi, satu file. Tidak ada class/Protocol (alasan sama seperti v2.0: setiap forecast run selalu fit ulang dari data terbaru, tidak ada state yang perlu disimpan).

### 6.1 Pipeline (`forecast_service.py`) — Comparative Auto vs Manual

```python
def run_forecast_for_product(df: pd.DataFrame, horizon: int, requested_method: str | None = None) -> ForecastResultRecord:
    min_periods = settings.LSTM_MIN_PERIODS if requested_method == "lstm" else settings.BACKTEST_MIN_PERIODS
    if len(df) < min_periods:
        return ForecastResultRecord(status="INSUFFICIENT_DATA")

    # ── MODE MANUAL: user sudah memilih metode sebelum generate ──
    if requested_method is not None:
        if requested_method not in registry.get_enabled_methods():
            raise UnsupportedForecastMethodError(requested_method)
        forecast_fn = registry.MODEL_REGISTRY[requested_method]
        try:
            result = forecast_fn(df, horizon)
        except Exception as exc:
            return ForecastResultRecord(status="MODEL_SELECTION_FAILED", error=str(exc))
        return ForecastResultRecord(
            status="COMPLETED", method_used=requested_method, selection_mode="manual",
            **result.__dict__,
        )

    # ── MODE OTOMATIS: Comparative Selection (bandingkan semua metode aktif) ──
    candidates_evaluated = []
    for method_name in registry.get_enabled_methods():
        forecast_fn = registry.MODEL_REGISTRY[method_name]
        try:
            result = forecast_fn(df, horizon)              # fungsi ini sudah menghitung MAD/MFE/MSE/MAPE sendiri
            candidates_evaluated.append((method_name, result))
        except Exception:
            log.warning(f"{method_name} gagal saat backtest/fit, dikecualikan")

    if not candidates_evaluated:
        return ForecastResultRecord(status="MODEL_SELECTION_FAILED")

    # 23 Nov 2026 — pilih metode terbaik dari pengujian peramalan (§6.1b). Semua kandidat tetap
    # disimpan (metrik + deret + penjelasan + peringkat) supaya planner bisa mengganti.
    candidates = [{"method": m, **metrics(r), "forecast": r.forecast, "explanation": ...}
                  for m, r in candidates_evaluated]
    # Banyak produk (run_forecast_for_products): langkah di atas dijalankan untuk TIAP produk,
    # lalu SATU metode dipilih dari RATA-RATA pengujian seluruh produk (§6.1b butir 6):
    #   outcome = select_global_method([candidates_p1, candidates_p2, ...], selection_metrics)
    # Metode global gagal di produk ini → terbaik produk ini sendiri (fallback_reason).
    outcome = select_best_method(candidates, selection_metrics)   # selection_metrics = display_metrics
    best = dict(candidates_evaluated)[outcome.best_method]
    return ForecastResultRecord(
        status="COMPLETED", selection_mode="auto", method_used=outcome.best_method,
        forecast=best.forecast, **metrics(best), candidates_evaluated=ranked(candidates),
        explanation=outcome.summary + " " + best.explanation,
        selection_analysis=outcome.to_dict(),        # → forecast_results.metrics.selection_analysis
    )
```

> Kegagalan satu metode **tidak** menggagalkan seluruh proses perbandingan (exclude & lanjut). Mode manual **tidak** fallback ke metode lain bila gagal (user sudah memilih sadar) — sama seperti aturan v2.0.

### 6.1a Pemilihan / Penggantian Metode oleh Planner (Fase 11.15, 10 Nov 2026)

Fase 11.15: mode otomatis tidak memilih pemenang. **Sejak 23 Nov 2026** mode otomatis kembali
memilih metode terbaik (§6.1b), jadi run baru langsung `SELECTED`; service ini kini dipakai untuk
**mengganti** pilihan sistem dan tetap melayani run Fase 11.15 yang masih `PENDING_SELECTION`.
`forecast_selection_service.py`:

- **Pilihan = override append-only**: `overrides(target_type = forecast_result, new_value = {"method_used": m}, reason wajib, run_id)`. Hasil forecast asli tidak diubah.
- **Metode berlaku** per hasil = override terbaru yang metodenya ada di kandidat dengan deret `forecast`; tanpa itu → `forecast_results.method_used` (mode manual / run lama sebelum 11.15); tanpa keduanya → `PENDING_SELECTION`.
- **Adapter hilir**: `ForecastSelectionService.list_results(run_id)` mengembalikan view hasil dengan `method_used`/`forecast_data`/metrik/penjelasan dari kandidat terpilih. Di-inject sebagai `forecast_repo` ke reorder, proyeksi stok, cost, gudang, metrik inventori, export & dashboard (`api/deps.py`). Hasil `PENDING_SELECTION` tidak punya `forecast_data` → **dilewati** di semua perhitungan hilir.
- Response forecast: `ForecastResultOut.id`, `selection_status` (`SELECTED`/`PENDING_SELECTION`/null untuk gagal), `selection_reason`, `selected_at`; run summary `n_pending_selection`.
- Setelah memilih metode, planner menjalankan perencanaan lagi (reorder/proyeksi adalah resource hasil `POST` generate).
- Mengganti metode tidak menghapus `metrics.history` maupun `metrics.selection_analysis` hasil asli (view menggabungkan ringkasan deret baru ke `metrics` lama).

### 6.1b Pemilihan Metode Terbaik Otomatis (23 Nov 2026)

`app/services/forecasting/selection.py` — fungsi murni `select_best_method(candidates, metrics) -> SelectionOutcome`:

1. **Kriteria** = `forecast_settings.display_metrics` (⊂ MAD, MFE, MAPE; kosong → ketiganya), dibaca sekali per run, diurutkan menurut **prioritas pengujian (keputusan user): 1) MAD, 2) MAPE, 3) MFE**.
2. **Leksikografis**: MAD terkecil menang; MAD seri → MAPE terkecil; masih seri → **|MFE|** terkecil. Seri = sama pada 6 desimal (presisi `Numeric(18,6)`). Nilai tak terdefinisi (None/NaN/inf, mis. MAPE saat seluruh aktual uji nol) → kalah di metrik itu. `rank_<metrik>` (kompetisi 1, 1, 3) dicatat sebagai informasi saja.
3. Seri di semua metrik → nama metode (stabil). `decided_by` = metrik yang memisahkan peringkat 1 dari 2 (null bila satu kandidat / seri total).
4. Tiap kandidat di `candidates_evaluated` membawa `rank_<metrik>` dan `rank` (1 = terbaik), diurutkan menurut `rank`.
5. **Analisis** (`selection_analysis`, disimpan di `forecast_results.metrics` JSONB — tanpa migration): `{best_method, criteria, decided_by, ranking[], summary, reasons[]}`. `summary` menjelaskan urutan prioritas & metrik penentu (nilai pemenang vs peringkat 2); `reasons` per metrik sesuai prioritas (nilai, peringkat, pembanding terdekat, arah bias MFE; bila metode lain unggul di metrik berprioritas rendah → dicatat "tidak mengubah keputusan"), interpretasi MAPE (Lewis) dan pembanding terdekat. `summary` juga ditempel di depan `explanation`. Mode manual / run lama → `null`.
6. **Cakupan GLOBAL (23 Nov 2026, permintaan user)** — metode terbaik dipilih **sekali untuk seluruh produk di run**, bukan per produk. `forecast_service.run_forecast_for_products(items, ...)` menjalankan semua metode di tiap produk, lalu `select_global_method(per_product_candidates, metrics)` merata-ratakan **MAD, MAPE, dan MFE (bertanda)** tiap metode atas seluruh produk yang berhasil diuji dan menerapkan aturan 1–3 di atas pada rata-rata itu. Aturan tambahan:
   - Hanya metode yang berhasil di **semua** produk yang dibandingkan, dan rata-ratanya dihitung pada himpunan produk yang sama (adil). Bila tidak ada metode yang berhasil di semua produk → metode dengan cakupan terbanyak, dirata-rata pada irisan produknya. Metode yang dikeluarkan dicatat di `excluded_methods`.
   - MAPE tak terdefinisi di suatu produk → dirata-rata dari produk yang terdefinisi.
   - Produk `INSUFFICIENT_DATA` / semua metode gagal tidak ikut dirata-rata.
   - Metode global gagal di produk tertentu → produk itu memakai metode terbaiknya sendiri (aturan 1–3 pada metrik produknya) dan alasannya dicatat di `selection_analysis.fallback_reason`.
   - `selection_analysis` tiap hasil = analisis global yang sama: `+ {scope: "global", n_products, excluded_methods}`; `ranking[]` berisi metrik **rata-rata** + `n_products`. `candidates_evaluated` tetap membawa metrik **produk itu**, tetapi `rank`/`rank_<metrik>` = peringkat global (metode yang dikeluarkan → `rank: null`).
   - UI: panel "Metode terbaik untuk seluruh produk" (`GlobalSelectionPanel`) di atas tabel hasil run, berisi tabel rata-rata pengujian per metode.
   - Satu produk (`run_forecast_for_product`) = kasus khusus dengan `n_products = 1` → hasilnya sama dengan pemilihan per produk.

### 6.1c Perbandingan Per Metode — Format Thesis (CR v3.7, 23 Nov 2026)

`app/services/forecasting/method_comparison.py` — fungsi murni read-only `build_method_comparison(results, criteria)`
atas hasil tersimpan (`ForecastSelectionService.list_results`, tanpa DB/migrasi baru), dipakai endpoint
`GET /forecast/runs/{id}/method-comparison` dan sheet **"Format Thesis"** export forecast (`build_forecast_xlsx`).

- Urutan metode `THESIS_METHOD_ORDER` = RF → LSTM → XGBoost → MA → ES; metode lain di belakang (abjad); metode tanpa kandidat di run → tidak muncul.
- Baris per varian (urutan `results[]`): `OK`, `FAILED` (metode gagal/dikecualikan, atau produk gagal), `NO_SERIES` (run sebelum Fase 11.15: metrik ada, deret tidak). NaN/inf → `null` (`selection._finite`). `total` = Σ deret (kolom Total).
- `average` = rata-rata aritmetika atas varian yang metodenya berhasil (`selection._mean`), **MFE bertanda**; `n`/`n_total` untuk catatan "n = x dari y varian".
- `run_selection` = **seleksi global yang dipakai run** (§6.1b butir 6): `selection_analysis` tersimpan (`scope: "global"`) dipakai apa adanya; run lama / mode manual → `select_global_method` dihitung on-the-fly dengan `criteria` snapshot (`run_criteria`). `ranking_basis = "common"` bila ada `excluded_methods` atau `n_common` < jumlah varian berhasil. Tidak ada logika peringkat baru (AGENTS #20).
- `product_methods` = pilihan sistem (`SelectedResult.system_method`) vs metode berlaku (override planner), bukan "varian dimenangkan" (D9 CR dihapus — RECONCILIATION §"CR v3.7").
- FE: `components/forecast/method-view/` di langkah 1 run (`Tabs` "Per metode (format thesis)" default | "Per produk", `?view=method|product`); FE tidak menghitung rata-rata/peringkat.

### 6.2 Metrik Evaluasi (`evaluation.py`)

```python
def mad(actual: np.ndarray, forecast: np.ndarray) -> float:
    return np.mean(np.abs(actual - forecast))

def mfe(actual: np.ndarray, forecast: np.ndarray) -> float:
    return np.mean(actual - forecast)   # bias: positif = under-forecast, negatif = over-forecast

def mse(actual: np.ndarray, forecast: np.ndarray) -> float:
    return np.mean((actual - forecast) ** 2)

def mape(actual: np.ndarray, forecast: np.ndarray) -> float:
    # guard divide-by-zero untuk periode actual = 0 (tetap bisa terjadi meski objek utama produk jadi)
    mask = actual != 0
    return np.mean(np.abs((actual[mask] - forecast[mask]) / actual[mask])) * 100
```

> `mase()` tetap disediakan sebagai fungsi tambahan opsional (dipakai bila `settings.COMPUTE_MASE = true`) untuk kebutuhan produk non-thesis (lihat `RECONCILIATION.md` Keputusan Terbuka v3.0 poin 3), tapi **tidak** dipakai untuk ranking default.

### 6.3 Registry — `dict[str, Callable]`

```python
# registry.py
from app.services.forecasting.engines.moving_average_engine import forecast_moving_average
from app.services.forecasting.engines.exponential_smoothing_engine import forecast_exponential_smoothing
from app.services.forecasting.engines.des_brown_engine import forecast_des_brown
from app.services.forecasting.engines.des_holt_engine import forecast_des_holt
from app.services.forecasting.engines.random_forest_engine import forecast_random_forest
from app.services.forecasting.engines.xgboost_engine import forecast_xgboost
from app.services.forecasting.engines.lstm_engine import forecast_lstm
# Legacy (nonaktif default, lihat §6.9):
# from app.services.forecasting.engines.legacy.ets_engine import forecast_ets
# from app.services.forecasting.engines.legacy.arima_engine import forecast_arima
# from app.services.forecasting.engines.legacy.lightgbm_engine import forecast_lightgbm
# from app.services.forecasting.engines.legacy.croston_engine import forecast_croston

MODEL_REGISTRY: dict[str, Callable[[pd.DataFrame, int], EngineResult]] = {
    "moving_average": forecast_moving_average,
    "exponential_smoothing": forecast_exponential_smoothing,
    "des_brown": forecast_des_brown,   # 13 Des 2026 — Double Exponential Smoothing (Brown)
    "des_holt": forecast_des_holt,     # 13 Des 2026 — Double Exponential Smoothing (Holt)
    "random_forest": forecast_random_forest,
    "xgboost": forecast_xgboost,
    "lstm": forecast_lstm,
    # "ets": forecast_ets,             # nonaktif default
    # "arima": forecast_arima,         # nonaktif default
    # "lgbm": forecast_lightgbm,       # nonaktif default
    # "croston": forecast_croston,     # nonaktif default
}

def get_enabled_methods(enabled: Iterable[str] | None = None) -> set[str]:
    # `enabled` = forecast_settings.enabled_methods (master data, Fase 11.2a — bukan env).
    # None = belum diatur → seluruh metode terdaftar.
    if enabled is None:
        return set(MODEL_REGISTRY)
    return set(enabled) & MODEL_REGISTRY.keys()
```

### 6.4 Kontrak per Metode (`engines/*.py`)

| Metode | File | Ringkasan Implementasi (lihat Bab III thesis untuk detail rumus) |
|---|---|---|
| Moving Average | `moving_average_engine.py` | Fₜ₊₁ = rata-rata n periode terakhir; n dari Pengaturan Forecast (`forecast_settings.ma_window`, default 3, 1–12). **13 Des 2026:** proyeksi multi-periode rekursif — forecast periode sebelumnya ikut masuk window periode berikutnya (bukan flat); backtest memakai cara yang sama |
| Exponential Smoothing | `exponential_smoothing_engine.py` | Fₜ₊₁ = αDₜ + (1−α)Fₜ; α dari grid Pengaturan Forecast (`es_alpha_grid`, default thesis 0,01…0,99), dipilih dengan galat in-sample (`es_alpha_metric`, default MAD) terendah; proyeksi flat |
| Double Exponential Smoothing (Brown) | `des_brown_engine.py` (kode `des_brown`) | S′ₜ = αDₜ + (1−α)S′ₜ₋₁; S″ₜ = αS′ₜ + (1−α)S″ₜ₋₁; aₜ = 2S′ₜ − S″ₜ; bₜ = α/(1−α)(S′ₜ − S″ₜ); Fₜ₊ₘ = aₜ + bₜ·m. Init S′₁ = S″₁ = D₁. α dari `es_alpha_grid`. Proyeksi < 0 → 0 |
| Double Exponential Smoothing (Holt) | `des_holt_engine.py` (kode `des_holt`) | Lₜ = αDₜ + (1−α)(Lₜ₋₁ + Tₜ₋₁); Tₜ = β(Lₜ − Lₜ₋₁) + (1−β)Tₜ₋₁; Fₜ₊ₘ = Lₜ + Tₜ·m. Init L₁ = D₁, T₁ = D₂ − D₁. α & β = seluruh kombinasi `es_alpha_grid` (grid β = grid α), galat dinilai mulai t = 3. Proyeksi < 0 → 0 |
| Random Forest | `random_forest_engine.py` | `RandomForestRegressor(n_estimators=100, max_depth=10)`, fitur: lag_1, lag_7 (bila data cukup), bulan, hari |
| XGBoost | `xgboost_engine.py` | `XGBRegressor`, fitur: lag_1/7/30 + kalender (tahun, bulan, hari, minggu ISO), hyperparameter tuning via `GridSearchCV` (n_estimators, max_depth, learning_rate) |
| LSTM | `lstm_engine.py` | Min-Max scaling, sequence window 12 periode, arsitektur 2× `LSTM(units=50)` + `Dense(1)`, optimizer Adam, loss MSE, `epochs=100, batch_size=32` |

Setiap fungsi **self-contained**: melakukan holdout backtest (untuk MAD/MFE/MSE/MAPE), fit ulang di seluruh data, predict `horizon` ke depan, dan generate `explanation` — semua dalam satu fungsi.

**Metode aktif yang gagal tidak boleh hilang diam-diam (24 Nov 2026).** Di mode otomatis, metode yang melempar error tetap dikecualikan dari pemilihan (AGENTS #8), tetapi alasannya dicatat: `selection_analysis.failed_methods = {metode: alasan}` per produk (`forecast_service._failure_reason`; TensorFlow tidak terpasang → "TensorFlow belum terpasang di server…"). Metode yang gagal di **semua** produk disebut di `selection_analysis.reasons`. Status `MODEL_SELECTION_FAILED` (semua metode gagal) menyebut alasan tiap metode di `status_reason`. Endpoint `method-comparison` (§6.1c) menampilkan metode itu sebagai section dengan baris `status: FAILED` + `reason`; FE menampilkan badge "Gagal" + peringatan berisi alasan.

**LSTM di child process (24 Nov 2026).** `forecast_lstm` menjalankan backtest + fit penuh di satu child process `spawn` (`engines/_isolation.run_isolated`). Alasan: TensorFlow bisa mematikan proses (OOM-kill, SIGILL di CPU tanpa AVX) — di worker uvicorn itu berarti 502 dan seluruh run gagal. Kini crash/timeout → `EngineCrashError` (alasan bahasa natural: kehabisan memori / AVX / batas waktu), LSTM tercatat gagal, run tetap selesai. `LSTM_ENGINE_TIMEOUT_SECONDS` berlaku sebagai batas per produk; memori TF dilepas tiap child selesai. TF absen → `ModuleNotFoundError` langsung di parent (tanpa spawn).

### 6.5 Environment Variables

```env
# Metode aktif: master data forecast_settings.enabled_methods (Fase 11.2a) — bukan env
# Metrik tampil + kriteria metode terbaik = forecast_settings.display_metrics (23 Nov 2026)
COMPUTE_MASE=true                     # hitung & simpan MASE tambahan (tidak dipakai ranking)
BACKTEST_MIN_PERIODS=12
LSTM_MIN_PERIODS=24
# Window Moving Average → forecast_settings.ma_window (19 Nov 2026), bukan env
ENGINE_TIMEOUT_SECONDS=45             # konvensional & tree-based
LSTM_ENGINE_TIMEOUT_SECONDS=120       # LSTM butuh timeout lebih longgar
FORECAST_TIMEOUT_SECONDS=180

DATABASE_URL=postgresql://...
SUPABASE_URL=...
SUPABASE_KEY=...
SUPABASE_SERVICE_ROLE_KEY=...
S3_ENDPOINT_URL=https://is3.cloudhost.id
S3_ACCESS_KEY=...
S3_SECRET_KEY=...
S3_REGION=SouthJkt-a
S3_BUCKET_NAME=forecastiq-bucket
S3_ADDRESSING_STYLE=auto      # auto | path | virtual
JWT_SECRET_KEY=...
JWT_ALGORITHM=HS256
JWT_EXPIRE_HOURS=24
MAX_UPLOAD_SIZE_MB=10

# Dev login lokal (tanpa Supabase Auth) — hanya berlaku saat ENVIRONMENT=development.
# Di environment lain flag ini diabaikan; verifikasi kredensial tetap ke Supabase Auth.
# Akun demo per role dibuat oleh `python -m app.scripts.seed_dev_users`.
DEV_AUTH_ENABLED=false
DEV_AUTH_PASSWORD=demo1234

# Safety stock: target service level (%) → Z = Φ⁻¹(pct/100). Menggantikan SERVICE_LEVEL_Z (Fase 11.0)
SERVICE_LEVEL_PCT=95

# EOQ & Cost — FALLBACK saja sejak 2 Okt 2026: dipakai hanya bila tidak ada
# cost_template aktif (sumber utama S & H = template aktif, §6.8)
DEFAULT_ORDERING_COST=...
DEFAULT_HOLDING_COST_RATE=...

# Warehouse
WAREHOUSE_PALLET_NO_RACKING=true      # sesuai batasan masalah thesis
```

### 6.6 Request Contract — Manual Method Selection

`POST /api/v1/forecast/runs`:

```json
{
  "product_ids": ["<uuid>", "..."],
  "horizon": 30,
  "horizon_unit": "days",
  "method": null
}
```

- `method: null` / absen → **mode otomatis**, Comparative Selection membandingkan seluruh metode aktif dan memilih yang terbaik (§6.1/§6.1b). **Sejak 23 Nov 2026 UI hanya memakai mode ini** — halaman Forecast baru tidak lagi punya pemilih metode.
- `method: "xgboost"` (salah satu key aktif di `MODEL_REGISTRY`) → **mode manual**, seluruh produk di run ini dipaksa pakai metode tsb. Dipertahankan di API demi kompatibilitas (tidak dipakai UI).
- `method` tidak dikenal/tidak aktif → `400 UNSUPPORTED_FORECAST_METHOD`.

### 6.7 Kalkulasi Kapasitas Gudang (`warehouse_service.py`, redesain 24 Agustus 2026)

Kapasitas **per produk**, angka bebas (`capacity_qty`) — bukan turunan luas gudang ×
dimensi palet. Kebutuhan = total qty forecast produk di satu run, dibandingkan
`capacity_qty` konfigurasinya:

```python
def validate_capacity(
    configs: list[WarehouseConfig], forecast_qty_by_product: dict[str, float]
) -> WarehouseCapacityResult:
    details = []
    for config in configs:
        required = forecast_qty_by_product.get(str(config.product_id))
        if required is None:
            continue  # produk tanpa forecast di run ini tak bisa dibandingkan
        details.append(ProductCapacityResult(
            product_id=str(config.product_id),
            required_qty=required,
            capacity_qty=float(config.capacity_qty),
            is_within_capacity=required <= float(config.capacity_qty),
        ))
    return WarehouseCapacityResult(
        is_within_capacity=all(d.is_within_capacity for d in details),
        details=details,
    )
```

**Input pallet/dus (2 Oktober 2026).** `capacity_qty` di atas kini dihitung server saat
create/update — `validate_capacity()` sendiri tidak berubah:

```python
DUS_LIKE_UNITS = {"DUS", "KARTON", "BOX", "CTN"}  # dibanding case-insensitive

def compute_effective_capacity(
    mode: str, pallet_qty: float, dus_qty: float,
    dus_per_pallet: float | None, pcs_per_dus: float | None, product_unit: str,
) -> tuple[float, float]:
    """Return (capacity_dus, capacity_qty dalam unit produk)."""
    pallets = pallet_qty if mode in ("PALLET", "COMBINED") else 0
    loose = dus_qty if mode in ("DUS", "COMBINED") else 0
    capacity_dus = pallets * (dus_per_pallet or 0) + loose  # dus_per_pallet wajib bila pallets dipakai
    if product_unit.strip().upper() in DUS_LIKE_UNITS:
        return capacity_dus, capacity_dus
    return capacity_dus, capacity_dus * pcs_per_dus  # pcs_per_dus wajib untuk unit non-dus
```

Contoh: produk unit `PCS`, mode `COMBINED`, 10 pallet × 60 dus + 25 dus, 24 pcs/dus →
`capacity_dus = 625`, `capacity_qty = 15.000` pcs. Input tidak valid → `400 WAREHOUSE_CAPACITY_INVALID`: field yang diwajibkan
mode/unit kosong atau ≤ 0, `pallet_qty`/`dus_qty` negatif, atau kapasitas efektif 0.
Field yang tidak relevan untuk mode dinormalisasi (mode `DUS` → `pallet_qty = 0`,
`dus_per_pallet = null`; mode `PALLET` → `dus_qty = 0`; unit dus-like → `pcs_per_dus = null`).
Response menambah `capacity_dus` (turunan, tidak dipersist). Catatan: bila `products.unit`
diubah setelahnya, `capacity_qty` baru dihitung ulang saat baris kapasitas disimpan lagi.

Agregat `is_within_capacity` True hanya bila **semua** produk yang dibandingkan muat —
satu produk melebihi kapasitasnya sudah cukup membuat run itu ditandai melebihi,
tapi `details` tetap menunjukkan produk mana saja yang bermasalah.

### 6.8 Kalkulasi EOQ Dinamis & Total Cost (`reorder_service.py`, `cost_service.py`)

```python
def compute_eoq(periods: list[InventoryPeriod], ordering_cost: float, holding_cost: float) -> EOQResult:
    # TC = nS + Σ(It x H) — n = jumlah pemesanan pada horizon, It = persediaan periode t
    total_cost_by_n = {
        n: n * ordering_cost + sum(period_inventory(n, t) * holding_cost for t in periods)
        for n in candidate_order_frequencies(periods)
    }
    best_n = min(total_cost_by_n, key=total_cost_by_n.get)
    eoq_qty = total_forecast_demand(periods) / best_n
    return EOQResult(n=best_n, eoq_qty=eoq_qty, total_cost=total_cost_by_n[best_n])

def round_to_moq(eoq_qty: float, moq: float) -> float:
    return math.ceil(eoq_qty / moq) * moq

def compute_savings_pct(tic_actual: float, tic_proposed: float) -> float:
    return (tic_actual - tic_proposed) / tic_actual * 100
```

**Sumber S & H (2 Oktober 2026).** `reorder_service` dan `cost_service` mengambil S & H
dari **template biaya aktif**; bila tidak ada template aktif → fallback
`DEFAULT_ORDERING_COST`/`DEFAULT_HOLDING_COST_RATE` (perilaku lama, angka simulasi
thesis tetap reproducible). Rumus EOQ/TIC **tidak berubah**.

```python
def resolve_cost_params(active_template, settings) -> CostParams:
    if active_template is not None:
        return CostParams(active_template.ordering_cost, active_template.holding_cost, source="template")
    return CostParams(settings.DEFAULT_ORDERING_COST, settings.DEFAULT_HOLDING_COST_RATE, source="env")

def monthly_depreciation(purchase_price, salvage_value, useful_life_months, qty) -> float:
    return (purchase_price - salvage_value) / useful_life_months * qty   # garis lurus

def suggested_holding_cost(items, total_capacity_dus: float) -> float | None:
    if total_capacity_dus <= 0:
        return None
    monthly = sum(monthly_depreciation(...) for i in items if i.item_type == "STORAGE_ASSET") \
            + sum(i.monthly_amount for i in items if i.item_type == "OVERHEAD")
    return monthly / total_capacity_dus   # IDR per dus per bulan — REFERENSI, tidak dipakai EOQ
```

`total_capacity_dus` = Σ `capacity_dus` seluruh baris `warehouse_config`. Saran H hanya
ditampilkan di halaman template; planner yang memutuskan nilai `holding_cost`.

**Titik pesan & qty pesan — sumber tunggal (v3.3, Fase 11.9).** Hanya `reorder_service`
yang boleh merumuskan ROP & qty pesan; `stock_projection_service` memakainya lewat
`order_policy_from_rec(rec)`.

```python
def compute_rop(mu_daily, lead_time_days, ss, buffer, formula) -> float:
    rop = mu_daily * lead_time_days + ss          # standard
    return rop + buffer if formula == "with_buffer" else rop

def compute_order_qty(policy, current, rop, order_up_to, eoq_qty, moq) -> float:
    if current > rop:
        return 0
    if policy == "eoq" and eoq_qty > 0:
        return max(1, ceil((rop - current) / eoq_qty)) * eoq_qty   # n × EOQ
    return max(moq, ceil(order_up_to - current))                    # order_up_to (fallback)

# S = order_up_to = ROP + μ_d·L.  EOQ dihitung SEBELUM compute_reorder.
```

`cost-summary` mengembalikan `cost_source` (`template`/`env`) & `cost_template_name`.
Catatan: TIC usulan memakai S & H saat reorder di-generate, baseline memakai template
aktif saat ringkasan diminta — generate ulang reorder setelah mengganti template aktif.

**Biaya pembelian (informasi, 2 Oktober 2026):** `purchase_cost` di cost-summary =
Σ kebutuhan material sepanjang horizon × `materials.unit_price` (material tanpa harga
dilewati, dihitung di `n_materials_without_price`). **Tidak masuk TIC.**

**Biaya evaluasi berbasis proyeksi stok (28 Nov 2026, `cost_basis = "projection"`):** bila run sudah
punya proyeksi stok, `cost-summary` (langkah "4. Evaluasi usulan inventory" & dashboard) menghitung per
skenario (`proposed` = usulan, `baseline` = existing), per material:

```
biaya pesan  = total kebutuhan × materials.unit_price                       (CR 1 Des 2026)
               total kebutuhan = Σ usage_qty (MRP horizon proyeksi) + SS + buffer stock
               usulan: SS/B berlaku (reorder_recommendations); existing: SS/B SISTEM
               (safety_stock_system/buffer_stock_system, fallback nilai berlaku); tanpa rekomendasi → 0
               (sebelum 1 Des 2026: Σ order_qty proyeksi × harga)
biaya simpan = Σ ending_qty ÷ pcs_per_dus(grup material) × H × bulan/periode
H (Rp/dus/bulan) = (overhead + perawatan + depresiasi aset) per bulan ÷ total kapasitas gudang (dus)
                 = "Saran H" ringkasan template biaya aktif (summarize_template)
TIC = biaya pesan + biaya simpan;  savings_pct dari TIC kedua skenario
```

Material tanpa harga → biaya pesan dilewati (`n_materials_without_order_price`); tanpa kapasitas grup
(konversi pcs/dus) → biaya simpan dilewati (`n_materials_without_capacity`); tanpa template aktif /
kapasitas → `holding_rate_per_dus = null`, biaya simpan 0. Rincian per material di `materials[]`.
**EOQ & qty pesan tidak berubah** — tetap memakai S/H/i manual template (di atas). Run tanpa proyeksi →
`cost_basis = "eoq"` (rumus EOQ lama).

### 6.9 Engine Legacy (Nonaktif Default — dari Arsitektur v2.0)

ETS, ARIMA, LightGBM, dan Croston/SBA **tidak dihapus** dari codebase — dipindah ke `engines/legacy/` dan tidak didaftarkan ke `MODEL_REGISTRY` aktif secara default (di-comment, lihat §6.3). Rasionalnya ada di `RECONCILIATION.md` §Keputusan Terbuka v3.0 poin 2: metode-metode ini (khususnya Croston untuk demand intermittent/lumpy) tetap relevan untuk kasus forecasting **raw material langsung** di luar konteks produk jadi RTD yang jadi objek thesis. Mengaktifkan kembali cukup uncomment import + daftarkan di `MODEL_REGISTRY`, lalu centang di Master Data → Pengaturan Forecast, tanpa ubah `forecast_service.py`.

## 6.10 Alur Perencanaan Thesis v3.2 (Fase 11, 29–30 Oktober 2026)

Sumber keputusan: `docs/REVISI_V2.md` §6.1 & `RECONCILIATION.md` §"Rekonsiliasi v3.2".

### Tabel baru / berubah
| Tabel | Isi | Migration |
|---|---|---|
| `forecast_settings` (1 baris, `id = 1`) | `display_metrics[]` (dulu `ranking_metric`, Fase 11.15 `d7e8f9a0b1c2`), `enabled_methods[]`, `es_alpha_grid[]`, `es_alpha_metric`, `ml_grid_search`, `ml_winsorize`, `service_level_pct`, `eoq_method`, `ma_window` (19 Nov 2026) | `e6f7a8b9c0d1`, `c0d1e2f3a4b5`, `a0b1c2d3e4f5` |
| `forecast_runs.ranking_metric`, `forecast_results.feature_importance/hyperparameters` | snapshot metrik & hasil engine | `e6f7a8b9c0d1` |
| `external_variables`, `external_variable_values` | variabel eksternal dinamis + nilai per periode (product_id NULL = global) | `f7a8b9c0d1e2` |
| `material_usage_history` + `reorder_recommendations.waste_factor` | pemakaian aktual vs standar → buffer | `a8b9c0d1e2f3` |
| `material_components` | BOM level 2+ (informasi), CHECK bukan self-loop | `b9c0d1e2f3a4` |
| `cost_templates.holding_cost_rate_pct`, `cost_template_items.period_basis` + tipe `MAINTENANCE`; `reorder_recommendations.eoq_method/item_status/annual_demand/unit_price_used/holding_rate_used` | EOQ klasik | `c0d1e2f3a4b5` |
| `stock_snapshots`, `material_receipts` + `reorder_recommendations.current_stock_used/stock_source` | stok ERP & kedatangan (`material_receipts` deprecated 20 Nov 2026 — tabel dibiarkan, tidak dipakai aplikasi) | `d1e2f3a4b5c6` |
| `warehouse_config.item_type/material_id` (product_id nullable, partial unique per target, CHECK tepat satu) + `stock_projections` | kapasitas material & proyeksi | `e2f3a4b5c6d7` |
| `warehouse_config.material_group` (target per grup material menggantikan per material; utilisasi proyeksi = Σ stok anggota grup ÷ kapasitas grup) | kapasitas per grup material (19 Nov 2026) | `f9a0b1c2d3e4` |
| `inventory_metrics.inventory_days/shortage_cost` | evaluasi material | `f3a4b5c6d7e8` |
| `forecast_settings.rop_formula/order_qty_policy` + `reorder_recommendations.rop_formula_used/order_qty_policy_used/order_up_to_level/moq_used` | v3.3 kebijakan pesan satu sumber (§6.8) | `b5c6d7e8f9a0` |
| `capacity_adjustments` + `reorder_recommendations.safety_stock_system/buffer_stock_system/service_level_effective/adjustment_source` | loop kapasitas gudang → adjust SS & Buffer (Fase 11.17, §6.11) | `b1c2d3e4f5a6` |
| `stock_projections.receipt_qty` nullable tanpa server default (proyeksi baru menulis NULL; kedatangan = `order_qty`) | kedatangan = hasil ROP (20 Nov 2026) | `c2d3e4f5a6b7` |
| `reorder_recommendations.mu_period/sigma_period/period_days/lead_time_days_used/z_value/service_level_pct_used/eoq_raw_qty/ordering_cost_per_order/holding_cost_per_unit` | input perhitungan untuk tampilan "Perencanaan persediaan" (23 Nov 2026) | `a7c3e9d2b415` |
| `forecast_settings.order_qty_policy` server default `eoq` + baris yang ada di-set `eoq` (keputusan user) | qty pembelian = kelipatan EOQ (23 Nov 2026) | `b8d4f0e3c526` |
| `reorder_recommendations.sigma_daily/sigma_source/usage_actual_total/usage_standard_total/usage_periods` | σ harian SS dari pemakaian aktual vs standar (1 Des 2026) | `c9e5a1f4d637` |

### Endpoint baru
```
GET/PUT /forecast-settings
GET/POST /external-variables · PUT/DELETE /external-variables/{id}
POST /external-variables/values/import · GET/PUT/DELETE /external-variables/{id}/values
PUT  /external-variables/{id}/values                  # {values: [{period, value, product_id?}]} → {id, updated}; aturan = import, all-or-nothing (21 Nov 2026)
POST /external-variables/values/import?dry_run=true   # validasi saja: {valid, errors[≤100], n_errors, ...} — CR v3.4
GET  /external-variables/coverage?horizon=12          # [{variable_id, code, first_period, last_period, n_expected, n_filled, missing_periods[]}] — CR v3.4
GET  /external-variables/template?horizon=12          # .xlsx format lebar, KOSONG: header period [+ product_code] + kode variabel aktif, tanpa baris (21 Nov 2026; `horizon` diabaikan, dipertahankan demi kompatibilitas)
POST /material-usage/import · GET /material-usage · GET /material-usage/waste-factors
GET/POST /materials/{id}/components · DELETE /material-components/{id} · GET /boms/tree?product_id=
POST /stock-snapshots/import · GET /stock-snapshots · GET /stock-snapshots/latest
~~GET/POST /material-receipts · POST /material-receipts/import · PUT/DELETE /material-receipts/{id}~~   # dihapus 20 Nov 2026 (kedatangan = hasil ROP)
GET  /forecast/runs?limit=50                       # semua run terbaru dulu [{run_id, status, horizon, horizon_unit, created_at, created_by}] — pemilih run halaman Kedatangan Material (20 Nov 2026)
POST/GET /forecast/runs/{id}/stock-projection       # `receipt_qty` deprecated (selalu null sejak 20 Nov 2026); kedatangan = `order_qty`
GET  /forecast/runs/{id}/stock-projection/export?format=xlsx|pdf&scenario=proposed|baseline
GET  /forecast/runs/{id}/inventory-metrics/export?format=xlsx|pdf&target_type=product|material
POST /forecast/runs/{id}/plan                      # tahap 2→4 berurutan; + `capacity` {n_adjusted_materials, suggestion} (Fase 11.17)
POST /forecast/runs/{id}/capacity-adjustments/suggest   # usulan adjust SS & Buffer (simulasi, tidak disimpan) — Fase 11.17
GET  /forecast/runs/{id}/capacity-adjustments           # {active, history}
POST /forecast/runs/{id}/capacity-adjustments           # 201; {source: suggested|custom, items[{material_id, safety_stock, buffer_stock, service_level_pct?}], reason}
POST /forecast/runs/{id}/capacity-adjustments/reset     # {n_reset} — kembali ke nilai sistem
GET  /forecast/runs/{id}/inventory-metrics?target_type=material
POST/PUT /warehouse/config                         # + item_type (product|material_group), material_group — 19 Nov 2026
GET  /material-components                          # seluruh komponen (kolom Level tabel BOM) — 19 Nov 2026
```

### Rumus inti
- SS = Z·σ_d·√L, ROP = μ_d·L + SS (+ buffer bila `rop_formula = with_buffer`, default); μ_d = μ_p/d, d = median selisih tanggal forecast; σ_d = (Σ aktual − Σ standar) ÷ (periode historis × 30) dari pemakaian aktual (1 Des 2026, `compute_daily_usage_deviation`), fallback σ_p/√d bila material belum punya data pemakaian; Z = Φ⁻¹(service level).
- Buffer = max(0, Σaktual/Σstandar − 1) × μ_p.
- EOQ klasik = √(2AS/iC), TC = (A/Q)S + (Q/2)iC, A = rata-rata kebutuhan periode × periode/tahun (bulanan 12). **23 Nov 2026:** deret kebutuhan EOQ = MRP + (SS + B) ÷ n per periode (`eoq_requirement_series`) → Σ = total kebutuhan; dihitung SETELAH SS & B (termasuk adjust kapasitas). Baseline memakai SS & B sistem dari rekomendasi run yang sama. Baseline TIC memakai aturan `choose_eoq` yang sama per material. **6 Des 2026 — biaya belum lengkap:** `choose_eoq` butuh S > 0; klasik butuh juga C > 0 & i > 0, fallback dinamis butuh H > 0. Selain itu `item_status = MISSING_COST`, `eoq_method`/`eoq_qty`/`eoq_raw_qty`/`ordering_cost`/`holding_cost`/`total_inventory_cost` = NULL (kebijakan `eoq` → fallback order-up-to; baseline melewati material itu). Satuan: H template = per unit per **bulan** → EOQ dinamis memakai H × bulan/periode (`months_per_period`, bulanan = 1) dan `holding_cost_per_unit` menyimpan H per periode yang dipakai; klasik memakai A & i·C tahunan.
- **7 Des 2026 — biaya inventory dari rumus kebutuhan (EOQ tidak dihitung di `ReorderService`):** `requirement_costs(series, SS, B, C, H_bulan, d)` → biaya pesan = (Σ MRP + SS + B) × C (C ≤ 0 → 0, status `MISSING_UNIT_PRICE`, TIC = biaya simpan saja); biaya simpan = (SS + B) × H × bulan/periode × n periode (lot-for-lot/order-up-to → stok akhir = SS + B); i (%) = (biaya simpan ÷ bulan horizon × 12) ÷ biaya pesan × 100; H = `holding_rate.load_holding_rate` (Saran H template aktif, Rp/dus/bulan) ÷ pcs per dus grup material; H tak tersedia → `MISSING_COST`, biaya simpan NULL. Qty pesan selalu `order_up_to`; isian manual S/H/i template & env `DEFAULT_*` tidak dipakai. Baseline basis "eoq" di `CostService` memakai fungsi yang sama.
- Proyeksi: pre = opening − usage; order (= **kedatangan**, tiba di periode yang sama) = `compute_order_qty(policy, pre, ROP, S, EOQ, MOQ)` dari rekomendasi reorder run yang sama (pesan bila pre ≤ ROP, v3.3); input kedatangan manual (`receipt`) dihapus 20 Nov 2026; ending = max(0, pre + order); shortage = max(0, −(pre + order)); utilisasi = stok ÷ kapasitas × 100.
- Inventory days = rata-rata persediaan ÷ rata-rata pemakaian per hari; shortage cost = Σ unit produk tak terpenuhi × harga produk (`selling_price`) (kekurangan material bersama dialokasikan proporsional porsi kebutuhan produk).
- Engine: `forecast_<m>(df, horizon, options: EngineOptions | None = None)`; ML memakai fitur lag + bulan + variabel eksternal aktif; tanggal horizon bulanan melangkah per bulan kalender.
- Variabel eksternal (CR v3.4, 20 Nov 2026):
  - `usable_exog(exog, history, horizon)` → `(df | None, {kode: alasan})`, alasan `missing_history` | `missing_horizon` | `constant` (konstan dinilai dari histori). Disimpan di `hyperparameters.exog_dropped` (hasil sebelum v3.4: `list[str]` tanpa alasan, frontend menerima keduanya) + `exog_used`.
  - Periode demand & nilai exog dinormalisasi ke tanggal 1 (`preprocessing.normalize_period`). Import exog: baris ganda tanggal sama → baris terakhir menang; tanggal berbeda di bulan sama → error ("Jan-24" terbaca 24-Jan).
  - Import exog dua format (deteksi otomatis): panjang `variable_code, period, value [, product_code]` atau lebar `period [, product_code]` + kolom per kode. Angka lewat `utils.tabular.parse_decimal_id` (koma desimal, `%`, `Rp`, sel `-`/`NA`/kosong dilewati → `skipped`). Respons: `{format, imported, normalized, overwritten, skipped, warnings}`.
  - Coverage: target = bulan pertama..terakhir `demand_history` + horizon; variabel per produk dihitung terisi bila ada produk yang punya nilai (indikasi).

## 6.11 Loop Kapasitas Gudang → Adjust SS & Buffer (Fase 11.17, 19 Nov 2026)

Keputusan: `RECONCILIATION.md` §"Loop Validasi Kapasitas Gudang → Adjust SS & Buffer".

```
[2] MRP (SS, Buffer, ROP, EOQ) → [3] proyeksi stok → Σ stok akhir grup ≤ kapasitas di SEMUA periode?
      ↑                                                   ├─ ya    → [4] evaluasi + biaya
      └── planner terima usulan / isi custom ─────────────┴─ tidak → usulan adjust (tidak otomatis diterapkan)
```

- **Titik cek**: stok AKHIR periode skenario `proposed` (rumus thesis); kelebihan grup = max_t(Σ stok akhir anggota − kapasitas grup).
- **Usulan** (`capacity_adjustment_service.suggest`, simulasi di memori lewat `ReorderService.compute_for_run(adjustments=…)` + `StockProjectionService.compute_for_run(recs=…, scenarios=("proposed",))`, tidak disimpan): per grup overload turunkan service level satu anak tangga `99 → 98 → 97 → 95 → 92,5 → 90` (batas bawah 90%, material SS manual dilewati) → setelah batas bawah, potong Buffer anggota grup proporsional sebesar kelebihan → ulang tahap 2→3, maks `MAX_ITERATIONS = 10`. Status `within_capacity` | `adjusted` | `infeasible`; grup infeasible diberi penyebab `opening_stock` | `moq` | `cycle_stock` (`receipts` dihapus 20 Nov 2026).
- **Penerapan**: `ReorderService` membaca adjust berlaku (`CapacityAdjustmentReader`): `safety_stock` absolut menimpa SS (termasuk SS manual), `service_level_pct` saja → SS = Z(p)·σ_d·√L (tidak untuk SS manual), `buffer_stock` menimpa Buffer. ROP & S dihitung ulang otomatis lewat `compute_rop`.
- **Baseline tidak di-adjust**: proyeksi `baseline` memakai `system_policy_from_rec` (ROP & S digeser kembali sebesar selisih SS/Buffer sistem − adjust).
- **ROP** tidak di-adjust langsung (μ·L = fakta lead time). **EOQ berkendala kapasitas** (Hadley–Whitin, Lagrange) belum diimplementasi.

## 7. Storage Flow — Object Storage (S3-compatible)

```
forecastiq-bucket/
├── temp/
│   └── uploads/{session_id}/{filename}.csv          ← TTL 1 jam sebelum divalidasi
└── permanent/
    ├── datasets/{user_id}/{session_id}/raw.csv       ← dataset asli setelah divalidasi
    ├── forecasts/{user_id}/{run_id}.json
    ├── exports/{user_id}/{run_id}/export.xlsx
    └── overrides/{user_id}/{override_id}.json
```

Cron cleanup setiap 30 menit menghapus `temp/` yang sudah lewat `expires_at`.

**Provider-agnostic.** `storage_service.py` hanya memakai operasi S3 standar — `put_object`, `copy_object`, `delete_object` — tanpa presigned URL dan tanpa API khas vendor. Endpoint, region, kredensial, dan addressing style semuanya dibaca dari env (`S3_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_ADDRESSING_STYLE`), jadi pindah provider cukup ganti env tanpa menyentuh kode. Provider aktif: **IDCloudHost Object Storage** (`https://is3.cloudhost.id`, region `SouthJkt-a`) — lihat `RECONCILIATION.md` §Migrasi Object Storage untuk alasannya.

**Best-effort (23 Nov 2026).** `S3_*` kosong → upload demand & export tetap jalan tanpa arsip (`upload_sessions.file_url` NULL + warning); storage terkonfigurasi yang gagal tetap `STORAGE_UPLOAD_FAILED`. Lihat `RECONCILIATION.md` §"Validasi Import & Storage Best-effort".

`S3_ADDRESSING_STYLE` dipakai kalau provider tidak punya wildcard DNS `{bucket}.{endpoint}`: set `path` supaya boto3 memakai `{endpoint}/{bucket}/{key}`. Signature dipatok `s3v4`.

## 8. Error Handling

- Satu metode forecasting gagal fit saat backtest → exclude, lanjut ke metode kandidat lain.
- Semua kandidat gagal → `MODEL_SELECTION_FAILED`, `forecast_results.status` untuk produk tsb ditandai gagal (run lain tetap lanjut).
- Data < `BACKTEST_MIN_PERIODS` (atau `LSTM_MIN_PERIODS` khusus LSTM) → `INSUFFICIENT_DATA`, fail fast sebelum backtest.
- Timeout per-engine (`ENGINE_TIMEOUT_SECONDS` / `LSTM_ENGINE_TIMEOUT_SECONDS`) — bukan timeout global.
- Produk tanpa BOM terdaftar saat reorder/cost dihitung → `BOM_NOT_FOUND` (bukan fatal — forecast produk tidak bergantung BOM sama sekali).
- Rekomendasi melebihi kapasitas gudang → **bukan error**, ditandai `is_within_capacity = false` di response, planner tetap bisa lanjut dengan override.
- User terautentikasi tapi tidak berhak atas resource → `AUTH_FORBIDDEN` (403), bukan `404` (hindari kebocoran informasi keberadaan resource tetap dipertimbangkan per kasus).
- Kode (`code`) duplikat saat create/import produk atau material → `PRODUCT_CODE_EXISTS` / `MATERIAL_CODE_EXISTS` (400/422), bukan 500 dari constraint violation database yang bocor ke client.
- `target_id` override tidak ditemukan di tabel yang dirujuk `target_type` → `OVERRIDE_TARGET_NOT_FOUND` (404).
- Input kapasitas pallet/dus tidak lengkap/tidak valid untuk mode & unit produknya → `WAREHOUSE_CAPACITY_INVALID` (400) (Fase 10).
- Template biaya tidak ada → `COST_TEMPLATE_NOT_FOUND` (404); nama duplikat → `COST_TEMPLATE_NAME_EXISTS` (409). **Tidak ada template aktif bukan error** — EOQ/TIC fallback ke `DEFAULT_*` env dan `cost-summary.cost_source = "env"` (Fase 10).
- Nilai tidak valid di baris CSV import produk/material (mis. harga/MOQ negatif) → `UPLOAD_INVALID_FORMAT` per baris, bukan 500 dari `ValidationError` yang lolos (Fase 10).
- Tidak ada stack trace / detail internal yang di-expose ke client; semua di-log server-side.
- Validasi skema request gagal → 422 `VALIDATION_ERROR`; route/method tidak ada → `HTTP_404`/`HTTP_405`; exception tak tertangani → 500 `INTERNAL_ERROR` — semuanya tetap envelope `{success:false, error}` (CR v3.5 §1).
- Role tidak diizinkan untuk aksi tulis → 403 `AUTH_FORBIDDEN` (peta `app/utils/permissions.py`, §5.1). Run milik user lain **bukan** alasan 403 (Opsi A).

## 9. Testing & Coverage (ringkas — detail penuh di `AGENTS.md` §3)

| Layer | Minimum Coverage |
|---|---|
| Endpoints (routes) | 90% |
| Services (business logic) | 85% |
| Forecasting engine module (evaluation, registry, tiap engine) | 85% (mock/fixture data) |
| BOM/warehouse/EOQ/cost services | 85% — verifikasi manual hasil hitung dengan data contoh |
| Storage service | 80% (client S3 di-mock) |
| Database models | 70% |

## 10. Deployment — VPS Self-Hosted (Docker)

Target deployment dipindah dari Railway/Vercel ke **VPS self-hosted** (20 Agustus 2026, lihat `RECONCILIATION.md` §Deployment VPS). Storage → IDCloudHost, Auth → Supabase Auth, DB → Postgres di VPS yang sama (atau Supabase, tinggal ganti `DATABASE_URL`).

### Topologi

```
                    Internet
                       │  :80 / :443
              ┌───────▼───────┐
              │  Caddy         │  TLS otomatis (Let's Encrypt)
              │  (Caddyfile)   │  satu-satunya port yang terbuka ke publik
              └─┬───────────┬─┘
    /api/*, /health │         │  sisanya
              ┌────▼───┐   ┌───▼─────┐
              │ backend │   │ frontend │   jaringan internal compose,
              │  :8000  │   │  :3000   │   port TIDAK di-publish ke host
              └────┬───┘   └─────────┘
                   │
              ┌────▼────┐      ┌─────────────────┐
              │ postgres │      │ IDCloudHost S3   │ (eksternal)
              └──────────┘      └─────────────────┘
```

Frontend & backend berbagi satu domain → request API bersifat **same-origin**, jadi CORS tidak pernah jadi masalah di production.

### File

| File | Peran |
|---|---|
| `docker-compose.yml` | **dev saja** — bind mount + `--reload` + `npm run dev` |
| `docker-compose.prod.yml` | production — image di-build, port aplikasi tidak di-publish |
| `Caddyfile` | reverse proxy, TLS otomatis, security header |
| `.env.prod.example` | template seluruh konfigurasi server (salin → `.env.prod`, jangan di-commit) |
| `backend/Dockerfile` + `docker-entrypoint.sh` | non-root, healthcheck, `alembic upgrade head` saat start |
| `frontend/Dockerfile` | multi-stage → `output: "standalone"`, non-root |
| `backend/.dockerignore`, `frontend/.dockerignore` | mencegah `.env`, `.venv`, `node_modules` masuk image |

### Alur deploy

> Runbook langkah demi langkah (siapkan VPS, firewall, Docker, DNS, user admin pertama, backup, troubleshooting) ada di **`DEPLOYMENT.md`**. Ringkasnya:

```bash
cp .env.prod.example .env.prod && chmod 600 .env.prod   # lalu isi kredensial
make prod-up        # build + start; migrasi jalan otomatis di entrypoint
make prod-logs
make prod-deploy    # deploy ulang setelah git pull
```

Cron pembersih file temp (§7) dijadwalkan di crontab VPS:
`*/30 * * * * cd /path/ke/forecastiq && make prod-cleanup`

### Yang wajib diperhatikan

- **`NEXT_PUBLIC_*` di-inline saat build image**, bukan dibaca saat runtime. Mengubah nilainya di `.env.prod` tanpa `--build` tidak berpengaruh apa pun.
- **Migrasi jalan di entrypoint backend**, dan `set -e` membuat container gagal start kalau migrasi gagal — disengaja, supaya aplikasi tidak pernah hidup di atas skema yang salah. Bisa dimatikan lewat `RUN_MIGRATIONS=false`.
- **Firewall VPS**: buka 22, 80, 443 saja. Postgres tidak di-publish ke host oleh compose production.
- CI: lint + test + coverage gate sebelum merge (GitHub Actions) — belum ada deploy otomatis, deploy masih manual lewat SSH.
- **LSTM** (24 Nov 2026): `tensorflow>=2.16; python_version < "3.14"` aktif di `requirements.txt` → image Docker & CI (Python 3.11) memasang TF, sehingga LSTM yang dicentang di Pengaturan Forecast benar-benar ikut dibandingkan. venv dev Python 3.14 tidak punya wheel TF → LSTM tercatat gagal dengan alasan "TensorFlow belum terpasang" (tampil di run, bukan hilang). Konsekuensi: image +±1 GB, RAM training naik, dan run otomatis lebih lama (LSTM dilatih 2× per produk: backtest + fit penuh, 100 epoch).

---
*Lihat `RECONCILIATION.md` §"Rekonsiliasi v3.0" dan §"Rekonsiliasi v3.1" untuk daftar lengkap perubahan dari v2.0 dan alasannya.*
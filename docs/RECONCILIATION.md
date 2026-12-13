# Rekonsiliasi: AGENTS.md vs Notion Tech Docs — ForecastIQ

Dokumen ini mencatat titik-titik konflik yang ditemukan antara **AGENTS.md** yang dikirim user dan halaman Notion **"Technical Documentation — ForecastIQ"**, keputusan final yang diambil, dan alasannya. Tujuannya agar `PRD.md`, `ARCHITECTURE.md`, `AGENTS.md`, dan `TASK_BREAKDOWN.md` final tidak saling kontradiksi.

> Konteks penting: user mengonfirmasi tujuan ForecastIQ **sama dengan** project "raw material/inventory forecasting PPIC" yang sudah dirintis sebelumnya — jadi resolusi di bawah selalu condong ke pendekatan yang paling cocok untuk domain **konsumsi raw material** (sering intermittent/sporadis), bukan domain generic sales/retail forecasting.

## Tabel Konflik & Resolusi

| # | Topik | AGENTS.md | Notion Tech Docs | **Keputusan Final** | Alasan |
|---|---|---|---|---|---|
| 1 | Model selection | ADI/CV² → kuadran Syntetos-Boylan (smooth/erratic/intermittent/lumpy), MASE, weighted scoring via env | Scoring poin sederhana (n_points, seasonality, stationarity) | **Pakai pendekatan AGENTS.md (ADI/CV²/MASE)** | Konsumsi raw material sering intermittent/lumpy (bukan demand harian yang mulus seperti retail). Syntetos-Boylan adalah metode standar industri untuk klasifikasi demand seperti ini. MASE juga lebih valid dari MAPE saat ada periode dengan konsumsi nol. |
| 2 | Struktur service | `app/services/forecasting/` (forecast_service, classification, scoring_engine, registry, factory, engines/) | `app/core/` (parser, analyzer, selector, forecaster) + `app/models/` | **Pakai struktur AGENTS.md** | Lebih eksplisit memisahkan classification & scoring sebagai module sendiri — dibutuhkan untuk pendekatan ADI/CV² yang dipilih di atas. |
| 3 | Data model upload | `upload_sessions` + `project_id` (multi-project) | `uploads` (per user langsung, tanpa konsep project) | **Pakai `upload_sessions`, tanpa `project_id` di MVP** | Konsep "project" belum perlu untuk internal tool 1 perusahaan; disederhanakan dulu, bisa ditambah kalau nanti benar E2 multi-tenant SaaS. Ditandai sebagai keputusan terbuka di bawah. |
| 4 | Grouping job forecast | Tidak eksplisit disebut "job", lebih ke "run" | `forecast_jobs` dengan polling status | **Pakai `forecast_runs`** (gabungan istilah) dengan status PENDING/PROCESSING/COMPLETED/FAILED ala Notion, tapi struktur hasil per-material ala kebutuhan PPIC (1 run bisa mencakup banyak material sekaligus) | PPIC upload 1 file berisi banyak SKU/material sekaligus — beda dari asumsi Notion (1 file = 1 time series). Jadi 1 `forecast_run` menghasilkan banyak `forecast_results` (satu per material). |
| 5 | Master data material | Tidak dibahas eksplisit | Tidak dibahas eksplisit | **Tetap ada `materials`** (dari PRD sebelumnya: code, unit, lead_time, MOQ, safety stock manual) | Ini yang membedakan ForecastIQ-untuk-PPIC dari generic sales forecasting tool — reorder point & safety stock butuh lead time & MOQ per item. |
| 6 | Reorder & Safety Stock | Tidak dibahas (AGENTS.md fokus ke model selection & override) | Tidak dibahas | **Tetap ada `reorder_recommendations`** (dari PRD sebelumnya) | Ini core value untuk PPIC — forecast saja tidak actionable tanpa rekomendasi reorder. |
| 7 | Planner override & audit trail | Wajib, non-negotiable, dengan `OVERRIDE_REASON_REQUIRED` | Tidak dibahas sama sekali | **Pakai aturan AGENTS.md — wajib ada** | Sangat relevan untuk adopsi PPIC: planner harus bisa override rekomendasi sistem dengan alasan tercatat (untuk audit & kepercayaan). |
| 8 | Error codes | SESSION_EXPIRED, OVERRIDE_REASON_REQUIRED, MODEL_SELECTION_FAILED, PROJECT_NOT_FOUND, dst | UPLOAD_INVALID_FORMAT, JOB_NOT_FOUND, FORECAST_ENGINE_FAILED, dst | **Gabungan keduanya** — lihat daftar final di `ARCHITECTURE.md` §API Contract | Tidak ada konflik nyata di sini, hanya union dari dua daftar; `PROJECT_NOT_FOUND` dihapus karena konsep project tidak dipakai (lihat #3). |
| 9 | Storage flow R2 | `temp/` + `permanent/` (datasets, forecasts, exports, overrides), TTL 1 jam | `uploads/` + `exports/` saja, TTL 24 jam | **Pakai struktur AGENTS.md (temp/permanent + folder overrides), TTL 1 jam** | Lebih lengkap — permanent dataset raw CSV penting untuk audit trail PPIC, dan folder khusus overrides selaras dengan keputusan #7. |
| 10 | Auth | JWT + Supabase disebut di env, tidak detail | Supabase Auth eksplisit | **Supabase Auth + JWT** (keduanya konsisten, Supabase Auth issue JWT) | Tidak ada konflik nyata — union. |
| 11 | Fallback model saat gagal | Exclude engine gagal, lanjut ke kandidat lain; semua gagal → `MODEL_SELECTION_FAILED` | Fallback chain eksplisit: prophet → ets → arima | **Gabung**: coba kandidat sesuai urutan skor (bukan urutan hardcode prophet→ets→arima), exclude yang gagal, lanjut ke skor berikutnya; semua gagal → `MODEL_SELECTION_FAILED` | Urutan berbasis skor lebih konsisten dengan prinsip "weighted scoring, bukan if-else rigid" di AGENTS.md §5. |

## ⚠️ Temuan Penting: Gap Engine untuk Demand Intermittent/Lumpy

AGENTS.md menyebutkan aturan: *"pola intermittent/lumpy mengecualikan smoothing method standar tanpa dukungan intermittent"* — tapi baik AGENTS.md maupun Notion Tech Docs **hanya mendaftarkan 4 engine: ETS, Prophet, ARIMA, LightGBM**. Tidak satupun dari keempatnya didesain untuk demand intermittent/lumpy (yang justru paling umum terjadi pada konsumsi raw material — item yang jarang dipakai tapi kritikal).

**Konsekuensi jika dibiarkan:** untuk material dengan pola intermittent/lumpy (kemungkinan besar mayoritas raw material di PPIC), tahap "filter engine kandidat" akan mengecualikan semua 4 engine yang ada → tidak ada kandidat tersisa → `MODEL_SELECTION_FAILED` untuk hampir semua item yang justru paling butuh forecast akurat.

**Rekomendasi (ditambahkan ke arsitektur final):** tambah engine ke-5: `croston_engine.py` — implementasi **Croston's Method** atau **SBA (Syntetos-Boylan Approximation)**, metode standar industri khusus untuk intermittent demand forecasting. Engine ini otomatis terdaftar di `registry.py` tanpa mengubah orchestrator (`forecast_service.py`), sesuai prinsip Registry/Factory pattern yang sudah disepakati.

> **Status per v3.0 (lihat di bawah): approach ADI/CV²/Croston di atas SUPERSEDED.** Setelah dokumen ini ditulis, project pivot untuk mengimplementasikan metodologi thesis akademik (lihat Rekonsiliasi v3.0). Pendekatan klasifikasi kuadran demand & Croston/SBA **tidak dipakai lagi** di MVP — digantikan pendekatan komparatif (bandingkan semua metode via backtest, pilih akurasi terbaik) sesuai Bab III thesis. Bagian ini dipertahankan sebagai jejak historis keputusan v1–v2, bukan dihapus, sesuai prinsip "jejak keputusan harus tetap ada" (`AGENTS.md` larangan #13).

## Keputusan Terbuka (v1–v2, sudah dijawab sebagian di v3.0 — lihat catatan di tiap poin)

1. **Multi-tenant/"project" konsep** — MVP ini diasumsikan untuk 1 perusahaan (semua user share 1 pool material). Kalau nanti mau dijual sebagai SaaS ke banyak perusahaan, perlu ditambah `organization_id`/`project_id`. Tidak urgent untuk MVP. *(Masih terbuka di v3.0 — tidak berubah oleh pivot thesis.)*
2. **Update Notion Tech Docs** — halaman Notion sekarang sudah tidak sinkron dengan keputusan final ini. Belum diubah (belum diminta).
3. **Croston/SBA engine** — *(Superseded oleh v3.0 — lihat di bawah, engine ini tidak lagi bagian dari MVP.)*

---

## Rekonsiliasi v3.0 — Pivot ke Implementasi Thesis (25 Juli 2026)

### Konteks & Trigger

User meng-attach dua dokumen akademik ke project ini: **"Draft Thesis Noviana Asmoro - 202012320009.docx"** (judul: *Model Integrasi Machine Learning Forecasting dan Inventory Decision dengan Warehouse Capacity Constraint pada Produk Minuman RTD*) dan **"Simulasi Thesis.xlsx"** (workbook pendukung Bab I & Bab II thesis: data historis Forecast/Planning/Actual per SKU, tabel posisi penelitian, dan tabel literature review).

Setelah dibandingkan dengan `PRD.md`/`ARCHITECTURE.md`/`AGENTS.md` versi v2.0 (hasil rekonsiliasi AGENTS.md vs Notion), ditemukan beberapa perbedaan mendasar (lihat tabel di bawah). User secara eksplisit mengonfirmasi: **"Tool = implementasi thesis"** — artinya ForecastIQ harus dibangun mengikuti metodologi persis yang dipakai di thesis, bukan sekadar mengambil sebagian ide.

### Bukti dari `Simulasi Thesis.xlsx`

Sheet **"Bab II Posisi Penelitian"** (baris 8, row penelitian milik Noviana Asmoro sendiri) secara eksplisit mengonfirmasi kombinasi final:

- Objek kajian: **FMCG — kategori Beverage**
- Metode peramalan dipakai: **Exponential Smoothing ✓, Rata-rata Bergerak ✓, Random Forest ✓, LSTM ✓, XGBoost ✓** — sedangkan ARIMA, Holt-Winters, SVR, MLR, Decision Tree, Neural Network (generic), AdaBoost **tidak dipakai** (kosong/"-").
- Integrasi Persediaan: **Ya**
- Keterbatasan Kapasitas Gudang: **Ya**
- Optimasi Persediaan: **Ya**
- Optimasi Biaya: **Ya**
- Visualisasi Data (Power BI): **Tidak** (bukan variabel penelitian, tapi tidak menghalangi ForecastIQ tetap punya dashboard sebagai fitur produk, bukan bagian dari klaim ilmiah thesis).

Sheet **"Bab I Plan vs Forecast"** memuat struktur data riil perusahaan objek penelitian: per varian/SKU (mis. *KIN Yogurt Original 200ml*, kode `KBYPL 200`), dengan kolom **Forecast** (hasil metode existing perusahaan), **Planning** (rencana produksi aktual setelah judgment planner), **Actual** (realisasi produksi), per bulan, selama 2024–2025. Struktur 3-seri paralel ini (bukan cuma 1 kolom "actual konsumsi") penting untuk desain data model baru — lihat §Data Model v3.0 di `ARCHITECTURE.md`.

### Tabel Perubahan Utama (v2.0 → v3.0)

| Aspek | v2.0 (sebelumnya) | v3.0 (mengikuti thesis) | Alasan |
|---|---|---|---|
| Objek forecasting | Raw material langsung (forecasting demand produk jadi = Out of Scope MVP) | **Produk jadi (finished goods/SKU minuman RTD)** — raw material/packaging diturunkan via **BOM** (Bill of Materials) dari forecast produk jadi | Ini persis objek penelitian thesis: forecasting fokus ke produk minuman RTD botol, packaging material dihitung sebagai turunannya. Backward-calc via BOM naik status dari "Roadmap Post-MVP" jadi **MVP wajib**. |
| Metode forecasting | ETS, ARIMA, Prophet (TODO), LightGBM, Croston/SBA | **Moving Average, Exponential Smoothing (baseline konvensional)** + **Random Forest, XGBoost, LSTM (ML)** | Sesuai konfirmasi tabel Posisi Penelitian di atas. ARIMA/Prophet/LightGBM/Croston **dikeluarkan dari MVP** (bukan dihapus permanen — lihat "Keputusan Terbuka v3.0" di bawah). |
| Cara pilih metode ("Auto Model Selection") | Klasifikasi ADI/CV² → kuadran Syntetos-Boylan → filter kandidat per kuadran → weighted scoring (MASE + guardrail + fit) | **Comparative backtest**: jalankan ke-5 metode di atas untuk tiap SKU, hitung metrik akurasi, pilih metode dengan error terendah — tanpa klasifikasi kuadran demand | Ini pendekatan yang dipakai di Bab III thesis (bandingkan semua metode secara langsung via pengujian peramalan, bukan klasifikasi pola demand dulu). Prinsip "weighted scoring via config" tetap dipertahankan sebagai opsi (lihat Keputusan Terbuka), tapi default MVP mengikuti thesis apa adanya. |
| Metrik evaluasi forecast | MASE (dipilih khusus karena valid saat ada demand nol) | **MAD, MFE, MSE, MAPE** (4 metrik, sesuai Bab III thesis) | Harus match dengan metodologi pengujian yang akan dipertanggungjawabkan di thesis. MASE tetap disimpan sebagai metrik tambahan opsional (lihat Keputusan Terbuka #2) karena secara teknis lebih robust untuk data raw material yang intermittent. |
| Safety stock | SS = Z × STD × √L (rumus klasik, sudah ada) | **Sama** (SS = Z × STD × √L) — tidak berubah | Formula di v2.0 sudah identik dengan formula Bab III thesis. Tidak ada konflik. |
| Buffer stock | Tidak ada konsep ini | **Baru:** Buffer Stock = (Standar Pemakaian Material − Aktual Pemakaian Material) × 100%, di mana Standar Pemakaian = Output Produksi × BOM | Wajib ada di thesis untuk mengantisipasi waste produksi. Butuh data BOM (formulasi) dan output produksi aktual. |
| Reorder qty | Reorder point + qty pertimbangkan MOQ (tanpa EOQ) | **Tambah EOQ dinamis**: TC = nS + Σ(Iₜ × H), untuk menentukan jumlah pesanan ekonomis, dikombinasikan dengan MOQ sebagai batas bawah | Salah satu tujuan penelitian eksplisit thesis: "menghasilkan model optimasi terintegrasi untuk meminimalkan total biaya persediaan dan biaya penyimpanan." |
| Warehouse capacity constraint | Tidak ada modul ini sama sekali | **Modul baru**: hitung kapasitas gudang berbasis palet (Jumlah palet = Luas Gudang ÷ Dimensi Palet; Kapasitas material = Jumlah palet × Qty material/palet), lalu validasi apakah rekomendasi inventory/EOQ result muat secara fisik di gudang | Ini bagian dari **judul thesis** — komponen paling khas dan tidak boleh hilang. |
| Evaluasi kinerja inventory | Tidak eksplisit dibahas di PRD v2.0 | **Baru, eksplisit:** Service Level, Fill Rate, Stock Out Rate, Inventory Turnover — semua dengan rumus dari Bab III thesis | Selaras dengan FR-6 dashboard v2.0, tapi sekarang formula & definisinya dikunci mengikuti thesis. |
| Total cost | Belum ada perhitungan total biaya eksplisit | **Baru:** TIC (Total Inventory Cost) = Ordering Cost + Holding Cost, dengan metrik keberhasilan tambahan "% penghematan" = (TIC aktual − TIC usulan) / TIC aktual × 100% | Tujuan penelitian #4 thesis: optimasi untuk meminimumkan total biaya. |
| Data historis | `consumption_history` — 1 seri (qty pemakaian) per material per tanggal | **Perlu diperluas** agar bisa menyimpan 3 seri paralel (Forecast eksisting perusahaan / Planning / Actual) per SKU per bulan, agar ForecastIQ bisa **membuktikan** peningkatan akurasi dibanding metode existing perusahaan (bagian dari success metric thesis) | Struktur data riil di `Simulasi Thesis.xlsx` sheet "Bab I Plan vs Forecast" memuat 3 kolom paralel ini, bukan cuma 1 kolom actual. |

### Yang TIDAK berubah (tetap dipertahankan dari v2.0)

- **Planner override & audit trail (FR-5)** — thesis tidak membahas ini sama sekali, tapi tidak bertentangan, dan ini fitur bernilai tinggi untuk adopsi PPIC riil. Diperlakukan sebagai **fitur produk tambahan ForecastIQ di luar klaim akademik thesis**, tetap wajib ada.
- **Dashboard & visualisasi (FR-6)** — thesis eksplisit menandai "Visualisasi Power BI: Tidak" sebagai variabel penelitian (karena bukan itu yang mereka uji), tapi itu tidak berarti ForecastIQ dilarang punya dashboard. Dashboard tetap ada sebagai kebutuhan produk.
- **Struktur `upload_sessions`, response standard, role-based access, storage flow R2** — tidak tersentuh oleh pivot ini, seluruhnya independen dari metodologi forecasting.
- Prinsip **1 fungsi murni per metode forecasting** (`forecast_<method>(df, horizon) -> EngineResult`), **Registry pattern**, **fail gracefully per item/per engine** — pola arsitektur ini dipertahankan, hanya isi `MODEL_REGISTRY`-nya yang berganti metode.

### Keputusan Terbuka v3.0 (perlu dikonfirmasi user — tidak blocking, tapi sebaiknya direview)

1. **Cakupan produk vs raw material**: v3.0 ini menjadikan forecasting produk jadi (SKU minuman RTD) sebagai objek utama, dengan raw material/packaging sebagai turunan BOM. Apakah ForecastIQ **tetap mempertahankan** kemampuan forecasting **langsung** atas raw material (tanpa BOM), untuk item yang datanya hanya tersedia di level bahan baku (bukan produk jadi)? Rekomendasi saya: **pertahankan keduanya** — endpoint forecast bisa jalan di level `product` (lalu di-breakdown via BOM) ATAU langsung di level `material` (kalau user tidak punya BOM lengkap) — supaya tool tetap berguna untuk kasus PPIC yang lebih umum, tidak hanya kasus 1 perusahaan di thesis.
2. **ARIMA/Prophet/LightGBM/Croston**: dikeluarkan dari daftar `FORECAST_ENGINES_ENABLED` default MVP, tapi kode/kontrak engine sebelumnya tidak dihapus dari referensi arsitektur — cukup dinonaktifkan via env var, sesuai prinsip "tambah/kurang metode tanpa ubah kode" yang sudah disepakati. Jika suatu saat produk dijual ke banyak perusahaan (bukan cuma 1 case study), engine-engine ini kemungkinan besar akan dipakai ulang untuk item raw material yang polanya intermittent (Croston tetap metode standar industri terbaik untuk itu) — Confirm: setuju didiamkan nonaktif (bukan dihapus total) di v3.0?
3. **MASE vs MAD/MFE/MSE/MAPE**: default MVP memakai 4 metrik thesis untuk keperluan validasi akademik. Apakah MASE tetap dihitung & disimpan sebagai metrik tambahan (tidak ditampilkan ke thesis, tapi berguna secara produk saat nanti dipakai multi-perusahaan dengan item intermittent)? Rekomendasi saya: ya, hitung & simpan semua metrik (MAD/MFE/MSE/MAPE/MASE), tampilkan MAD/MFE/MSE/MAPE sebagai default di UI/laporan thesis.
4. **Multi-tenant/"project" konsep** — pertanyaan lama dari v1–v2, masih belum urgent, tidak berubah oleh pivot ini.

---

## Rekonsiliasi v3.1 — Merge dengan Kode & Dokumen GitHub Aktual (25 Juli 2026)

### Konteks & Trigger

User meminta dokumen v3.0 dicek dan dicocokkan dengan dokumen di repo GitHub tersambung (`budipriyoutomo/forecasting-thesis`, sync source project ini). Ternyata `claude/*.md` yang jadi basis penulisan v3.0 **sudah tertinggal (stale)** dari repo asli — repo GitHub sudah berkembang lebih jauh dengan 6 keputusan tambahan (lahir dari proses implementasi nyata) yang tidak pernah disinkronkan balik ke project ini.

**Temuan yang jauh lebih penting:** repo GitHub bukan cuma dokumen — di sana sudah ada **kode backend lengkap dan teruji** untuk **Fase 0–8** dari `TASK_BREAKDOWN.md` versi lama (v2.0, arsitektur raw material + ADI/CV² + ETS/ARIMA/LightGBM/Croston), semuanya ditandai selesai dengan coverage ~95%:

- Fase 0 (monorepo setup, CI) ✅
- Fase 1 (auth Supabase JWT + RBAC `require_role`) ✅
- Fase 2 (CRUD master data material + import CSV) ✅
- Fase 3 (upload/ingestion, `storage_service` R2 temp→permanent, cron cleanup) ✅
- Fase 4 (Auto Model Selection Engine — `classification.py` ADI/CV², `ets_engine.py`/`arima_engine.py`/`lightgbm_engine.py`/`croston_engine.py`, `registry.py`, `forecast_service.py` mode auto & manual) ✅
- Fase 5 (`reorder_service.compute_reorder` — safety stock, reorder point, order qty, status urgent/safe/overstock) ✅
- Fase 6 (`override_service` — append-only, audit trail, `OVERRIDE_TARGET_NOT_FOUND`) ✅
- Fase 7 (dashboard — `dashboard_service`, `ForecastChart`, `ExplanationBox`) ✅
- Fase 8 (export Excel/PDF — `export_service`, builder fungsi murni) ✅
- Fase 9 (hardening/E2E/deployment) — **belum**.

User dikonfirmasi (via pertanyaan eksplisit di sesi ini): kode existing ini **dimigrasi/direfactor** menuju arsitektur v3.0 (implementasi thesis), bukan dibiarkan terpisah dan bukan didiamkan sampai keputusan lanjutan. Lihat §"Rencana Migrasi v3.1" di `TASK_BREAKDOWN.md` untuk detail per-fase.

### 6 Keputusan Implementasi dari GitHub (RECONCILIATION #12–17 versi repo) — Digabungkan ke v3.1

Keputusan ini lahir dari proses coding nyata (bukan dari draft dokumen), dan **semuanya tetap berlaku di v3.1** karena sifatnya generik (bukan spesifik ke metodologi ADI/CV² v2.0 yang sudah superseded):

| # | Keputusan | Tetap berlaku di v3.1? | Catatan |
|---|---|---|---|
| 12 | `AUTH_FORBIDDEN` (403) — role tidak diizinkan akses resource | ✅ Ya | Generik RBAC, tidak terkait metodologi forecasting. |
| 13 | `MATERIAL_CODE_EXISTS` (409) — konflik keunikan kode saat create/import | ✅ Ya, diperluas | Berlaku juga untuk `products.code` (entitas baru v3.0) — ditambah error code baru senada, lihat di bawah. |
| 14 | `consumption_history.material_id` dibuat nullable + kolom `material_code` (mengatasi kode di file upload yang belum terdaftar di master data) | ✅ Ya, pola dipertahankan | Di v3.1, `demand_history.product_id` mengikuti pola sama: nullable + kolom `product_code`, agar upload tidak ditolak total hanya karena SKU belum terdaftar. |
| 15 | Kolom `status` di `forecast_results` (COMPLETED/INSUFFICIENT_DATA/MODEL_SELECTION_FAILED per-item) | ✅ Ya | Tetap dibutuhkan di v3.1 — kegagalan 1 produk tidak boleh menggagalkan run (AGENTS.md §5). |
| 16 | `POST /reorder/recommendations` (generate+persist) + `current_stock` sebagai **input request**, bukan kolom tabel | ✅ Ya | Pola yang sama dipakai untuk endpoint EOQ/warehouse-validation baru di v3.1 — generate dulu via POST, baru bisa di-GET. |
| 17 | `OVERRIDE_TARGET_NOT_FOUND` (404) — target override polimorfik tidak ditemukan | ✅ Ya | Target: `forecast_result` & `reorder_recommendation`. (`material_requirement` sempat ditambah v3.1, dihapus 24 Agustus 2026 — lihat §"Forecast produk-only".) |

**Error code tambahan baru di v3.1** (mengikuti pola #13 di atas, supaya konsisten): `PRODUCT_CODE_EXISTS` (409) — konflik keunikan `products.code`. Ditambahkan di sini dulu sebelum dipakai di kode, sesuai larangan §13 AGENTS.md.

Daftar error code final v3.1 (union dari v3.0 + 6 keputusan git + 1 tambahan baru) — lihat `ARCHITECTURE.md` §5 dan `AGENTS.md` §4 untuk daftar lengkap yang sudah diperbarui.

### Implikasi ke Dokumen Lain (sudah diterapkan)

- **`ARCHITECTURE.md`**: daftar error codes final ditambah `AUTH_FORBIDDEN`, `MATERIAL_CODE_EXISTS`, `PRODUCT_CODE_EXISTS`, `OVERRIDE_TARGET_NOT_FOUND`; tabel `demand_history` menyertakan catatan pola `product_id` nullable + `product_code`; tabel `forecast_results` menyertakan kolom `status`; endpoint reorder ditulis sebagai `POST` (generate) + `GET` (filter), dengan `current_stock` sebagai parameter request.
- **`AGENTS.md`**: daftar error code final §4 diperbarui; checklist PR §11 ditambah item terkait pola `*_code` unik dan `POST` sebelum `GET` untuk resource yang di-generate.
- **`TASK_BREAKDOWN.md`**: ditulis ulang total sebagai **rencana migrasi** dari kode v2.0 existing menuju v3.0 — bukan daftar fase greenfield. Lihat dokumen tsb untuk urutan migrasi per-fase (apa yang dipertahankan, diganti, atau net-new).

### Batasan Diketahui: Akses Tulis ke GitHub

Sesi ini **tidak punya GitHub connector tersambung** (dicek via `ListConnectors` — kosong; dicari di marketplace via `SearchMcpRegistry` — tidak ditemukan konektor GitHub yang bisa langsung dipasang). Artinya saya belum bisa membuka PR langsung ke `budipriyoutomo/forecasting-thesis`. User diminta untuk memeriksa **Settings → Connectors** di claude.ai untuk opsi GitHub (kalau tersedia di organisasi/plan-nya) dan mengaktifkannya untuk chat ini; sementara itu dokumen final tetap disimpan di project ini dan dikirim sebagai file agar bisa di-commit manual.

---

## Fase Migrasi 7 — Total Biaya & Evaluasi Kinerja Inventory (26 Juli 2026)

### Konteks
Fase Migrasi 7 (net-new) mengimplementasikan `cost_service.py`, `inventory_metrics_service.py`, model `inventory_metrics`, dan endpoint `GET /forecast/runs/{run_id}/cost-summary` + `GET /forecast/runs/{run_id}/inventory-metrics`. Rumus TIC & % penghematan sudah baku di `ARCHITECTURE.md` §6.8; rumus 4 metrik kinerja inventory (service level, fill rate, stock out rate, inventory turnover) **tidak** dispesifikasikan di doc maupun ditemukan di `Simulasi Thesis.xlsx` (hanya disebut nama di sheet "Bab II Penelitian Terdahulu"). Keputusan di bawah diambil bersama user (26 Juli 2026) agar bisa dipertanggungjawabkan di thesis.

### Keputusan
1. **`cost_service.py` tidak menduplikasi rumus.** `compute_tic`, `compute_savings_pct`, `compute_eoq` sudah ada di `reorder_service.py` (sisa Fase 5) — `cost_service.py` meng-*import* & mengorkestrasi, bukan menyalin (hindari dua sumber kebenaran rumus). `CostService.get_cost_summary` mengagregasi TIC usulan dari `reorder_recommendations` tersimpan (ForecastIQ) dan menghitung TIC baseline dari seri **planning** perusahaan (planning → BOM breakdown → EOQ per material, simetris dengan jalur forecast), lalu `savings_pct = (TIC_baseline − TIC_usulan) / TIC_baseline × 100`.
2. **Rumus 4 metrik kinerja inventory** (fungsi murni, diverifikasi manual, AGENTS.md §3), atas dua deret selaras `demand`/`supply` per periode:
   - `shortage_t = max(0, demand_t − supply_t)`
   - `fill_rate = 1 − Σshortage_t / Σdemand_t` (β, berbasis unit)
   - `stock_out_rate = jumlah periode(shortage_t > 0) / T`
   - `service_level = 1 − stock_out_rate` (α, berbasis siklus/periode)
   - `inventory_turnover = Σdemand_t / rata-rata(supply_t)` (throughput ÷ persediaan rata-rata sebagai proksi)
   - Kasus batas: `Σdemand = 0` → fill_rate & service_level = 1, stock_out_rate = 0; `rata-rata(supply) = 0` → turnover = 0. Nilai fraksi 0..1, dibulatkan 4 desimal.
3. **Dua scope per run** (user memilih "keduanya", supaya dashboard bisa membuktikan perbaikan kinerja thesis) — tabel `inventory_metrics` mendapat kolom tambahan **`scope`** (`baseline` / `forecastiq`), additive di luar skema §4 doc:
   - `scope='baseline'` (per **produk**): `demand=actual`, `supply=planning` dari `demand_history` — kinerja inventory kondisi EXISTING perusahaan.
   - `scope='forecastiq'` (per **produk**): `demand=actual`, `supply=forecast ForecastIQ` dari `forecast_results.forecast_data`, diselaraskan per periode (`date`). Hanya periode yang beririsan yang dihitung; bila horizon forecast run tidak beririsan dengan periode historis `demand_history`, baris `forecastiq` tidak dihasilkan (bukan error). Pada data simulasi thesis (forecast/planning/actual di periode yang sama) irisan tersedia → angka riil.
   - Fungsi metrik murni identik untuk kedua scope; hanya sumber `supply` yang berbeda. `scope` membuat penambahan sumber supply lain di masa depan cukup ubah orkestrasi, tanpa ubah engine.
4. **Endpoint `GET` (bukan `POST`)** sesuai kontrak §5 — metrik & cost-summary dihitung dari data run tersimpan tanpa input request-time (beda dari reorder yang butuh `current_stock`), jadi larangan #18 tidak berlaku; dihitung lazily saat `GET`, hasil `inventory_metrics` dipersist (replace-per-run) untuk dashboard.

---

## Fase Migrasi 8 — Planner Override untuk Entitas Baru (26 Juli 2026)

### Konteks
`overrides` + `override_service.py` (append-only, `reason` wajib, `OVERRIDE_REASON_REQUIRED`, `OVERRIDE_TARGET_NOT_FOUND`) **dipertahankan penuh** dari v2.0 — tidak ada perubahan skema/logic inti. Tambahan v3.0: `target_type` kini bisa merujuk **`material_requirement`** (selain `forecast_result`/`reorder_recommendation`), sesuai AGENTS.md §5 "setiap forecast_result, material_requirement, dan reorder_recommendation harus bisa di-override".

### Keputusan
1. **Tanpa tabel/kolom baru.** Mekanisme polimorfik yang sudah ada (dict `resolvers` target_type→fetcher + `SNAPSHOT_BUILDERS` target_type→snapshot) cukup diperluas satu entri, bukan ditulis ulang.
2. **Resolver** `material_requirement` → `SqlMaterialRequirementRepository.get_requirement` (sudah ada sejak Fase 5), didaftarkan di `deps.py` (TODO Fase 8 di komentar deps dihapus).
3. **Snapshot builder** `_snapshot_material_requirement` menyimpan `forecast_qty`, `standard_usage_qty`, `actual_usage_qty`, `buffer_stock_pct` sebagai `previous_value` (audit trail). Data asli `material_requirements` tidak diubah (append-only).
4. **Schema** `OverrideCreateRequest.target_type` (Literal) diperluas dengan `material_requirement` — nilai di luar tiga itu tetap otomatis 422.
5. `OVERRIDE_TARGET_NOT_FOUND` tervalidasi juga untuk `target_type` baru (test regresi + test baru). Tidak ada error code baru.

---

## Fase Migrasi 9 — Dashboard & Export (backend) (27 Juli 2026)

### Konteks
Fase 9 = dashboard diperluas + export diperluas + cutover final. Bagian **backend** (dashboard summary + export kolom) dikerjakan lebih dulu (TDD); frontend widget baru & cutover destruktif menyusul (butuh keputusan user).

### Keputusan
1. **Dashboard additive, bukan rewrite.** `DashboardService` mendapat 2 repo opsional (`warehouse_repo`, `inventory_metrics_repo`, default `None`) → widget `warehouse` & `inventory_metrics` bernilai `null` bila repo tak disuntik, sehingga test & pemakaian v2.0 (4 argumen posisional) tidak putus. Ditambah ke ringkasan run terakhir: `total_inventory_cost` (Σ TIC reorder recs), `avg_mape` (metrik v3.0 di samping `avg_mase` legacy). Metrik inventory dirata-rata per scope (`baseline`/`forecastiq`).
2. **Export backward-compatible.** Kolom EOQ/biaya (`buffer_stock`, `eoq_qty`, `ordering_cost`, `holding_cost`, `total_inventory_cost`) ditambah **setelah** kolom lama di reorder xlsx — `status` tetap kolom 5, jadi konsumen/tes lama tidak bergeser. Rec lama tanpa field baru → sel kosong (`getattr(..., None)`).
3. **Cutover butuh persetujuan user** (destruktif) — disetujui user 27 Juli 2026 ("sesuaikan dengan v3.0 saja dan tolong merge"), lihat sub-bagian di bawah.

### Cutover ke v3.0-only (27 Juli 2026)
1. **Drop kolom legacy** `forecast_results.data_profile` (kuadran ADI/CV² v2.0) dan `forecast_results.material_id` (+ index `ix_forecast_results_material_id`) via migration `b8c9d0e1f2a3`. Diverifikasi lebih dulu: kedua kolom **tidak ditulis** (`ForecastResult(...)` hanya mengisi `product_id`) dan **tidak dibaca/difilter** kode aktif; tak ada test yang mengisinya. Migration reversible (downgrade re-add kolom nullable + index). Model `forecast_result.py` disinkronkan (kolom dihapus).
2. **`consumption_history` TIDAK di-drop** (27 Juli 2026). Dinilai masih terjalin di jalur upload/ingestion raw-material v2.0 (`uploads.py`, `deps.py`, `cleanup_temp_uploads.py`, `reorder_service`, `preprocessing`) yang sengaja dipertahankan untuk forecasting raw material di luar scope thesis (§Keputusan Terbuka v3.0 poin 1/2). Meng-drop-nya dinilai = rewrite jalur itu, di luar maksud "sesuaikan v3.0 saja". → **Dibalik 4 Agustus 2026, lihat §Pensiun Jalur Raw-Material v2.0 di bawah.**
3. **Engine legacy** (`engines/legacy/`, `forecasting/legacy/`) tetap ada, tidak dihapus (AGENTS.md larangan #16).
4. **Merge** `migration/v3-thesis` → `main` (`--no-ff`, riwayat per-fase dipertahankan). Backend 332 test + frontend 53 test hijau sebelum merge.

---

## Pensiun Jalur Raw-Material v2.0 (4 Agustus 2026)

### Konteks & Trigger

Audit pasca-cutover mencari dead code dengan pola yang sama seperti yang menyingkap endpoint `material-requirements` hilang. Ditemukan `SqlConsumptionHistoryRepository.list_for_material` nol pemanggil. Penelusuran lanjutan menunjukkan asumsi di §Cutover poin 2 (**"masih terjalin di jalur upload/ingestion raw-material v2.0"**) **sudah tidak benar sejak Fase Migrasi 3**:

| Klaim 27 Juli | Kenyataan 4 Agustus |
|---|---|
| `uploads.py` menulis consumption | `UploadService` menulis `demand_history`; nama fungsi endpoint saja yang masih `upload_consumption_history` (kini di-rename) |
| ingestion menerima raw material | `REQUIRED_COLUMNS` = `{product_code, period, actual}` — upload `material_code` **ditolak**, tabel mustahil terisi |
| `reorder_service` membaca consumption | μ/σ diambil dari breakdown BOM atas forecast produk; `demand_stats` nol pemanggil |
| `cleanup_temp_uploads` memakainya | merakit `UploadService` dengan keyword usang → `TypeError`, job memang tidak pernah jalan (lihat bugfix terpisah) |

Jadi tabelnya bukan "jarang dipakai" melainkan **mati total**: tidak bisa diisi, tidak pernah dibaca.

### Keputusan

User memilih **drop & bersihkan** (4 Agustus 2026), sekaligus **melepas §Keputusan Terbuka v3.0 poin 1** (mempertahankan forecasting raw material langsung) dari scope v3.0.

1. **Migration `c9d0e1f2a3b4`** — drop tabel `consumption_history` + 3 indeksnya. Reversible: `downgrade()` membuat ulang struktur persis definisi `9a85016d7be7`. **Isi baris tidak kembali** — backup dulu bila instance produksi masih menyimpan histori v2.0 yang bernilai.
2. **Dihapus dari kode**: `models/consumption_history.py`, `SqlConsumptionHistoryRepository`, `reorder_service.demand_stats` (dead), import terkait di `deps.py` & `models_registry.py`, test `test_consumption_bulk_add`.
3. **Endpoint di-rename** `upload_consumption_history` → `upload_demand_history` (nama fungsi internal; path `POST /api/v1/uploads` tidak berubah, **bukan breaking change**).
4. **Engine legacy TETAP** di `engines/legacy/` & `forecasting/legacy/` — keputusan terpisah (§Keputusan Terbuka poin 2, AGENTS.md larangan #16) dan masih berlaku.
5. **Konsekuensi yang dicatat di PRD**: menghidupkan lagi jalur raw material bukan sekadar mengubah `FORECAST_ENGINES_ENABLED` — butuh tabel histori baru, mode ingestion `material_code`, dan jalur forecast/reorder level material.

Backend 339 test hijau (turun 1 karena test repo yang dihapus), coverage 92.42%.

---

## Redesign Frontend ke shadcn/ui (11 Agustus 2026)

### Konteks & Trigger

`components.json` sudah ada sejak awal tapi hanya satu komponen yang pernah digenerate
(`button.tsx`); sisanya `<table>`/`<input>` bergaya manual. Navigasi bernama `SidebarNav`
padahal merender bar horizontal di header. Redesign menyeluruh dikerjakan di branch
`feat/frontend-redesign` (backend tidak disentuh sama sekali).

### Keputusan

1. **Tetap Tailwind v3.4, tidak naik ke v4.** Diverifikasi langsung ke registry shadcn:
   `/r/styles/new-york/*.json` masih menyajikan `cssVars` format HSL + field
   `tailwind.config` untuk di-patch, jadi jalur v3 hidup penuh di CLI 4.16.2. Migrasi v4
   menuntut ganti plugin postcss, memindahkan konfigurasi ke `@theme` di CSS, dan menaikkan
   batas browser (Safari 16.4+) — pekerjaan yang layak diverifikasi sendiri, bukan
   ditumpangkan ke redesign.
2. **TanStack Table dipatok `8.21.3` (exact), bukan v9.** `npm install` memasang v9 sebagai
   mayor terbaru dengan API yang berbeda total (`useTable`, `createCoreRowModel`, sistem
   *feature*). Dokumentasi data table shadcn — rujukan yang akan dicari orang saat menyentuh
   tabel ini — seluruhnya v8, dan `data-table` **bukan** item registry (dicek: 404) sehingga
   tidak ada jalur CLI yang menambalnya otomatis. Pilihan versi dikurung di
   `components/common/DataTable.tsx`; pindah ke v9 = menyunting satu berkas.
3. **CLI shadcn tidak menambal semuanya — tiga celah ditutup manual.** `bg-popover`/
   `text-popover` dipakai `dialog`/`dropdown-menu`/`select`/`popover`/`command` tapi
   `--popover` tidak ikut ditulis ke `globals.css` maupun `tailwind.config.ts` (latar
   dropdown jadi transparan); `tailwindcss-animate` tidak ikut terpasang padahal 12 utility
   animasinya dipakai; keyframes accordion belum ada. Ketiganya bug diam — build tetap lolos.
4. **Token `--chart-1..5` dan `--success` dihitung, bukan dipilih dengan mata.** Palet chart
   divalidasi terhadap surface tiap mode (terang `#ffffff`, gelap `#020817`): lolos lightness
   band, chroma floor, CVD ΔE 9,1/8,4, normal-vision ΔE 19,6/19,3. Urutan slot adalah
   mekanisme keamanan buta warna — **jangan diacak dan jangan diputar untuk seri ke-6**.
   `--chart-3/4/5` di mode terang berada di bawah kontras 3:1, jadi chart terang yang memakai
   slot 3 ke atas wajib membawa label langsung atau tampilan tabel (chart yang ada sekarang
   hanya memakai slot 1–2, jadi belum terikat). `--success` diverifikasi 5,07:1 di terang dan
   11,45:1 di gelap.
5. **`src/lib/navigation.ts` jadi sumber tunggal struktur navigasi.** Sidebar dan breadcrumb
   membaca daftar yang sama supaya tidak bisa saling tidak sinkron.
6. **`src/lib/format.ts` memusatkan format angka.** Sebelumnya `MaterialRequirementsTable`
   dan `CostSummaryCard` punya helper identik masing-masing sementara `ReorderTable` mencetak
   Decimal mentah (`22400.0000`). Semua fungsi menerima `string | number | null | undefined`
   karena backend menyerialisasi Decimal sebagai string (AGENTS.md §4); nilai kosong → `—`,
   tapi **nol tetap `0`**.
7. **Radix Select tidak menerima `value=""`,** padahal `""` adalah kontrak "mode otomatis" di
   `MethodSelector` dan "semua produk" di filter BOM. Dipakai sentinel internal yang
   diterjemahkan di batas komponen; test memastikan yang keluar ke pemanggil tetap `""`.
8. **`vitest.setup.ts` men-stub `matchMedia`, `ResizeObserver`, dan pointer capture.** Bukan
   kosmetik: tanpanya komponen sidebar dan Radix Select melempar di jsdom.

### Dua perubahan perilaku menyusul (11 Agustus 2026)

Awalnya keduanya ditinggalkan karena mengubah perilaku, bukan tampilan; atas permintaan user
diselesaikan sekalian di branch yang sama.

9. **Konfirmasi hapus.** `components/common/ConfirmDialog.tsx` (di atas `AlertDialog`) dipasang
   di tabel produk, material, dan BOM. `description` wajib dan berisi konsekuensi konkret —
   pertanyaan "Hapus produk?" saja tidak memberi tahu bahwa baris BOM yang menunjuk produk itu
   ikut terdampak. Label pemicu dan label konfirmasi sengaja **dibedakan** ("Hapus" vs
   "Ya, hapus produk"): Radix tidak melepas pemicu dari DOM saat dialog terbuka, jadi label
   kembar menyulitkan pengguna screen reader.
10. **`AuditTrail` akhirnya dirender** — di dalam dialog override `MaterialRequirementsTable`,
    sepanel di bawah formnya. Alasannya bukan sekadar "harus dipakai": planner perlu melihat
    apakah baris itu sudah pernah di-override dan dengan alasan apa **sebelum** menimpanya.

### Hasil

Frontend 129 test hijau (dari 66), typecheck & eslint bersih, build sukses. Komponen `ui/`
1 → 29. Halaman ber-`DataTable` naik ~50–65 kB First Load JS — kalau nanti terasa berat,
sasaran pertama adalah memuat `DataTable` secara dinamis.

## Migrasi Object Storage: Cloudflare R2 → IDCloudHost (20 Agustus 2026)

**Pemicu.** Rencana deployment bergeser dari Railway/Vercel ke VPS. Karena infrastruktur lain
pindah ke penyedia Indonesia, object storage ikut dipindah ke **IDCloudHost Object Storage**
supaya berada di region yang sama dengan aplikasi (latensi upload/export) dan satu tagihan.

**Kenapa perpindahannya murah.** `storage_service.py` sejak Fase 3 hanya memakai tiga operasi
S3 standar — `put_object`, `copy_object`, `delete_object` — tanpa presigned URL dan tanpa API
khas Cloudflare, dengan client boto3 di-inject lewat konstruktor. Jadi seluruh body service
**nol perubahan**; yang diganti hanya fungsi builder client-nya.

**Yang berubah:**

1. `build_r2_client()` → **`build_s3_client()`**. Endpoint tidak lagi diturunkan dari account ID
   (`https://{account}.r2.cloudflarestorage.com`) melainkan dibaca utuh dari `S3_ENDPOINT_URL`.
   Ini alasan utama env-nya di-*rename* dan bukan sekadar diisi nilai baru: bentuk URL R2
   men-encode asumsi vendor ke dalam kode.
2. Env `CLOUDFLARE_R2_ACCOUNT_ID/ACCESS_KEY/SECRET_KEY/BUCKET_NAME` →
   `S3_ENDPOINT_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET_NAME`, plus dua env baru:
   - **`S3_REGION`** (default `SouthJkt-a`). R2 memakai `region_name="auto"`, yang **hanya**
     valid di R2 — signature v4 ikut menandatangani region, jadi nilai `auto` ditolak provider lain.
   - **`S3_ADDRESSING_STYLE`** (default `auto`). Virtual-host style (`{bucket}.{endpoint}`)
     butuh wildcard DNS di sisi provider; kalau ternyata tidak tersedia, set `path` **lewat env
     di server, tanpa deploy ulang kode**. Signature dipatok `s3v4`.
3. Komentar/docstring yang menyebut "R2" sebagai penyedia aktual diganti "object storage".
   Yang menyebut R2 sebagai *contoh* provider dipertahankan.

**Yang TIDAK berubah:** layout key (`temp/uploads/…`, `permanent/datasets/…`,
`permanent/exports/…`) identik, jadi tidak ada migrasi skema. Kalau nanti sudah ada data
produksi di R2, pindahnya cukup `rclone sync`. Per tanggal ini belum pernah deploy, jadi
tidak ada data yang perlu dipindah.

**Belum diverifikasi terhadap server sungguhan.** Test memakai client boto3 yang di-mock
(`370 passed, 1 skipped`). Yang masih perlu dicek saat kredensial IDCloudHost sudah ada:
apakah `copy_object` didukung penuh (dipakai `move_to_permanent`), dan apakah addressing style
`auto` bekerja atau harus dipaksa `path`.

## Deployment: Railway/Vercel → VPS Self-Hosted (20 Agustus 2026)

**Pemicu.** Audit kesiapan deploy: kode sudah hijau (backend 370 test, frontend 129 test,
`next build` sukses), tapi **tidak ada satu pun artefak deployment yang layak production**.
`docker-compose.yml` yang ada adalah compose *dev* — bind-mount source, `uvicorn --reload`,
frontend dijalankan dengan `npm run dev`. Menjalankan itu di VPS berarti menjalankan dev
server sebagai production.

**Temuan paling serius: tidak ada `.dockerignore` di mana pun.** `backend/Dockerfile` memakai
`COPY . .`, jadi `backend/.env` (kredensial) dan `backend/.venv` (553 MB, interpreter 3.14 yang
tidak kompatibel dengan image 3.11) ikut masuk image. File `.env` di dalam image bukan sekadar
boros: `docker history` menyimpan layer selamanya, jadi kredensial tetap terbaca meski file
dihapus di layer berikutnya. Ini ditambal duluan sebelum image pertama pernah di-build.

**Keputusan & alasannya:**

1. **Compose production terpisah, bukan menambal compose dev.** Perbedaannya terlalu
   fundamental (bind-mount vs image, reload vs tidak, port publish vs tidak) — satu file
   dengan override akan menyembunyikan perbedaan yang justru harus terlihat.
2. **Caddy, bukan Nginx.** TLS Let's Encrypt otomatis termasuk perpanjangan; Nginx butuh
   certbot + cron sendiri. Untuk deployment satu domain, konfigurasi Caddy ±30 baris.
3. **Satu domain untuk frontend & backend** (`/api/*` + `/health` → backend, sisanya →
   frontend). Konsekuensinya request API jadi same-origin, jadi seluruh kelas bug CORS di
   production hilang, bukan sekadar dikonfigurasi dengan benar.
4. **Migrasi di entrypoint container, bukan langkah deploy manual.** `set -e` membuat
   container gagal start kalau `alembic upgrade head` gagal — disengaja: aplikasi hidup di
   atas skema yang salah lebih berbahaya daripada aplikasi yang tidak hidup. Bisa dimatikan
   lewat `RUN_MIGRATIONS=false` untuk kasus rollback manual.
5. **Port aplikasi tidak di-publish ke host.** Backend/frontend/Postgres hanya ada di jaringan
   internal compose; satu-satunya pintu masuk adalah Caddy di 80/443. Compose dev sebelumnya
   mem-publish Postgres ke `0.0.0.0:5432` dengan password `forecastiq/forecastiq` — aman di
   laptop, fatal di VPS.
6. **Non-root user di kedua image** + healthcheck yang dipakai compose (`depends_on:
   condition: service_healthy` pada Postgres, supaya migrasi tidak jalan sebelum DB siap).
7. **`output: "standalone"` di `next.config.mjs`** — image runner cuma butuh `server.js` +
   node_modules minimal (66 MB) alih-alih seluruh `node_modules` (±500 MB).
8. **`FORECAST_ENGINES_ENABLED` di `.env.prod.example` sengaja tanpa `lstm`.** TensorFlow masih
   di-comment di `requirements.txt`, jadi `lstm` akan di-exclude otomatis oleh engine. Lebih
   baik ketiadaannya eksplisit di konfigurasi daripada tampak aktif tapi diam-diam dilewati.

**Jebakan yang didokumentasikan, bukan dihilangkan:** `NEXT_PUBLIC_*` di-inline ke bundel saat
`next build`, jadi mengubahnya di `.env.prod` tanpa `--build` tidak berpengaruh. Ini sifat
Next.js, bukan bug — dicatat di Dockerfile, compose, `.env.prod.example`, dan §10.

**Belum terverifikasi:** Docker daemon di mesin dev sedang mati saat pekerjaan ini dilakukan,
jadi `docker compose ... config` sudah divalidasi (exit 0) dan `next build --standalone` sudah
terbukti menghasilkan `server.js`, tapi **kedua image belum pernah benar-benar di-build**.
Ini juga yang membuat item "verifikasi image Docker backend" di `TASK_BREAKDOWN.md` §10 tetap
terbuka.

---
*Dokumen ini adalah working note, bukan bagian dari deliverable utama — tapi disimpan agar keputusan tidak hilang/terulang tanya lagi di masa depan.*

## Forecast Produk-Only: Hapus Turunan BOM/Material dari Hasil Forecast (24 Agustus 2026)

**Keputusan user:** hasil forecast adalah **produk**, bukan material. Jalur "forecast produk → breakdown BOM → `material_requirements`" **dihapus total** (opsi hapus, bukan sekadar dinonaktifkan), termasuk endpoint, schema, komponen frontend, tabel DB, dan test terkait.

### Alasan
Turunan ke material membuat hasil satu forecast run punya dua level entitas (produk & material) padahal yang diminta hanya level produk. Sisa jalur itu (endpoint, target override, tabel per run) menambah permukaan yang harus dijaga tanpa dipakai.

### Yang dihapus
| Lapis | Item |
|---|---|
| DB | Tabel `material_requirements` (migrasi `d0e1f2a3b4c5_v3_drop_material_requirements`) + baris `overrides` dengan `target_type='material_requirement'` |
| Model/Repo | `app/models/material_requirement.py`, `app/repositories/material_requirement_repository.py` |
| Service | `ForecastRunService._build_requirements` & `.list_requirements` (ctor turun jadi `forecast_repo`, `products`, `demand`); `bom_service.breakdown_requirements` (versi non-deret, jadi nol pemanggil) |
| API | `GET /forecast/runs/{run_id}/material-requirements`, `MaterialRequirementOut`, resolver + snapshot builder override, entri Literal `material_requirement` (kini 422) |
| Frontend | `MaterialRequirementsTable.tsx` (+test), `useMaterialRequirements`, `api.forecast.materialRequirements`, tipe `MaterialRequirement`, `OverrideTargetType.material_requirement`, seksi "Kebutuhan Material (BOM)" di `forecast/new/config` |

### Yang TETAP (sengaja tidak disentuh)
- **BOM sebagai master data** — CRUD, import CSV, halaman `/boms`.
- **Reorder & cost** — `reorder_service` dan `cost_service` tetap menurunkan kebutuhan material dari forecast produk lewat `bom_service.breakdown_requirements_series`, **di memori**, tanpa tabel turunan. Buffer stock (`compute_standard_usage`/`compute_buffer_stock`) juga tetap.

Konsekuensinya: BOM bukan lagi bagian dari *hasil* forecast, hanya input perhitungan downstream.

### Breaking change (disadari & disetujui)
- `GET /forecast/runs/{run_id}/material-requirements` kini **404**.
- `POST /overrides` dengan `target_type: "material_requirement"` kini **422**.
- Migrasi bersifat **destruktif**: `downgrade()` mengembalikan struktur tabel tapi **bukan isinya**, dan baris override bertarget material sudah dihapus permanen. Backup DB sebelum `alembic upgrade head` di produksi.

### Guard regresi
`test_run_produk_only_tanpa_turunan_material` (service), `test_endpoint_material_requirements_sudah_tidak_ada` (API 404), `test_create_override_material_requirement_422` (schema). Backend 359 test PASSED, frontend 123 test PASSED, `tsc --noEmit` & ESLint bersih.

## Kapasitas Gudang per Produk (24 Agustus 2026)

**Keputusan user:** konfigurasi gudang adalah **produk + kapasitas**, di mana kapasitas
adalah **angka bebas isian planner** — bukan diturunkan dari luas gudang × dimensi
palet seperti desain Fase Migrasi 6 sebelumnya.

### Alasan
Desain berbasis palet (`warehouse_area_m2` ÷ footprint palet, `materials.qty_per_pallet`)
memaksa asumsi fisik (racking, satuan palet) yang tidak cocok dengan cara planner
sebenarnya berpikir soal kapasitas gudang — mereka tahu angka kapasitasnya (mis. dari
pengalaman/observasi lapangan), bukan dimensi palet dan luas gudang dalam m².

### Yang berubah
| Lapis | Sebelum | Sesudah |
|---|---|---|
| `warehouse_config` | 1 baris global per `category`, `warehouse_area_m2` + `pallet_dimension` | 1 baris per `product_id` (unique), `capacity_qty` bebas |
| `warehouse_validations` | Agregat: `total_pallet_capacity`/`total_pallet_required` | `is_within_capacity` (agregat) + `details` (JSONB list per produk: `product_id`, `required_qty`, `capacity_qty`, `is_within_capacity`) |
| Validasi | Σ (safety_stock + buffer + eoq) material ÷ qty_per_pallet, dibanding kapasitas palet gudang | Per produk: Σ qty forecast produk di run itu, dibanding `capacity_qty` produk itu |
| `materials.qty_per_pallet` | Ada (NUMERIC nullable) | **Dihapus** — tidak ada pemakai lagi setelah validasi lepas dari palet (keputusan user eksplisit: hapus, bukan biarkan nganggur) |
| Endpoint | `GET/PUT /warehouse/config` (satu baris) | CRUD penuh: `GET` (list + by id), `POST`, `PUT`, `DELETE` per baris — pola sama seperti `/boms` |

`materials.dimension` (`{length, width, height}`) **tidak** ikut dihapus — di luar
pertanyaan user (hanya `qty_per_pallet` yang diminta hapus), dan secara semantik
tetap dimensi fisik material yang independen dari cara kapasitas gudang dihitung.

### Konsekuensi pada modul lain
Reorder, cost, dan BOM breakdown **tidak disentuh** — semuanya beroperasi di level
material lewat `bom_service.breakdown_requirements_series`, sama sekali independen
dari `warehouse_config`. Validasi kapasitas gudang murni downstream: forecast produk
→ (opsional) dibandingkan kapasitas produk itu, tanpa melibatkan BOM/material sama
sekali.

### Breaking change (disadari & disetujui)
- `GET /api/v1/warehouse/config` sekarang balikin **array**, bukan objek tunggal.
- `PUT /api/v1/warehouse/config` (tanpa id) sudah tidak ada — diganti `POST` (create) dan `PUT /warehouse/config/{id}` (update capacity_qty saja).
- Response `GET /forecast/runs/{run_id}/warehouse-validation` berubah bentuk total (`total_pallet_capacity`/`total_pallet_required`) → `details` per produk.
- `dashboard/summary.warehouse` berubah dari `{is_within_capacity, total_pallet_required, total_pallet_capacity}` → `{is_within_capacity, n_products_over, n_products_checked}`.
- Migrasi `e1f2a3b4c5d6` **destruktif**: `warehouse_config`/`warehouse_validations` lama di-drop, isinya tidak bisa dipetakan otomatis ke produk (tidak ada relasi kategori→produk) — planner isi ulang dari halaman Warehouse. `materials.qty_per_pallet` juga di-drop; `downgrade()` mengembalikan struktur tapi bukan isinya. Backup DB sebelum `alembic upgrade head` di produksi.

### Guard regresi
Backend: `test_warehouse_service.py` & `test_warehouse_api.py` ditulis ulang total (CRUD + validasi per produk), `test_dashboard_service.py` & `test_seed_demo_data.py` disesuaikan. Frontend: `WarehouseConfigForm.test.tsx`, `WarehouseConfigTable.test.tsx`, `WarehouseCapacityBadge.test.tsx` ditulis ulang. 369 test backend PASSED, 143 test frontend PASSED, `tsc --noEmit`, `next lint`, dan `next build` bersih.

## Konsolidasi Master Data: Kapasitas Pallet/Dus, Harga, Template Biaya (2 Oktober 2026)

**Trigger:** user minta satu kelompok **Master Data** berisi master kapasitas gudang
(pallet, dus, atau kombinasi), master barang/material beserta harga, master BOM, dan
master template biaya (biaya pembelian material, overhead seperti listrik, biaya
penyimpanan = depresiasi aset pallet/rak/alat handling). Keputusan di bawah dijawab
user satu per satu (Fase 0 todo, 2 Oktober 2026).

### Keputusan user
| # | Pertanyaan | Keputusan |
|---|---|---|
| Q1 | Di mana faktor konversi pallet → dus? | Di **baris kapasitas** (`warehouse_config.dus_per_pallet`), bukan di master produk |
| Q1b | Satuan pembanding forecast? | Ikut `products.unit`: unit "dus-like" (`DUS`/`KARTON`/`BOX`/`CTN`, case-insensitive) → kapasitas efektif dalam dus dibandingkan langsung; unit lain (mis. `PCS`) → wajib `pcs_per_dus`, kapasitas efektif dikali `pcs_per_dus` |
| Q2 | Harga ditambahkan ke mana? | Material (`unit_price`) **dan** produk jadi (`cost_price` = HPP, `selling_price` = harga jual) |
| Q2c | Mata uang? | **IDR saja**, tanpa kolom currency |
| Q3 | Cakupan template biaya? | Boleh banyak template, **tepat satu aktif global** dipakai semua material |
| Q3b | Hubungan dengan env? | Template aktif jadi sumber utama S & H; **env `DEFAULT_ORDERING_COST`/`DEFAULT_HOLDING_COST_RATE` jadi fallback** bila tidak ada template aktif |
| Q4a | Depresiasi → H? | **H diisi manual** oleh planner di template |
| Q4b/e | Overhead masuk mana? | Overhead & depresiasi **hanya referensi**: sistem menampilkan *saran H* = (Σ depresiasi/bln + Σ overhead/bln) ÷ total kapasitas efektif gudang (dus). Yang dipakai EOQ tetap H manual |
| Q4c | Biaya pembelian di TIC? | **Informasi saja** — TIC tetap `ordering + holding` (sesuai thesis), biaya pembelian tampil sebagai angka terpisah |
| Q4d | S (biaya pesan) dari mana? | Satu field `ordering_cost` di template aktif |

### Keputusan teknis turunan (diambil assistant, dicatat agar bisa dikoreksi)
1. **`warehouse_config.capacity_qty` dipertahankan** sebagai kapasitas efektif dalam
   unit produk, **dihitung ulang server-side** setiap create/update dari
   `pallet_qty`/`dus_qty`/`dus_per_pallet`/`pcs_per_dus`. Akibatnya `validate_capacity()`,
   `warehouse_validations.details`, `WarehouseCapacityBadge`, dan `dashboard/summary`
   **tidak berubah** — perubahan hanya di sisi input. `capacity_qty` tidak lagi boleh
   dikirim client (diabaikan/ditolak di schema request baru).
2. **`uom` jadi turunan**, bukan isian bebas lagi: diisi otomatis = `products.unit`
   (karena `capacity_qty` sekarang selalu dalam unit produk). Kolom tetap ada → response
   tetap punya `uom` (backward-compatible untuk pembaca).
3. **Migrasi data lama** (non-destruktif): baris existing → `capacity_mode = 'DUS'`,
   `dus_qty = capacity_qty`, `pallet_qty = 0`; bila unit produk bukan dus-like,
   `pcs_per_dus = 1` → `capacity_qty` hasil hitung ulang **sama persis** dengan nilai
   lama. Planner disarankan merapikan angka ini dari halaman Kapasitas Gudang.
4. Rumus kapasitas efektif:
   `dus_total = pallet_qty × dus_per_pallet + dus_qty` (mode `PALLET` → `dus_qty = 0`,
   mode `DUS` → `pallet_qty = 0`, mode `COMBINED` → keduanya);
   `capacity_qty = dus_total` (unit dus-like) atau `dus_total × pcs_per_dus` (unit lain).
5. **Depresiasi garis lurus per bulan**: `(purchase_price − salvage_value) ÷ useful_life_months × qty`.
   Satuan periode template = **bulan** (sama dengan periode demand thesis).
6. **Saran H** dibagi Σ kapasitas efektif dalam **dus** (sebelum dikali `pcs_per_dus`)
   seluruh baris `warehouse_config` → saran H per dus per bulan. Bila belum ada
   kapasitas terkonfigurasi, saran H = `null`.
7. **Biaya pembelian** (informasi) di `cost-summary`: `purchase_cost` = Σ kebutuhan
   material sepanjang horizon (hasil `breakdown_requirements_series`) × `unit_price`.
   Material tanpa harga dilewati dan dihitung di `n_materials_without_price`.
8. **Biaya material per unit produk via BOM** (read-only): Σ `qty_per_unit × unit_price`
   — ditampilkan berdampingan dengan HPP produk sebagai pembanding, tidak menimpa HPP.
9. Item template disimpan nested: `PUT /cost-templates/{id}` mengganti seluruh daftar
   item (replace-all), bukan endpoint terpisah per item.
10. Error code baru: `COST_TEMPLATE_NOT_FOUND` (404), `COST_TEMPLATE_NAME_EXISTS` (409),
    `WAREHOUSE_CAPACITY_INVALID` (400 — ditambah saat implementasi 10.2: kewajiban
    `pcs_per_dus` bergantung `products.unit` yang hanya diketahui di service, jadi tidak
    bisa divalidasi Pydantic saja).
    Sekaligus mendokumentasikan `WAREHOUSE_CONFIG_EXISTS` (409) yang **sudah dipakai di
    kode sejak 24 Agustus 2026** (`utils/exceptions.py`) tapi belum pernah masuk daftar
    `AGENTS.md` §4 — drift yang diperbaiki di sini.
11. Hak akses: tulis template biaya & kapasitas = `admin` (pola `/warehouse/config`);
    baca = semua role terautentikasi.
12. Template baru **tidak otomatis aktif** — aktivasi selalu eksplisit
    (`POST /cost-templates/{id}/activate`) supaya S & H EOQ tidak berubah diam-diam saat
    admin sekadar menyusun draf template. Aktivasi = dua UPDATE (matikan yang lain, lalu
    aktifkan) agar partial unique index tidak pernah sempat dilanggar.
13. Validasi item template (field wajib per `item_type`, nilai sisa ≤ harga beli) di
    schema → 422, mengikuti konvensi validasi field lain di repo (bukan error code baru).
14. **Efek samping backfill pada saran H:** baris kapasitas lama untuk produk non-dus
    di-backfill `pcs_per_dus = 1`, sehingga `capacity_dus`-nya = angka PCS lama dan ikut
    membesarkan Σ kapasitas dus → saran H terlalu kecil sampai planner merapikan baris
    itu (isi pcs/dus sebenarnya). Saran H hanya referensi, EOQ tidak terdampak.
15. **Ganti template setelah reorder dibuat → perbandingan TIC sementara asimetris.**
    TIC usulan dibaca dari `reorder_recommendations` tersimpan (S & H saat reorder
    di-generate), sedangkan TIC baseline dihitung ulang saat `cost-summary` diminta
    dengan template yang aktif *sekarang*. Setelah mengaktifkan template lain, generate
    ulang reorder agar keduanya memakai S & H yang sama. Tidak diselesaikan dengan
    menyimpan S & H per run (perubahan skema) — dicatat sebagai batasan yang disadari.
16. Integrasi bersifat opsional di konstruktor (`cost_templates=None`, `materials=None`)
    sehingga `ReorderService`/`CostService` lama & seluruh test-nya tetap valid tanpa
    perubahan; argumen `ordering_cost`/`holding_cost` `CostService` kini berperan
    sebagai fallback setara env.

### Yang TIDAK berubah
- Rumus `compute_eoq`, `compute_tic`, `compute_savings_pct` — hanya **sumber** nilai S & H
  yang berubah. Angka simulasi thesis tetap reproducible (tanpa template aktif = perilaku lama).
- `warehouse_validations` & response `GET /forecast/runs/{run_id}/warehouse-validation`.
- Struktur tabel `boms`.

### Breaking change (disadari)
- Request `POST`/`PUT /warehouse/config` berubah: `capacity_qty` & `uom` diganti
  `capacity_mode` + `pallet_qty`/`dus_qty`/`dus_per_pallet`/`pcs_per_dus`. Response
  **tetap** memuat `capacity_qty` & `uom` (ditambah field baru).
- Menu **Gudang** pindah dari grup "Operasional" ke "Master Data" dengan label
  "Kapasitas Gudang" (URL `/warehouse` tetap).

---

## Rekonsiliasi v3.2 — Fase 11.0: Fix Satuan Safety Stock & ROP (29 Oktober 2026)

Sumber: `docs/REVISI_V2.md` §3.7. Bug, diperbaiki terlepas dari keputusan thesis lain.

### Masalah
`ReorderService.generate_for_run` mengambil μ/σ dari deret forecast **per periode**
(bulanan di data thesis) lalu mengalikannya dengan `lead_time_days`. Untuk data bulanan,
ROP & order-up-to membengkak ≈30× dan SS ≈√30×.

### Keputusan
1. `compute_reorder` tetap fungsi murni dengan kontrak **μ/σ harian** (tidak berubah).
2. Konversi dilakukan di orkestrasi: `μ_d = μ_p / d`, `σ_d = σ_p / √d` (asumsi demand
   harian independen — dicatat sebagai asumsi di thesis). `d = days_in_period(...)` =
   median selisih tanggal `forecast_data`; tanpa tanggal / < 2 titik → `d = 1`
   (perilaku lama, deret dianggap harian).
3. `SERVICE_LEVEL_Z` diganti `SERVICE_LEVEL_PCT` (default 95). Z = Φ⁻¹(pct/100) via
   `statistics.NormalDist` (stdlib, tanpa dependency baru), rentang valid 50 < pct < 100.
   `SERVICE_LEVEL_Z` lama di `.env` diabaikan (`extra="ignore"`).

### Dampak (disadari)
- Angka SS/ROP/qty pesan untuk run **bulanan** berubah drastis (turun ke skala benar).
  Rekomendasi reorder lama yang tersimpan tidak dihitung ulang otomatis → generate ulang.
- Z 95% berubah 1.65 → 1.6449 (selisih < 0,4%).
- Tidak ada perubahan skema, endpoint, atau response.

### Keputusan blocking REVISI_V2 §6 (dijawab user 29 Oktober 2026)
1. Kapasitas gudang **produk + material** (polimorfik) — membalik *sebagian* keputusan 24 Agustus; level produk tetap.
2. Target training = **`actual`**.
3. Estimasi pemakaian material: **forecast (usulan) dan planning (baseline)**, dihitung berdampingan.
4. **Bottle dibeli jadi** — EOQ/kapasitas untuk Cap + Bottle; Preform informasi saja.
5. i (%) **diturunkan otomatis** dari biaya simpan tahunan ÷ rata-rata nilai persediaan, bisa di-override.
6. Ranking metode: **3 kolom ranking (MAD, |MFE|, MAPE)** sebagai acuan; pemenang otomatis ditentukan **master data Pengaturan Forecast** (default `mad`) — user minta setting metode tidak di env. Lihat §Fase 11.2a di bawah.
7. Variabel eksternal: **musim, cuaca & temperatur, harga, promosi & event** tersedia → 🆕 master data variabel eksternal dinamis dengan toggle aktif/nonaktif (Fase 11.2b).
8. Buffer qty = `max(0, aktual/standar − 1) × kebutuhan material periode`.

### Fase 11.2a — Pengaturan Forecast sebagai master data + 3 kolom ranking (29 Oktober 2026)
1. **Env `FORECAST_RANKING_METRIC` dihapus** (config, `.env.example`, `.env.prod.example`). Permintaan
   user: setting metode tidak disimpan di env. Penggantinya tabel `forecast_settings` (satu baris,
   `CHECK id = 1`), endpoint `GET/PUT /forecast-settings` (tulis: admin), menu Master Data →
   Pengaturan Forecast. Tanpa baris → default `mad` di kode (migration tidak men-seed).
2. **Default berubah `mape` → `mad`** (Keputusan #6). Opsi dibatasi `mad | mfe_abs | mape` (thesis:
   MAD/MFE/MAPE); `mse` tidak lagi bisa dipilih (fungsi engine masih menerimanya).
3. Metrik dibaca **sekali per run** dan dicatat di `forecast_runs.ranking_metric` (nullable) supaya
   hasil run lama tetap bisa dijelaskan setelah pengaturan diubah. Mode manual → NULL.
4. `rank_candidates()` (fungsi murni) menambah `rank_mad`, `rank_mfe` (|MFE|), `rank_mape` ke
   `candidates_evaluated` (JSONB — tanpa perubahan skema). Seri → peringkat sama (1, 1, 3);
   metrik tak terdefinisi → null.

5. **Daftar metode aktif ikut pindah** (permintaan user 30 Okt 2026): env `FORECAST_ENGINES_ENABLED`
   dihapus → kolom `forecast_settings.enabled_methods` (`VARCHAR(50)[]`, NULL = seluruh
   `MODEL_REGISTRY`, array kosong ditolak CHECK). Halaman Pengaturan Forecast punya checkbox
   metode (minimal satu). `GET /forecast/methods` kini membaca master data. Nama di luar registry
   → `UNSUPPORTED_FORECAST_METHOD` (400, code yang sudah terdaftar). Metode aktif dibaca sekali
   per run; tidak disnapshot ke `forecast_runs` karena `candidates_evaluated` sudah mencatat
   metode yang benar-benar dibandingkan.
6. Engine legacy tetap tidak bisa dipilih dari UI sebelum didaftarkan ulang di `MODEL_REGISTRY`
   (larangan #16 tetap: file tidak dihapus).

**Breaking change (disadari):** deploy yang masih mengisi `FORECAST_RANKING_METRIC` /
`FORECAST_ENGINES_ENABLED` di `.env`
akan diabaikan diam-diam (`extra="ignore"`) — pemenang beralih ke default `mad` dan **seluruh**
metode (termasuk LSTM yang sengaja dikeluarkan di production, catatan #8 §Deployment VPS) aktif
sampai admin menyimpan pengaturan. Runbook: `DEPLOYMENT.md` §9. Run lama (sebelum migrasi `e6f7a8b9c0d1`) tidak punya kolom peringkat
& `ranking_metric` NULL; UI menampilkan "—" dan tidak mengklaim metrik pemenang.

### Fase 11.1–11.8 — implementasi alur thesis v3.2 (30 Oktober 2026)
1. **11.2 sisa**: grid α thesis + pemilihan α by MAD, label MAPE (Lewis), feature importance RF/XGB,
   grid search `GridSearchCV` + `TimeSeriesSplit` (di-tuning pada data train saja; sampel < 6 →
   parameter tetap), cap outlier IQR opsional. Semua opsi = master data, default grid search OFF
   (run jauh lebih lama; aktifkan untuk run thesis). Engine menerima argumen opsional `options`.
2. **Bug tanggal horizon bulanan** ikut diperbaiki: `last + 31 hari` bergeser dari awal bulan;
   kini melangkah per bulan kalender (dibutuhkan agar sejajar variabel eksternal & proyeksi stok).
3. **11.2b variabel eksternal**: kode = nama fitur ML (snake_case, tidak boleh `month`/`lag_n`).
   Variabel aktif tanpa nilai lengkap untuk histori + horizon di-drop per produk dan dicatat di
   `hyperparameters.exog_dropped`.
4. **11.1 buffer**: rumus lama `compute_buffer_stock` (selalu 0 saat waste) **dihapus** beserta testnya,
   diganti `compute_waste_factor` + `compute_buffer_qty`. Faktor = Σ aktual ÷ Σ standar (agregat).
   Buffer ditambahkan ke ROP & order-up-to.
5. **11.3 BOM multi-level**: tabel `material_components` terpisah dari `boms` (struktur `boms` tidak
   berubah). Komponen level ≥ 2 tidak ikut breakdown kebutuhan (Keputusan #4).
6. **11.4 EOQ klasik**: `SERVICE_LEVEL_PCT` (env dari 11.0) & rencana `EOQ_METHOD` dipindah ke master
   data. Material tanpa harga/i (%) → EOQ dinamis + `item_status`. Item biaya `MAINTENANCE` & basis
   tahunan; saran i (%) memakai rata-rata nilai persediaan dari snapshot stok (11.5).
7. **11.5 stok**: keputusan #16 direvisi — snapshot ERP terakhir menang, `current_stock` request = fallback.
8. **11.6 kapasitas material**: membalik *sebagian* keputusan 24 Agustus — `warehouse_config` polimorfik;
   validasi kapasitas produk lama tidak berubah. Pesanan EOQ di proyeksi diasumsikan tiba di periode
   yang sama (lead time < 1 periode bulanan) — asumsi thesis. Skenario baseline hanya bila planning
   tersedia untuk seluruh periode horizon (data upload saat ini histori, jadi umumnya tidak tersedia).
9. **11.7 evaluasi material** dari proyeksi stok; shortage cost juga di baris produk & cost summary.
10. **11.8** `POST /forecast/runs/{id}/plan`; UI tombol "Jalankan perencanaan". Export Excel/PDF
    `GET /forecast/runs/{id}/stock-projection/export` (?format, ?scenario) dan
    `/inventory-metrics/export` (?format, ?target_type) — kolom target pakai **kode** material/produk
    (bukan UUID) supaya langsung jadi lampiran thesis. Export metrik membaca baris **tersimpan**
    (hasil perhitungan terakhir), bukan menghitung ulang.

**Batasan / asumsi untuk thesis:** demand harian independen (konversi σ), alokasi shortage material
bersama proporsional, pesanan tiba dalam periode, baseline butuh planning horizon.

---

## Rekonsiliasi v3.3 — Sinkronisasi dengan Dokumen Thesis 7 Nov 2026

Acuan: `docs/TODO-v3.md` (Fase 11.9–11.13), `Rumus thesis untuk program.docx` (7 Nov),
`Simulasi Thesis.xlsx` versi 7 Nov. Branch `feat/v3.3-thesis-sync`.

### Fase 11.9 — Kebijakan ROP & Qty Pesan Configurable (sumber tunggal)

**Masalah.** Tabel Reorder dan Proyeksi Stok menghitung titik & qty pesan dengan rumus berbeda —
Reorder: ROP = μ_d·L + SS + B, qty = max(MOQ, ceil(S − stok)); Proyeksi: level = SS + B,
qty = n × EOQ, pembanding `<`. Satu material bisa "perlu pesan" di satu tabel dan "aman" di tabel
lain. Tabel Reorder juga menampilkan dua angka qty (`recommended_order_qty` & `eoq_qty`) tanpa
penjelasan. Rumus ROP di docx thesis masih kosong.

**Keputusan (assistant, dicatat agar bisa dikoreksi):**
1. Dua setting baru di master data Pengaturan Forecast (bukan env — pola `eoq_method`):
   `rop_formula` = `standard` (μ·L + SS) | `with_buffer` (μ·L + SS + B, **default**) dan
   `order_qty_policy` = `order_up_to` (max(MOQ, ceil(S − stok)), **default**) | `eoq`.
   Default = perilaku tabel Reorder sebelum v3.3. Begitu docx terisi, cukup ganti default.
2. **Sumber tunggal** di `reorder_service.py`: `compute_rop`, `compute_order_qty`, `OrderPolicy`.
   Proyeksi Stok merekonstruksi kebijakan dari baris `reorder_recommendations` run itu
   (`order_policy_from_rec`) — tidak menghitung ulang.
3. Kebijakan `eoq` = **n × EOQ**, n ≥ 1 terkecil s.d. stok + n·EOQ ≥ ROP (bukan 1 × EOQ: bila
   pemakaian sebulan > EOQ, proyeksi akan kekurangan stok terus). EOQ ≤ 0 → fallback
   `order_up_to`. EOQ sudah dibulatkan ke MOQ, tidak dibulatkan ulang.
4. Pembanding disatukan: **stok ≤ ROP** → pesan (proyeksi dulu `<`).
5. Kolom audit + input proyeksi di `reorder_recommendations`: `rop_formula_used`,
   `order_qty_policy_used`, `order_up_to_level`, `moq_used` (nullable). Baris sebelum v3.3 (NULL)
   → proyeksi pakai `order_up_to`, S = 2·ROP − SS − B (rumus lama), MOQ 0.
6. EOQ dihitung **sebelum** `compute_reorder` di `generate_for_run` (dulu sesudah).
7. UI: satu kolom "Qty pesan" + label kebijakan; EOQ jadi kolom info; rumus ROP di bawah angka.
   Export xlsx reorder: 2 kolom baru **di akhir** (kolom lama tidak bergeser).

**Dampak (disadari):** angka **Proyeksi Stok berubah untuk semua setting** (level SS + B → ROP;
n × EOQ → sesuai kebijakan) — memang tujuan penyatuan. Angka tabel Reorder tidak berubah dengan
setting default. Migration `b5c6d7e8f9a0` (additive).

**Masih terbuka (⛔ docx):** rumus ROP final; S = ROP + μ·L (= 2·μ·L + SS + B) tidak lazim — perlu
konfirmasi; asumsi pesanan tiba dalam periode yang sama (lead time < 1 bulan) masuk batasan penelitian.

### Fase 11.10 — Definisi metrik dikunci + istilah docx

1. Definisi tidak berubah, dikunci dengan test & docstring (`inventory_metrics_service.py`):
   fulfilment rate (β) = 1 − Σ kekurangan ÷ Σ demand (qty); stock out rate = periode kekurangan ÷
   jumlah periode (periode, **bukan** qty); service level (α) = 1 − stock out rate. Scope produk &
   material memakai definisi identik.
2. MAPE memakai |A − F| (docx menulis tanpa absolut — dikoreksi di docx oleh penulis). Test baru:
   A=[100,100], F=[90,110] → MAPE 10 %, bukan 0 %.
3. Label UI "Fill Rate" → **"Fulfilment Rate (β)"**, "Service Level" → **"Service Level (α)"**,
   "Stock Out" → "Stock Out Rate". Field API tetap `fill_rate` (tidak breaking). PDF export:
   "Fulfilment" (ASCII — font core PDF tanpa β).
4. White Box Excel 7 Nov menulis "Service level (%) / Fulfillment rate" sebagai satu metrik —
   **keputusan user (7 Nov): tampilkan keduanya** (α & β terpisah); penulis memilih yang dikutip. Bila thesis ternyata memakai stock out rate berbasis qty → tambah opsi di Pengaturan Forecast,
   **jangan** ganti definisi diam-diam.

### Fase 11.11 — Seed & golden test data thesis

1. Data riil dipindah ke **`app/scripts/thesis_data.py`** (konstanta murni, sumber tunggal untuk
   seed & golden test). Data 2024 seed lama sudah identik dengan Excel 7 Nov; **2025 kini riil**
   (dulu sintetis 2024 × 1,12) — juga di profil demo (2023 & H1 2026 tetap sintetis).
2. `python -m app.scripts.seed_demo_data --profile thesis`: hanya 2024–2025 riil (24 periode),
   material Cap ×6 / Bottle White / Preform White (lead time 7 hari), BOM level 1 (Cap warna +
   Bottle) & level 2 (Bottle → Preform), kapasitas Preform 346 pallet × 1 CTN × 16.056 =
   5.555.376 pcs, template biaya penyimpanan (6 elemen Excel, Rp 210.804.626/tahun) **tidak aktif**.
3. **Keputusan user (7 Nov):** "Yoghurt SB" ambigu → **KBYST 200 & KBYSR 200 sama-sama Cap Red**
   (+ Bottle White) — 7 SKU, 14 baris BOM, Cap Red material bersama. Lead time Bottle = 7 hari
   (= Preform, asumsi assistant).
4. **Keputusan user (7 Nov):** kapasitas Cap (Excel: satu angka group 12.825.000 pcs untuk 6 warna,
   sistem per material) **tidak di-seed** sampai ada angka per warna — tidak ada angka karangan.
   Belum ada di Excel (⛔): harga material/jual, MOQ, S, i (%), stok awal, kedatangan, pemakaian aktual.
5. Golden test `tests/integration/test_thesis_golden.py`: 4 assertion berbasis sel Excel jalan,
   7 di-skip (⛔) menunggu lembar hitung manual `docs/thesis_golden.xlsx`.

**Temuan Excel 7 Nov:** Juni 2025 = 0 untuk 6 dari 7 SKU (keputusan user: dipakai apa adanya, dianggap tidak produksi); `#REF!` tabel gap
2025 masih ada; Excel tidak memuat rak, fasilitas gudang, atau perawatan forklift (forklift masuk
sebagai depresiasi 15 tahun).

### Fase 11.14 — UI Override Planner (7 Nov 2026)

**Temuan.** Komponen override (Fase 6) tidak pernah dipasang di halaman; response reorder &
forecast tidak membawa `id`; override hanya tercatat, tidak dipakai di mana pun; dan generate
ulang reorder menghapus rekomendasi (id baru) sehingga riwayat lama hilang dari UI.

**Keputusan user (7 Nov):**
1. Qty override **ditampilkan + dipakai di proyeksi** (bukan sekadar dicatat).
2. Riwayat dikaitkan ke **(run, material)**, bukan versi/soft-delete rekomendasi.
3. Override hasil forecast via UI **ditunda**.

**Keputusan teknis (assistant):** kolom `overrides.run_id/material_id` (migration `c6d7e8f9a0b1`,
additive + backfill); qty berlaku = override terbaru yang angka ≥ 0; Proyeksi Stok `proposed`
memakai qty override sebagai pesanan **periode pertama** (keputusan "pesan sekarang"; boleh
memesan walau stok > ROP, 0 = tidak pesan), periode berikutnya kebijakan sistem; baseline tidak
kena override; TIC tetap berbasis EOQ (shortage cost & metrik ikut berubah lewat proyeksi). Proyeksi
memakai override setelah "Jalankan perencanaan" diulang. Override yang dibuat sebelum generate
ulang tetap berlaku (keputusan planner bertahan meski angka sistem berubah).

**Tetap terbuka:** `replace_for_run` masih menghapus baris rekomendasi lama (AGENTS §6) — riwayat
aman via konteks, tapi snapshot rekomendasi lama hanya tersisa di `previous_value` override.

### Fase 11.15 — Tanpa Metode Pemenang: Planner Memilih Metode per Produk (10 Nov 2026)

**Permintaan user (7–10 Nov).** "Metrik penentu metode pemenang" di Pengaturan Forecast harus
checkbox, bukan radio, dan **semua metrik tampil tanpa penilaian** — setiap metode dipakai
untuk analisa lain, jadi sistem **tidak lagi memilih pemenang**. Ini membalik AGENTS.md §1/§5
langkah 5–6 (Comparative Selection memilih metrik terbaik); konflik sudah dilaporkan ke user
dan user memilih opsi "hapus pemenang sepenuhnya".

**Keputusan user:**
1. Mode otomatis **tidak memilih metode**. Semua metode aktif dijalankan & ditampilkan berdampingan.
2. Sebelum planner memilih metode untuk suatu produk, produk itu **dilewati** di Reorder / Proyeksi
   Stok / Cost / Validasi Gudang / Metrik Inventori (status "Metode belum dipilih"). Tersedia
   aksi "pakai metode X untuk semua produk" di hasil forecast.
3. Kolom peringkat (`rank_mad`/`rank_mfe`/`rank_mape`) **dihapus** — hanya nilai metrik.

**Keputusan teknis (assistant):**
- `forecast_settings.ranking_metric` (satu nilai) → `display_metrics` (array ⊂ `mad`, `mfe`, `mse`,
  `mape`; default keempatnya, minimal satu): **hanya** mengatur kolom metrik yang tampil di hasil.
  MFE ditampilkan bertanda (arah bias), bukan |MFE|, karena tidak dipakai mengurutkan.
- Mode otomatis menyimpan **deret forecast + penjelasan tiap kandidat** di `candidates_evaluated`
  (sebelumnya hanya metrik). `forecast_results.method_used`/`forecast_data` NULL sampai dipilih.
- Pilihan planner = **override append-only** (`overrides`, `target_type = forecast_result`,
  `new_value = {"method_used": ...}`, alasan wajib) — pola sama dengan qty override Fase 11.14,
  audit trail otomatis. Metode yang berlaku = override terbaru yang metodenya ada di kandidat;
  tanpa override → `method_used` hasil (mode manual / run lama sebelum 11.15). Metode di luar
  kandidat → `UNSUPPORTED_FORECAST_METHOD`.
- Konsumen hilir (reorder, proyeksi stok, cost, gudang, metrik inventori, export) membaca hasil lewat
  adapter `SelectedForecastReader` — tidak ada service hilir yang menafsirkan pilihan sendiri.
- Mode manual (metode dipilih sebelum generate) tetap ada; metode itu otomatis berlaku.
- `forecast_runs.ranking_metric` tetap (riwayat run lama), run baru NULL.
- Run lama (sebelum 11.15) tetap memakai `method_used` pemenangnya; ganti metode di run lama
  tidak bisa karena deret forecast kandidat tidak tersimpan.

### Fase 11.16 — Satu Harga Produk (10 Nov 2026)

**Permintaan user.** Master produk tidak perlu HPP. Cukup **satu harga = "Harga produk"**.

**Temuan sebelum diubah.** `products.cost_price` (HPP, Fase 10 Q2) tidak dipakai di perhitungan
mana pun (forecast, EOQ/reorder, TIC, purchase cost, shortage cost). Satu-satunya pemakaiannya
adalah pembanding di ringkasan biaya BOM (`BomCostSummary`). Shortage cost sudah memakai
`selling_price`.

**Keputusan teknis (assistant, bisa dikoreksi):**
- Kolom yang dipertahankan = `selling_price` (nama API/DB tidak diganti). Supaya klien, CSV, dan
  shortage cost yang sudah ada tidak berubah. Label UI menjadi **"Harga produk"**.
- `products.cost_price` di-drop (migration `e8f9a0b1c2d3`). Nilai HPP **tidak** disalin ke
  `selling_price` karena maknanya beda dan akan mengubah shortage cost diam-diam. Downgrade
  menambah kolom kembali sebagai NULL.
- Backward-compat: `cost_price` di payload API atau kolom CSV lama **diabaikan**, tidak ditolak.
- Ringkasan biaya BOM: "Harga produk − biaya material" menggantikan "HPP − biaya material".
- Mengubah Q2 Fase 10 (§"Konsolidasi Master Data"): produk sekarang hanya punya `selling_price`.

### Grup Material, Level BOM & Kapasitas Gudang per Grup (19 Nov 2026)

**Permintaan user.** (1) Master Material diberi grouping; (2) tabel BOM diberi kolom level BOM
dan input lebih dari satu material sekaligus; (3) kapasitas gudang memakai grup material,
bukan per item material.

**Keputusan teknis (assistant, bisa dikoreksi):**
- **Grup = `materials.category` yang sudah ada**, tidak membuat kolom/tabel baru. Kolom itu
  sudah diisi seed thesis (`cap`/`bottle`/`preform`) tapi tidak tampil di UI. Label UI
  "Grup material", pencocokan tanpa beda besar/kecil huruf (`material_group_key`). Tidak ada
  tabel master grup; form material memberi saran (datalist) dari grup yang sudah ada.
- **Kapasitas gudang material**: `warehouse_config.item_type = 'material_group'` +
  `material_group`, menggantikan `material` (Fase 11.6, Keputusan #1). API tidak lagi menerima
  `item_type = 'material'` (422). Migration `f9a0b1c2d3e4` mengonversi config per-material ke
  grup = category material itu (category kosong → diisi kode material; satu grup punya >1
  config → yang paling awal dipakai). Semua material satu grup wajib ber-unit sama.
- **Proyeksi stok**: pesanan/EOQ tetap per material; utilisasi & flag kapasitas per periode =
  Σ stok anggota grup **yang diproyeksikan di run itu** ÷ kapasitas grup — setiap material di
  grup menampilkan angka grup yang sama. Material grup yang tidak ada di BOM run tidak ikut
  dijumlahkan (stoknya tidak diproyeksikan).
- **Seed thesis**: kapasitas Cap (171 pallet × 25 CTN × 3.000 pcs = 12.825.000 pcs) kini
  di-seed sebagai grup `cap`. Ini mengubah keputusan 7 Nov 2026 ("tidak di-seed sampai ada
  angka per warna") karena blokernya — sistem hanya bisa per material — sudah hilang.
- **Level BOM**: `boms` = level 1 (response `level`), level 2+ dari `material_components`
  (endpoint baru `GET /material-components`); tabel diratakan di frontend (`flattenBomLevels`).
  Ubah/hapus hanya untuk baris level 1; komponen tetap dikelola di "Struktur BOM multi-level".
- **Input banyak material**: `POST /boms/bulk` — semua referensi divalidasi dulu (satu material
  tak dikenal → tidak ada yang tersimpan), material ganda dalam satu payload → 422. Mode ubah
  tetap satu baris.
- **Unit anggota berubah setelah kapasitas grup dibuat**: proyeksi stok tidak menjumlahkan grup itu
  (utilisasi "—", bukan angka campur unit), dan tabel Kapasitas Gudang menampilkan peringatan.
  Mengganti nama grup di master material juga melepas material dari config lama (tabel gudang
  menampilkan "Belum ada material di grup ini").
- **Dampak ke template biaya**: `total_capacity_dus` = Σ kapasitas seluruh baris gudang, sehingga
  ikut berubah bila config grup berbeda dari config per material lama (seed thesis: 346 → 4.621
  CTN karena Cap kini di-seed). `suggested_holding_cost` hanya referensi — EOQ tetap memakai
  `holding_cost` template, jadi hasil EOQ/TIC tidak berubah.

### Window Moving Average ke Master Data Pengaturan Forecast (19 Nov 2026)

**Permintaan user.** Window Moving Average dipindah dari env ke master data Pengaturan Forecast
(seperti α ES), supaya bisa diubah tanpa redeploy.

**Keputusan teknis (assistant, bisa dikoreksi):**
- Kolom `forecast_settings.ma_window` SMALLINT NOT NULL default 3, CHECK 1–12 (migration
  `a0b1c2d3e4f5`). Default 3 = nilai env di semua contoh env repo. Batas 12 = satu tahun data
  bulanan (= `BACKTEST_MIN_PERIODS` default); input pecahan/teks ditolak 422, tidak dibulatkan.
- Engine membaca `options.ma_window` (`EngineOptions`), pola sama dengan `es_alpha_grid`. Window
  yang dipakai dicatat di `hyperparameters.window` tiap kandidat → run lama tetap bisa diaudit.
- Env `MOVING_AVERAGE_WINDOW` dihapus dari `config.py` & contoh env; bila masih ada di `.env`
  VPS, **diabaikan** (`extra="ignore"`). Konsekuensi: bila VPS pernah memakai nilai ≠ 3, run
  berikutnya memakai 3 sampai admin mengisinya di UI (preseden: `SERVICE_LEVEL_PCT`, Fase 11.4).
- RBAC tidak diubah: seperti seluruh Pengaturan Forecast (termasuk α ES), simpan = role `admin`;
  role `ppic`/`viewer` hanya baca.


### Loop Validasi Kapasitas Gudang → Adjust SS & Buffer (19 Nov 2026) — ✅ diimplementasi (Fase 11.17)

**Permintaan user.** Setelah proyeksi stok (tahap 3), stok tidak boleh melebihi kapasitas gudang.
Bila melebihi, nilai tahap 2 (MRP & titik pesan) disesuaikan lalu tahap 2→3 diulang. Yang boleh
di-adjust: SS, Buffer, ROP, EOQ — **fase ini fokus SS & Buffer**; ROP & EOQ dianalisis dulu.

**Flowchart (disetujui user):**

```mermaid
flowchart TD
    A[1. Forecast produk] --> B[2. MRP: forecast × BOM → SS, Buffer, ROP, EOQ]
    B --> C[3. Proyeksi stok per periode]
    C --> D{Σ stok akhir grup ≤ kapasitas grup di SEMUA periode?}
    D -- Ya --> E[4. Evaluasi + biaya]
    D -- Tidak --> F{Masih bisa diturunkan? SS/Buffer > 0, iterasi < maks}
    F -- Ya --> G[Usulkan adjust SS & Buffer grup yang overload; planner terima / custom]
    G --> B
    F -- Tidak --> H[INFEASIBLE + penyebab: stok awal / kedatangan / MOQ / cycle stock]
    H --> E
```

**Dasar analisis.** Dengan kebijakan `order_up_to` dan pesanan tiba di periode yang sama, stok
akhir periode yang memesan ≈ S = ROP + μL = 2μL + SS + B. Menurunkan SS/B sebesar Δ menurunkan
puncak stok material itu tepat Δ, sehingga kelebihan per grup bisa dihitung langsung
(Σ(2μL + SS + B) vs kapasitas), bukan coba-coba. Overload yang berasal dari stok awal ERP,
kedatangan terjadwal, MOQ, atau cycle stock (2μL) **tidak** bisa diselesaikan lewat SS/Buffer →
dilaporkan sebagai infeasible beserta penyebabnya.

**Keputusan user:**
1. **Urutan adjust: turunkan service level dulu**, baru Buffer. Alasan: SS menutup ketidakpastian
   (probabilistik), Buffer menutup waste yang sistematis; penurunan service level mudah
   dijelaskan di thesis.
2. **Sistem mengusulkan angka adjust**, planner bisa menerima usulan **atau mengisi angka custom**
   (SS/Buffer per material) yang berbeda dari usulan sistem.
3. **Adjust disimpan per run** (pola sama dengan override), **tidak** menimpa
   `materials.manual_safety_stock` / master data.
4. **Skenario baseline (planning perusahaan) tidak di-adjust** — perbandingan TIC tetap simetris
   terhadap kondisi perusahaan apa adanya.
5. **Transparansi**: tampilkan service level efektif setelah adjust,
   z' = SS' ÷ (σ_d·√L) → α' = Φ(z'), agar planner melihat konsekuensinya.

**Analisis ROP & EOQ (belum diimplementasi):**
- **ROP tidak di-adjust langsung.** ROP = μL + SS (+B); μL adalah pemakaian selama lead time
  (fakta, bukan pilihan). Menurunkan ROP tanpa SS/B = diam-diam menganggap lead time lebih
  pendek → stockout. ROP dihitung ulang otomatis dari SS/B hasil adjust.
- **EOQ bisa di-adjust** dan relevan untuk kebijakan `eoq` (puncak stok ≈ ROP + EOQ) atau saat
  SS/B sudah 0 tapi masih overload. Model: **EOQ berkendala kapasitas (Hadley–Whitin,
  Lagrange)** — Q'ᵢ = √(2AᵢS ÷ (iCᵢ + 2λ)), λ ≥ 0 dicari dengan bisection sampai
  Σ(ROPᵢ + Q'ᵢ) ≤ kapasitas grup (λ = 0 → EOQ asli sudah muat). Satu material:
  Q' = min(EOQ, kapasitas − ROP). EOQ dinamis: batasi kandidat n ke yang puncak stoknya muat,
  pilih TC minimum. Biaya naik landai: TC(Q)/TC(Q*) = ½(Q/Q* + Q*/Q) → Q −20% ≈ +2,5%,
  Q −50% ≈ +25%; kenaikannya terlihat di TIC tahap 4.

**Keputusan teknis turunan (assistant, bisa dikoreksi):**
- Penurunan service level berlaku **per grup yang overload** (bukan mengubah Pengaturan Forecast
  global), bertahap dari target aktif turun ke anak tangga 99 → 98 → 97 → 95 → 92,5 → 90 %.
  **Batas bawah 90%**; di bawah itu sistem berhenti menurunkan SS dan beralih ke Buffer.
- Buffer dipotong **proporsional** terhadap Buffer tiap material dalam grup, sampai kelebihan
  tertutup atau Buffer = 0.
- Maksimal **10** iterasi tahap 2→3 (`MAX_ITERATIONS`); lewat itu → status infeasible. *Dikoreksi saat
  implementasi dari 5*: turun 99 → 90 % saja sudah 5 anak tangga, sehingga batas 5 membuat
  pemotongan Buffer tidak pernah sempat dijalankan.
- Material dengan **SS manual** (`materials.manual_safety_stock`) tidak diturunkan lewat service
  level (SS-nya bukan fungsi Z) — grup yang hanya berisi SS manual langsung ke tahap potong Buffer.
  Planner tetap bisa mengisi SS custom untuk material itu.
- Adjust disimpan sebagai qty **absolut** SS & Buffer (bukan hanya service level), supaya angka
  yang diterima planner = angka yang dipakai; `service_level_pct` disimpan sebagai informasi.
- Usulan selalu dihitung dari **nilai sistem** (adjust tersimpan diabaikan dalam simulasi), jadi
  usulan tidak "menumpuk" di atas adjust custom sebelumnya.
- Pipeline `/plan` hanya menghitung usulan bila ada periode overload (simulasi mengulang tahap
  2→3 beberapa kali — tidak dibayar saat gudang muat).
- Angka custom planner menimpa usulan untuk material itu, dicatat siapa/kapan/alasan (audit
  trail seperti override). Setelah disimpan, tahap 2→4 dijalankan ulang; bila masih overload,
  flag tetap tampil (keputusan #17: kapasitas = flag, bukan error).
- **Titik cek kapasitas = stok akhir periode** (rumus thesis) — **dikonfirmasi user 19 Nov 2026**.
  Puncak fisik dalam periode (stok awal + kedatangan + pesanan sebelum dipakai) tidak dicek.

---

## Rekonsiliasi v3.4 — Modul Variabel Eksternal (20 Nov 2026)

Acuan: `docs/Change Request v3.4.md` (19 Nov 2026), `Simulasi Thesis (2).xlsx` sheet
"Pengumpulan Data" tabel *Variabel Peramalan* (kolom S–AV).

**Masalah.** Data Excel bertanggal 24 (`2024-01-24`) sedangkan demand tanggal 1 → `usable_exog`
mencocokkan periode persis, semua variabel di-drop diam-diam; alasan drop tidak terlihat di UI.

**Keputusan (assistant, dicatat agar bisa dikoreksi):**
1. **Normalisasi periode ke tanggal 1** untuk demand & exog (`normalize_period`, sumber tunggal).
   Hanya bulanan — demand tidak punya `period_basis`. Tidak diam-diam: upload demand menambah
   peringatan (baris digeser, produk-bulan bertanggal ganda). Data lama: script
   `app.scripts.normalize_demand_periods` (laporan / `--apply`, baris bentrok tidak disentuh) —
   bukan migrasi Alembic, karena histori append-only dan bentrok butuh keputusan manusia.
   DB lokal 20 Nov: 0 baris demand bukan tgl 1; VPS belum dicek.
2. **Duplikat setelah normalisasi** (exog): tanggal sama → baris terakhir menang; tanggal berbeda
   di bulan sama → **error**. *Dikoreksi dari CR awal ("baris terakhir menang")* setelah
   `variable peramalan.xlsx` menunjukkan sel `d-mmm` berisi "Jan-24" tersimpan 24-Jan-2026,
   sehingga 3 tahun melebur jadi satu. Demand tidak di-dedupe (perilaku lama).
3. **Alasan drop** (`missing_history` | `missing_horizon` | `constant`). Variabel konstan di
   histori kini di-drop — *perubahan perilaku*: dulu ikut jadi fitur (tidak pernah di-split tree).
   `exog_dropped` lama (`list`) tidak dimigrasi; frontend menerima dua format.
4. **Default horizon form forecast 30 → 12** & label "Horizon (hari)" → "Horizon (bulan)" (sisa
   v2.0; engine melangkah per periode bulanan). `forecast_runs.horizon_unit` tetap `days` (legacy).
5. **Parser angka toleran** (`parse_decimal_id`): `Rp` → ribuan; ≥ 2 grup berkoma → ribuan;
   satu grup tanpa `Rp` (`9,900`) tetap koma desimal (aturan Indonesia, ambigu — didokumentasikan).
6. **Import all-or-nothing tetap**, tetapi semua error dikumpulkan; dry-run untuk daftar lengkap.
7. **Template import** dibangkitkan backend (`.xlsx`, terisi nilai global yang ada), bukan statis di
   frontend — periode bergantung demand & horizon. Import langsung dari sheet asli di luar scope
   (header label, tabel di S–AV); alias header tidak dibuat.
8. **Seed thesis** memakai **usulan jawaban CR §5 (menunggu konfirmasi penulis)**: 23 variabel global,
   8 aktif (satu wakil per grup; promo/diskon/hari promo redundan dengan `harga_efektif`,
   |r| ≥ 0,94); seleksi berbasis aturan, bukan korelasi dengan demand (hindari leakage seleksi
   fitur). Horizon 2026 dua skenario (`--exog-scenario asumsi|realisasi`); variabel kompetitor
   diperlakukan **tidak** known-in-advance. Kolom AM "Permintaan" = Σ planning 7 SKU (cocok 12/12
   bulan 2024), tidak di-seed.
9. Forward-fill variabel jarang (CR §4.6) **dibatalkan** — tidak menyelesaikan drop (horizon tetap
   kosong). `is_derived_from_demand` (CR §4.5) tidak dibuat; cukup tidak di-seed.
10. Peringatan "kode kategori?" (CR §4.4) hanya untuk bilangan bulat tepat 1..k, 3 ≤ k ≤ 5,
    non-blocking — `curah_hujan` ordinal bulat 1–4 ikut diperingatkan dan boleh diabaikan.
11. **Variabel thesis aktif 8 → 16 (keputusan penulis 20 Nov 2026)**: seluruh kategori *Perilaku
    Konsumen* & *Ekonomi* ikut aktif, termasuk Permintaan (AM), Perubahan permintaan (AP), Ep (AQ);
    sel error/kosong = 0 (`zero_fill`) karena data memang tidak tersedia; hasil ditampilkan apa
    adanya. ⚠️ Assistant sudah memperingatkan leakage sebelum diaktifkan: AM = Σ planning bulan yang
    sama, korelasi 1,00 dengan Σ actual 7 SKU, dan planning baru ada setelah forecast dibuat. Dampak
    terukur (7 SKU): importance `permintaan` 38–42%, MAD RF 88.904 → 66.658, XGB 111.473 → 83.230.
    Peringatan disimpan di deskripsi variabel. Seed tidak mengubah status aktif variabel yang sudah
    ada di DB — di DB lama aktifkan lewat UI.

---

## Kedatangan Material = Hasil Hitungan ROP (20 Nov 2026)

**Konteks:** sejak Fase 11.5 (REVISI_V2 §3.3) estimasi kedatangan material diinput manual / upload
Excel (`material_receipts`) di tab Kedatangan halaman /inventory, lalu ikut masuk proyeksi stok
sebagai `receipt_qty` — terpisah dari `order_qty` (pesanan hasil ROP, diasumsikan tiba di periode
yang sama). User ingin kedatangan dihitung sistem, bukan diupload.

**Keputusan user (20 Nov 2026):**
1. **Input kedatangan manual / upload dihapus total** — service, repository, schema, endpoint
   `/material-receipts*`, tab & komponen frontend. *Menyimpang dari REVISI_V2 §3.3* ("estimasi
   kedatangan = input manual / upload Excel"); PO yang sudah terbit di ERP tidak lagi dimodelkan.
2. **Kedatangan = pesanan hasil ROP, tiba di periode yang sama** (asumsi thesis lead time < 1 periode,
   tidak digeser sesuai lead time). Rumus proyeksi: `pre = opening − usage`;
   `kedatangan = OrderPolicy.order_qty(pre)` (sumber tunggal `reorder_service`, Fase 11.9);
   `ending = max(0, pre + kedatangan)`. Kolom yang menyimpan kedatangan tetap `order_qty`.
3. **Tabel `material_receipts` tidak di-drop** — dibiarkan (data lama tidak hilang). Model ORM tetap
   ada agar autogenerate Alembic tidak mengusulkan drop; tidak dibaca/ditulis aplikasi.
4. **`stock_projections.receipt_qty` dibiarkan NULL** — migration menjadikannya nullable (tanpa
   server default); proyeksi baru menulis NULL. Baris lama tetap 0 sampai proyeksi run dihitung ulang.
   Field tetap ada di response API (`null`) agar kontrak tidak putus — deprecated.
5. **Tampilan kedatangan = halaman baru read-only** `/material-arrivals` (pilih run): baris proyeksi
   skenario `proposed` dengan `order_qty > 0`, beserta ROP dari rekomendasi reorder run yang sama.
   Tidak ada endpoint backend baru (dibaca dari `GET .../stock-projection` & `GET .../reorder`).

**Konsekuensi (disadari):**
- Penyebab infeasible `receipts` (loop kapasitas Fase 11.17) dihapus — tinggal `opening_stock` |
  `moq` | `cycle_stock`.
- Error code `MATERIAL_RECEIPT_NOT_FOUND` tidak lagi dipakai (dibiarkan terdaftar, deprecated).
- Hasil golden thesis tidak berubah (seed thesis tidak punya data kedatangan manual).

---

## Keselarasan FE↔BE & Matriks Role — CR v3.5 (20 Nov 2026)

**Konteks:** audit FE↔BE (commit `8c6a370`) menemukan: error validasi/500 keluar dari envelope
(`{"detail": ...}` / teks polos) sehingga FE crash saat membaca `res.error.message`; 5 halaman tidak
diproteksi middleware; RBAC tidak konsisten (`upload`, `forecast run`, `override`, `plan`, `capacity`
terbuka untuk semua role, `require_role` tersebar); dan setiap service membatasi baca run ke pemiliknya
sehingga Purchasing tidak pernah melihat reorder buatan PPIC (bertentangan dengan user story #5).
Dokumen lengkap: `docs/Change Request v3.5.md`.

**Keputusan user (20 Nov 2026):**
1. Import nilai variabel eksternal (+ dry-run) → **Admin + PPIC**; definisi tetap Admin.
2. **Viewer boleh export** (semua `GET` terbuka untuk semua role, termasuk export & template).
3. **Visibilitas run Opsi A untuk MVP** — semua run terlihat semua role (single-tenant). Opsi B (run
   "Final/Disetujui") dicatat post-MVP (`ARCHITECTURE.md` §5.1).
4. **Admin = superset PPIC.**

**Implementasi & pilihan teknis:**
- Validasi Pydantic tetap **422** (`VALIDATION_ERROR`) — bawaan FastAPI yang sudah diandalkan ±25 test sejak
  v3.0 — meski tabel status AGENTS §4 menyebut 400 untuk "input validation error"; 400 tetap untuk validasi
  isi file (`UPLOAD_INVALID_FORMAT`). Error code baru `VALIDATION_ERROR`, `INTERNAL_ERROR`, `HTTP_<status>`
  didaftarkan di AGENTS §4 & ARCHITECTURE §5.
- `require_permission` diletakkan di `app/api/deps.py` (di samping `require_role`), sedangkan peta
  `PERMISSIONS` di `app/utils/permissions.py` — menyimpang sedikit dari snippet CR (keduanya di utils)
  supaya `utils` tidak mengimpor layer `api`.
- Sinkronisasi peta BE↔FE: test backend mem-parse `frontend/src/lib/permissions.ts` (CI meng-checkout
  seluruh repo; di-skip bila frontend tidak ada, mis. image Docker backend-only) — tanpa endpoint baru.
- Kelengkapan RBAC dicek dari `app.openapi()` (bukan introspeksi `app.routes`, yang di FastAPI 0.139 berisi
  `_IncludedRouter` lazy): setiap operasi non-GET harus terdaftar di matriks test.
- Upload session tetap per user (riwayat upload sendiri) — di luar cakupan Opsi A yang hanya mengatur run.
- Repository: `list_runs_for_user`/`get_latest_run_for_user` diganti `list_runs()` (outer join `users` →
  `created_by` = nama, fallback email) dan `get_latest_run()`.
- Dashboard `latest_run.n_materials` → `n_products` (breaking kecil, satu-satunya konsumen FE ikut diubah).

**Konsekuensi (disadari):**
- Purchasing/Viewer tidak lagi bisa upload demand, menjalankan forecast, memilih metode, override, generate
  reorder/plan/proyeksi, atau adjust kapasitas (sebelumnya terbuka) — sesuai FR-8.2.
- PPIC tidak bisa membuat/menghapus definisi variabel eksternal, hanya mengimpor nilainya.
- Siapa pun bisa membaca/export run siapa pun — wajar untuk single-tenant; Opsi B bila butuh "rencana resmi".
- **Tambahan — `materials.dimension` deprecated (§5.5, keputusan user 20 Nov 2026):** audit menunjukkan field
  ini tidak dibaca perhitungan mana pun (forecast, reorder/EOQ, biaya, kapasitas, proyeksi) dan tidak ada di FE.
  Dipilih *deprecate tanpa drop* (bukan tampilkan di form, bukan drop kolom): schema `MaterialCreate/Update`
  memakai `Field(deprecated=…)` sehingga OpenAPI menandainya, tetapi API & import CSV tetap menerimanya dan
  `GET /materials` tetap mengembalikannya. Menyempurnakan catatan §"Kapasitas Gudang per Produk" yang dulu
  sengaja membiarkan kolom ini. Drop kolom (migration + seed + test) baru dilakukan bila ada keputusan baru.
- **Tambahan — import master data = endpoint internal (§5.1, keputusan user 20 Nov 2026):** `POST /products/import`,
  `/materials/import`, `/boms/import` tidak diberi UI; ditandai internal (seed/migrasi data awal lewat API) dengan tag
  OpenAPI `internal` + `x-internal: true`. Endpoint tidak disembunyikan dari schema supaya test kelengkapan RBAC
  (`test_rbac.py`) tetap mencakupnya; RBAC tetap `master.write`. Input harian master data lewat form CRUD.



## UI/UX Modernisasi & Kelengkapan Informasi — CR v3.6 (21 Nov 2026)

Sumber: `docs/Change Request v3.6.md`. Keputusan §9 dijalankan dengan **usulan default** CR (status CR masih Draft — menunggu konfirmasi Budi):

| # | Keputusan | Diterapkan |
|---|---|---|
| 1 | Route `/forecast` (daftar) + `/forecast/runs/[id]` (detail) + wizard `/forecast/new` | Ya. Placeholder kosong `forecast/[id]/` dihapus. |
| 2 | "Hitung reorder" & "Cek kapasitas" keluar dari alur utama | Ya. Reorder parsial di menu "⋯ Hitung ulang sebagian". **Koreksi CR:** pipeline perencanaan ternyata *tidak* mencakup validasi kapasitas gudang produk jadi — penggantinya: langkah 4 memuat otomatis `GET /forecast/runs/{id}/warehouse-validation` (GET yang sudah ada, idempoten), bukan tombol. |
| 3 | MASE wajib di perbandingan metode | Ya — `display_metrics` enum + `"mase"` (paling depan, default aktif); FE `metricColumns()` selalu menyertakan MASE; checkbox di Pengaturan Forecast terkunci. Baris tersimpan lama tanpa `mase` tetap valid. |
| 4 | Indikator MASE < 1 bukan "peringkat" | Ya — badge absolut per metode ("lebih baik / tidak lebih baik dari naive"), urutan kandidat tetap dari backend (Fase 11.15 utuh). |
| 5 | Histori aktual di result | Ya — `ForecastResult.history` (≤24 periode terakhir) **disimpan sebagai snapshot saat run** di `forecast_results.metrics` JSONB (tanpa migrasi), bersama `status_reason`. Run sebelum v3.6 → `[]`/`null`. |
| 6 | Warna brand | **Belum** — menunggu input Budi (§8.1 tidak dikerjakan). |

**Metrik pengujian peramalan — DIPUTUSKAN user 21 Nov 2026: hanya MAD, MFE, MAPE yang ditampilkan.** Ini menggantikan keputusan CR v3.6 §2 / §9 #3–#4 (MASE wajib tampil) dan kembali dekat ke Rekonsiliasi v3.0 Keputusan Terbuka #3 (metrik thesis), minus MSE. Hari yang sama sempat ada keputusan "hapus MAPE" yang langsung dibatalkan — tidak ada sisa perubahannya.
- **Tampilan saja:** `display_metrics` enum = `mad, mfe, mape` (default semua). PUT berisi `mse`/`mase` → 422; baris tersimpan lama yang memuatnya disaring `effective_display_metrics` (kosong → default). FE: kolom tabel ringkasan produk = MAD, MFE, MAPE; perbandingan metode sesuai checkbox; badge MASE "naive" & checkbox MASE terkunci dihapus.
- **Tetap dihitung & disimpan:** `mse`, `mase` (kolom `forecast_results`, `candidates_evaluated[]`, field API, `avg_mase` dashboard, kolom `mase` di export Excel) — data tidak dibuang, test golden thesis tetap valid.
- **Tile akurasi dashboard:** dari rata-rata MAD, MFE, MAPE run terakhir, tampil yang error-nya paling kecil (MFE dibandingkan |nilai|, bias terdekat 0) beserta namanya; dua lainnya di hint. Dashboard menambah `latest_run.avg_mad` & `avg_mfe` (additive). Catatan: satuannya berbeda (MAD & MFE dalam unit produk, MAPE dalam %), jadi "terkecil" adalah perbandingan angka apa adanya sesuai permintaan user, bukan perbandingan setara.
- Ranking antar metode tetap tidak ada (Fase 11.15).

Keputusan turunan:
- **Stepper** (`lib/runSteps.ts`) diturunkan dari data run + ada/tidaknya proyeksi stok. Perencanaan terkunci hanya bila *belum ada satu pun* produk dengan metode berlaku; bila sebagian pending, perencanaan tetap boleh (produk pending dilewati — perilaku Fase 11.15) dan langkah 2 ditandai "perlu tindakan".
- **Daftar run counts** dihitung lewat `ForecastSelectionService` per run (N+1 query, limit default 50) — cukup untuk skala single-tenant; agregasi SQL bila daftar run membesar.
- **Dashboard** baseline TIC & savings lewat `CostService.get_cost_summary` (rumus tidak diduplikasi); bila gagal (mis. BOM tidak ada) field `null`, dashboard tetap jalan.
- **`GET /products/demand-coverage`** baru (baca, semua role) untuk kolom histori di pemilihan produk.
- §7.4 (penanda override di chart/qty) **tidak berlaku**: tidak ada override *nilai* forecast — override `forecast_result` = pemilihan metode, yang sudah tampil (sumber & alasan pilihan).
- §8.4 `StatTile.trend` tersedia sebagai prop, belum di-wire (BE belum mengirim delta run sebelumnya); sparkline tidak dibuat.


## User Management — CR v3.7 (21 Nov 2026)

**Konteks:** RBAC CR v3.5 hanya menegakkan izin (403 + tombol disembunyikan); role diatur lewat
`seed_dev_users` / insert manual (DEPLOYMENT.md). User minta halaman pengelolaan user (21 Nov 2026).

**Keputusan (default yang dipilih, dikonfirmasi saat review):**
- **Profil saja, password tetap di Supabase Auth.** `POST /users` hanya membuat baris `users` (email, nama,
  role, `is_verified=true`); admin membuat akun login di Supabase dengan email yang sama. Login dicocokkan
  lewat email (`AuthService`), jadi urutan pembuatan bebas. Membuat akun Supabase dari UI (Admin API +
  service role key) dicatat post-MVP.
- **Nonaktifkan, bukan hapus** — `forecast_runs`, `overrides`, dst. menyimpan FK `user_id`. Kolom baru
  `users.is_active` (default true, migration `d3e4f5a6b7c8`); login akun nonaktif → 403 `AUTH_ACCOUNT_INACTIVE`.
- **Izin `user.manage` = admin, termasuk GET** — daftar user berisi email pribadi; pengecualian dari aturan
  CR v3.5 "semua GET terbuka".
- **Anti-lockout:** admin tidak bisa mengubah role / menonaktifkan dirinya sendiri (`USER_SELF_LOCKOUT`, 422).
  Karena aktor selalu admin aktif, minimal satu admin selalu tersisa — tidak perlu cek "admin terakhir".
- **Email dinormalisasi lowercase**; `get_by_email` tidak peka huruf besar (profil lama hasil insert manual).
- Sidebar: `NavItem.permission` opsional; grup "Administrasi" hilang bila kosong. Middleware otomatis
  memproteksi `/users` (prefix dari navigasi).

**Konsekuensi (disadari):** role & status dibawa JWT, jadi perubahan berlaku saat login berikutnya — token
lama tetap berlaku hingga `JWT_EXPIRE_HOURS` (default 24 jam). Cek per request dicatat post-MVP.

### Template variabel eksternal = header saja (keputusan user 21 Nov 2026)
Menggantikan CR v3.4 §4.3 (template terisi baris periode demand + horizon dan nilai global tersimpan). User
menilai template terisi membingungkan ("banyak data, seharusnya kosong"); dipilih **kosong total**, bukan
"periode terisi, nilai kosong". `GET /external-variables/template` kini hanya berisi header `period`
[+ `product_code` bila ada variabel aktif per produk] + kode variabel aktif; sheet `petunjuk` memuat daftar
kode dan contoh format tanggal `YYYY-MM-DD`. Parameter `horizon` tetap diterima (kompatibilitas) tapi
diabaikan. Konsekuensi: planner mengetik tanggal sendiri — risiko 'Jan-24' terbaca 24-Jan tetap ditangkap
validasi import (error bentrok bulan yang sama) dan dijelaskan di petunjuk.

### Ubah nilai variabel eksternal dari dialog "Ubah" (21 Nov 2026)
Laporan user: tombol **Ubah** di `/external-variables` hanya membuka definisi (header), nilai per periode tidak
bisa diubah — satu-satunya jalan adalah import ulang file. Ditambah `PUT /external-variables/{id}/values`
(body `{values: [{period, value, product_id?}]}`, 1–5000 item) dengan aturan sama seperti import: periode
digeser ke awal bulan, flag 0/1, per produk wajib produk valid, global mengabaikan `product_id`,
all-or-nothing. RBAC `extvar.import` (admin & PPIC) — konsisten dengan import yang juga menimpa nilai;
hapus nilai tetap `extvar.define`. Dialog "Ubah" kini ber-tab **Definisi** (admin) | **Nilai per periode**
(admin & PPIC; edit sel, tambah periode baru, hanya baris berubah yang dikirim), lebih lebar (`max-w-2xl`)
dan isi bisa di-scroll (`max-h-[90vh]`) supaya form tidak terpotong. Konsekuensi: PPIC kini melihat tombol
Ubah (tab Definisi nonaktif).


## Validasi Import & Storage Best-effort (23 Nov 2026)

Audit import `/inventory` (stok ERP, pemakaian aktual) dan `/forecast` (demand) atas laporan user
`INTERNAL_ERROR` dan `STORAGE_UPLOAD_FAILED`.

### Storage best-effort untuk upload demand
`get_upload_service` dulu memanggil `build_s3_client()` di dependency → bila `S3_*` kosong (dev lokal)
**semua** endpoint `/uploads`, termasuk `GET` riwayat, gagal 503 sebelum file divalidasi. Kini
`optional_storage()` (dipakai upload & export): storage tak dikonfigurasi → arsip `raw.csv` dilewati,
`upload_sessions.file_url` NULL (migrasi `e4f5a6b7c8d9`), warning di session, data demand tetap tersimpan.
Storage yang **terkonfigurasi tapi gagal** tetap `STORAGE_UPLOAD_FAILED` — misconfig kredensial tidak
disembunyikan. Konsekuensi: di production tanpa `S3_*`, upload tetap jalan tanpa arsip; warning
"File asli tidak diarsipkan" adalah penandanya.

### Aturan baris import diseragamkan (all-or-nothing + nomor baris)
Importer demand dulu **membuang diam-diam** baris dengan period/actual tidak valid (upload "sukses",
`n_rows` menghitung baris yang tidak tersimpan), dan semua importer meloloskan nilai yang lalu crash di DB
(500). Kini demand, stok ERP, dan pemakaian sama-sama:
- baris rusak → seluruh file ditolak `UPLOAD_INVALID_FORMAT` dengan nomor baris; baris kosong total dilewati;
- angka: desimal titik/koma (`parse_decimal_id`), non-negatif, < 10^14 (`Numeric(18,4)`), `Infinity` ditolak;
- CSV berpemisah `;` (Excel Indonesia) dan BOM UTF-8 diterima; kode dibaca sebagai teks (`001` tetap `001`).
- tanggal: stok/pemakaian **wajib** `YYYY-MM-DD` atau sel tanggal Excel. Demand tetap toleran (CR v3.4:
  `Jan-24`, tanggal 24 → awal bulan + warning) **kecuali** `dd/mm/yyyy` numerik yang ambigu → ditolak
  (dulu `05/10/2025` diam-diam jadi Mei).

Pengecualian disengaja di demand: `actual` kosong tetap **dilewati** (perilaku lama) tapi kini dilaporkan
dengan nomor baris; produk + tanggal duplikat **diterima** (dijumlahkan saat forecast, bisa sah per
channel) tapi dilaporkan sebagai warning. `n_rows` = baris yang benar-benar tersimpan; minimal
`UPLOAD_MIN_ROWS` dihitung dari baris valid. Stok/pemakaian menolak duplikat (unique index).

### Template ↔ aturan
Template stok/pemakaian memakai kode material/produk/BOM asli dari master data (angka tetap fiktif,
ada peringatan) sehingga bisa langsung diunggah; template demand tidak lagi menjanjikan `.xlsx`
(endpoint demand CSV saja).


## Metode Terbaik Otomatis — membalik Fase 11.15 (23 Nov 2026)

**Permintaan user.** "Pada forecast/run tidak ada pilih metode, lakukan forecast dengan semua metode yang
ada kemudian sistem akan mengambil yang terbaik berdasarkan metode pengujian, dan berikan analisisnya kenapa
metode itu yang baik." Ini membalik keputusan Fase 11.15 (sistem tidak memilih pemenang) dan larangan
AGENTS.md #20. Permintaan eksplisit user = diskusi yang disyaratkan; dicatat di sini.

**Keputusan user:**
1. Halaman Forecast baru **tidak punya pemilih metode** — run selalu menjalankan seluruh metode aktif.
2. Sistem **memilih metode terbaik** berdasarkan pengujian peramalan dan **menjelaskan alasannya**.

**Keputusan teknis (assistant, bisa dikoreksi):**
- **Kriteria = metrik pengujian aktif** (`forecast_settings.display_metrics`, default MAD, MFE, MAPE). Tidak
  ada kolom/setting baru. Admin yang menghapus centang suatu metrik juga mengeluarkannya dari penilaian.
- **Aturan: urutan prioritas pengujian — keputusan user (koreksi 23 Nov 2026):** 1) MAD, 2) MAPE, 3) MFE.
  MAD terkecil menang. MAPE hanya menentukan bila MAD seri, dan |MFE| hanya bila MAD & MAPE seri. Seri
  dibandingkan pada presisi simpan (6 desimal). Seri total → nama metode. Metrik yang tidak dicentang
  dilewati, urutannya tetap. Nilai tak terdefinisi → kalah di metrik itu. Fungsi murni ada di
  `forecasting/selection.py`. Versi awal hari yang sama memakai *jumlah peringkat* (bobot sama) dan diganti
  atas permintaan user. Konsekuensi: pada data nyata seri MAD jarang terjadi, jadi praktis **MAD yang
  memutuskan**. MAPE & MFE tetap ditampilkan dan dijelaskan di analisis, termasuk catatan bila metode
  lain lebih baik di metrik berprioritas rendah. `selection_analysis.decided_by` mencatat metrik yang
  memisahkan peringkat 1 dari peringkat 2.
- **Analisis disimpan** di `forecast_results.metrics.selection_analysis` (JSONB, tanpa migration):
  `{best_method, criteria (urutan prioritas), decided_by, ranking[], summary, reasons[]}`, diekspos `ForecastResultOut.selection_analysis`.
  Teks dibuat backend supaya export/run lama tetap bisa dijelaskan apa adanya. `summary` juga ditempel di
  depan `explanation`.
- Kandidat kembali membawa `rank_<metrik>` (informasi) dan `rank` (posisi akhir) dan diurutkan menurut peringkat (Fase 11.15
  menghapus kolom ini). UI: kolom "Peringkat" + badge "terbaik", panel "Kenapa X terbaik?" di tab Ringkasan,
  label sumber "otomatis · terbaik dari pengujian", langkah stepper "Metode terbaik".
- **Override planner tetap ada** (AGENTS §5 non-negotiable). Mekanisme Fase 11.15 (`forecast_selection_service`,
  alasan wajib, append-only) kini dipakai untuk **mengganti** pilihan sistem. Bila diganti, analisis sistem
  tetap tampil dengan catatan "diganti planner".
- **Mode manual di API dipertahankan** (`method` di `POST /forecast/runs`) demi kompatibilitas klien/skrip. Hanya
  UI yang menghapusnya (`MethodSelector` & `useEnabledMethods` dihapus; `GET /forecast/methods` tetap ada).
- Bug ikut diperbaiki: mengganti metode dulu mengganti seluruh `metrics` dengan ringkasan deret baru, sehingga
  `history` & `status_reason` (CR v3.6) hilang dari hasil yang diganti. Kini ringkasan digabung ke `metrics` lama.

**Konsekuensi (disadari):** run Fase 11.15 (10–22 Nov) tetap `PENDING_SELECTION` dan alurnya tidak berubah. Run
baru langsung `SELECTED`, sehingga perencanaan bisa dijalankan tanpa langkah memilih. `forecast_runs.ranking_metric`
tetap NULL untuk run baru, karena kriteria disnapshot di `selection_analysis.criteria`.

## Metode Terbaik Global — rata-rata seluruh produk (23 Nov 2026)

**Permintaan user.** "Pemilihan metode forecast terbaik untuk keseluruhan data / produk bukan per produk,
evaluasi pengujian peramalan pakai rata-rata seluruh produk." Mengubah §"Metode Terbaik Otomatis" (yang
memilih per produk); aturan prioritas 1) MAD, 2) MAPE, 3) |MFE| **tidak berubah**, hanya cakupannya.

**Keputusan teknis (assistant, bisa dikoreksi):**
- **Rata-rata sederhana** (bobot sama per produk) dari MAD, MAPE, dan **MFE bertanda** tiap metode; |rata-rata MFE|
  dipakai untuk peringkat (bias positif & negatif antarproduk bisa saling meniadakan — itu memang arti "rata-rata
  bias"). Catatan: MAD berskala satuan produk, jadi produk ber-volume besar lebih berpengaruh pada rata-rata MAD;
  ini konsekuensi langsung dari "rata-rata seluruh produk".
- **Perbandingan adil**: hanya metode yang berhasil di semua produk yang dibandingkan, dirata-rata pada himpunan
  produk yang sama (mis. LSTM yang hanya jalan di produk ber-histori panjang tidak dibandingkan dengan rata-rata
  produk lain). Tidak ada yang berhasil di semua produk → cakupan terbanyak. Dikeluarkan → `excluded_methods`.
- MAPE tak terdefinisi di suatu produk → dirata-rata dari produk yang terdefinisi.
- Produk gagal (`INSUFFICIENT_DATA` / semua metode gagal) tidak ikut dirata-rata.
- **Fallback per produk** bila metode global gagal di produk itu: pakai metode terbaik produk itu sendiri,
  dicatat di `selection_analysis.fallback_reason`. Ini mode otomatis, jadi tidak melanggar larangan #14
  (larangan itu khusus mode manual).
- Disimpan tanpa migration: `selection_analysis` tiap hasil = analisis global (`scope: "global"`, `n_products`,
  `excluded_methods`, `ranking[]` berisi rata-rata). `candidates_evaluated` tetap metrik produk itu, `rank` = peringkat
  global. Run lama (tanpa `scope`) tetap tampil seperti sebelumnya.
- UI: panel "Metode terbaik untuk seluruh produk" di atas tabel hasil run; detail produk memberi catatan bahwa
  peringkat = peringkat rata-rata seluruh produk.
- Override planner tidak berubah: tetap bisa per produk atau satu metode untuk semua produk.

## Tampilan Perhitungan Perencanaan Persediaan (23 Nov 2026)

**Permintaan user.** Di `/forecast/runs/{id}` bagian Perencanaan Persediaan, tampilkan: 1) hasil MRP per bulan per
material, 2) perhitungan safety stock & buffer stock, 3) total kebutuhan = MRP + SS + buffer, 4) perhitungan EOQ dari
kebutuhan & MOQ serta kebijakan inventory lainnya, 5) perhitungan ROP, 6) cek kapasitas & utilisasi gudang per grup
material memakai jadwal kedatangan dari ROP dan qty pembelian dari EOQ, 7) simulasi stok in/out tanpa utilisasi.

**Keputusan teknis (assistant, bisa dikoreksi):**
- **Tidak ada rumus baru / rumus tidak diubah.** Supaya perhitungan bisa ditampilkan tanpa frontend merumuskan ulang
  (AGENTS §11), `reorder_service` kini **menyimpan input yang dipakainya** di `reorder_recommendations`
  (`mu_period`, `sigma_period`, `period_days`, `lead_time_days_used`, `z_value`, `service_level_pct_used`,
  `eoq_raw_qty`, `ordering_cost_per_order`, `holding_cost_per_unit`; migration `a7c3e9d2b415`, nullable). Frontend
  hanya menurunkan nilai tampilan (σ harian = σ ÷ √hari, μ harian, μ × L, Σ) — SS/B/EOQ/ROP/qty/utilisasi tetap angka backend.
- **MRP** = `stock_projections.usage_qty` skenario `proposed` (forecast × BOM per periode), bukan endpoint baru.
- **Total kebutuhan** = Σ MRP horizon + SS + B per material (SS & B adalah level stok, bukan kebutuhan per bulan).
- ~~EOQ tetap dihitung dari deret MRP~~ → **diganti keputusan user (lihat di bawah).**
- **Kapasitas per grup**: Σ stok/kedatangan/pemakaian anggota grup per periode; utilisasi & flag dari backend (sudah per
  grup sejak 19 Nov 2026). Qty kedatangan mengikuti `forecast_settings.order_qty_policy`; UI memberi peringatan bila
  kebijakan bukan kelipatan EOQ.
- Simulasi stok = `StockProjectionTable` mode `simulation` (kolom utilisasi disembunyikan, dua skenario tetap ada).

**Keputusan user (23 Nov 2026, lanjutan — menjawab dua pertanyaan assistant dengan "ya"):**
1. **Kebijakan qty pesan default = kelipatan EOQ** (`DEFAULT_ORDER_QTY_POLICY = "eoq"`, model/API/form ikut).
   Migration `b8d4f0e3c526` mengganti server default dan men-set baris `forecast_settings` yang ada ke `eoq` (atas
   persetujuan eksplisit user; admin tetap bisa memilih order-up-to). Rekomendasi tersimpan tidak diubah — berlaku
   saat perencanaan dijalankan ulang. Baris reorder sebelum v3.3 (kolom kebijakan NULL) tetap dibaca sebagai
   `order_up_to` (`LEGACY_ORDER_QTY_POLICY`), karena begitulah ia dihitung.
2. **EOQ dihitung dari total kebutuhan = MRP + SS + B.** Keputusan teknis (assistant, bisa dikoreksi): SS + B adalah
   level stok, jadi **dibagi rata ke tiap periode horizon** (`eoq_requirement_series`) supaya Σ deret = total kebutuhan
   di tab 3. Berlaku untuk EOQ klasik (A = rata-rata × 12) dan dinamis. SS & B yang dipakai = nilai berlaku setelah
   adjust kapasitas (EOQ kini dihitung setelah SS/B). SS/ROP tetap dari μ/σ MRP. **Baseline TIC** ikut ditambah SS & B
   **sistem** (sebelum adjust) dari rekomendasi run yang sama, supaya perbandingan TIC tetap simetris.
   Konsekuensi: A, EOQ, dan TIC naik dibanding sebelumnya. Penghematan (%) bisa bergeser karena kedua sisi ikut naik.

## Langkah "Evaluasi Usulan Inventory" (23 Nov 2026)

**Permintaan user.** Tambah tab baru setelah Perencanaan persediaan: evaluasi usulan inventory — fulfillment rate
(service level), stockout rate, inventory turnover, holding cost, ordering cost, shortage cost.

**Keputusan teknis (assistant, bisa dikoreksi):**
- "Tab" = **langkah stepper baru** `evaluation` di antara `planning` dan `reorder` (5 langkah). `?step=reorder` dan
  default "langkah terakhir" tetap ke Reorder, jadi tautan dashboard tidak berubah. Langkah Reorder diberi label
  "Reorder & gudang" karena kartu biaya & kinerja inventory **dipindah** ke langkah Evaluasi (tidak tampil dobel).
- Definisi metrik tidak berubah (`inventory_metrics_service`, §Fase 7). "Fulfillment rate (service level)" ditampilkan
  sebagai Fulfilment Rate (β) dengan Service Level (α) di bawahnya, sesuai istilah docx Fase 11.10.
- Ringkasan memakai **rata-rata sederhana antar material** (level material dari proyeksi stok), diberi label
  "rata-rata material". Metrik level produk tetap di tabel rincian.
- Biaya total dari `cost-summary`; TIC baseline kini **dirinci** `baseline_ordering_cost` + `baseline_holding_cost`
  (additive, tanpa migration). Biaya pesan/simpan per material hanya tersedia untuk usulan (rekomendasi reorder).


## Tampilan Hasil Run Per Metode (Format Thesis) — CR v3.7 (23 Nov 2026)

> Nama "CR v3.7" juga dipakai §"User Management — CR v3.7" (21 Nov 2026). Spesifikasi entri ini:
> `docs/Change Request v3.7.md` ("Tampilan Hasil Forecast Run Per Metode", sketsa "Part 1 = Forecast").

**Permintaan user.** Langkah 1 "Forecast" di `/forecast/runs/[id]` menampilkan hasil **per metode** persis struktur
Bab 4 thesis: tiap metode → (a) hasil ramalan varian × bulan, (b) pengujian MAD · MAPE · MFE + Average; lalu
analisis pemilihan metode terbaik. View per produk tetap ada.

**Konflik CR ↔ kode (ditanyakan, dijawab user 23 Nov 2026).** CR ditulis di atas `c60671c` (seleksi **per produk**),
sedangkan kode sudah memilih **satu metode global** (§"Metode Terbaik Global"). Keputusan user:
1. **`run_selection` = seleksi global yang dipakai run** — bukan D8 CR (rata-rata ulang atas irisan varian, semua
   metode diranking). Alasan: D8 bisa memberi "Terbaik" yang berbeda dari metode yang benar-benar dipakai (dua sumber
   kebenaran, AGENTS #20). `selection_analysis` tersimpan (`scope: "global"`) dipakai apa adanya; run lama / mode manual
   → `select_global_method` dihitung on-the-fly. `ranking_basis = "common"` bila ada `excluded_methods` atau
   `n_common` < jumlah varian berhasil.
2. **D9 dihapus** (`n_products_won`, `is_product_best`, dan ✓ per varian dari D10): dengan seleksi global semua produk
   punya `best_method` sama, jadi hitungannya selalu N vs 0. Diganti tabel **varian → pilihan sistem → metode dipakai**
   (`product_methods`, label "diganti planner"; fallback per produk ditandai). Kolom "Varian dimenangkan" di tabel
   peringkat diganti "Varian" (`n_products` yang dirata-rata).
3. Pekerjaan seleksi global yang belum di-commit di-commit dulu sebagai commit tersendiri sebelum Fase A.
4. Pertanyaan terbuka CR §7 → **default**: label bulan id-ID (`Jan-26 … Des-26`), prioritas MAD → MAPE → MFE, view
   default "Per metode".

**Keputusan D1–D10 CR yang berlaku:** D1 (Tabs di langkah 1, default "Per metode (format thesis)", `?view=method|product`,
langkah 2–5 tidak berubah), D2 (section bertumpuk + chip lompat), D3 (`THESIS_METHOD_ORDER`, metode lain di belakang
abjad, metode tanpa kandidat tidak dirender), D4 (label = `product.code`, fallback id 8 char; urutan `results[]`),
D5 (id-ID), D6 (qty bulat, metrik 2 desimal, MFE bertanda), D7 (Average + "n = x dari y varian"), D8 → diganti
keputusan 1, D9 → dihapus, D10 → hanya badge "Terbaik" di section metode terbaik run.

**Keputusan teknis (assistant, bisa dikoreksi):**
- Fungsi murni `forecasting/method_comparison.py` memakai `selection._finite`, `selection._mean` (rata-rata), dan
  `select_global_method` — tidak ada logika peringkat/rata-rata kedua. `selection.py` tidak diubah.
- Respons memakai `product_methods` (bukan `product_winners` CR §3.1) karena isinya bukan pemenang per varian lagi.
  `run_selection` menambah `criteria`, `n_completed`, `excluded_methods`.
- Baris membawa **`total`** (Σ deret) dari backend, supaya kolom Total matriks juga bukan hitungan FE.
- `SelectedResult.system_method` (baru, read-only) = `method_used` asli hasil sebelum override planner.
- Endpoint dites di `tests/unit/test_method_comparison_api.py` (pola `test_forecast_api.py`, tanpa DB) — repo tidak punya
  pola integrasi endpoint di `tests/integration/` selain golden thesis.
- Kolom metrik view = `criteria` endpoint (urutan prioritas, tersaring Pengaturan Forecast), jadi MAD · MAPE · MFE
  tanpa hardcode baru; `ALL_METRICS` (MAD, MFE, MAPE) untuk view lain tidak berubah.
- `?view=` disinkronkan dengan `history.replaceState` (param lain, mis. `?step=`, dipertahankan; tidak ada navigasi ulang).
- Tombol **Salin** (D1/P1) menyusun TSV dari data & formatter yang sama dengan tampilan; MAPE tanpa label Lewis.
- Sheet Excel **"Format Thesis"** (P1) dibangun dari `build_method_comparison` yang sama; label bulan id-ID di backend
  (`_period_label`, cermin `formatPeriodLabel`); qty dibulatkan; gagal → "—". Sheet "Forecast" tidak berubah.
- Catatan metodologis (rata-rata MAD lintas varian bergantung skala volume; MAPE lebih adil) ditampilkan di §analisis
  dan di sheet export.

## LSTM Aktif & Metode Gagal Tidak Disembunyikan (24 Nov 2026)

**Laporan user.** Halaman `/forecast/run` tidak menampilkan LSTM padahal LSTM dicentang di
`/forecast-settings`. Permintaan: metode yang dipakai run harus **semua metode aktif** di Pengaturan.

**Akar masalah.** Daftar metode aktif sudah benar diteruskan ke engine; LSTM *dijalankan* tetapi selalu melempar
`ModuleNotFoundError: tensorflow` karena `tensorflow` masih di-comment di `requirements.txt`. Mode otomatis
mengecualikan engine yang gagal (AGENTS #8) **tanpa mencatat alasannya**, dan `method-comparison` hanya menampilkan
metode yang punya kandidat — jadi LSTM hilang tanpa jejak.

**Keputusan.**
1. `tensorflow>=2.16; python_version < "3.14"` diaktifkan — image Docker & CI (3.11) memasang TF. venv dev 3.14 tetap
   tanpa TF (belum ada wheel). Membalik catatan lama "TensorFlow tetap di-comment" (§Deployment VPS butir 8).
2. Pengecualian engine gagal tetap (AGENTS #8), tetapi alasannya dicatat di `selection_analysis.failed_methods`; metode
   yang gagal di semua produk disebut di `reasons`; `method-comparison` menampilkan metode itu dengan baris `FAILED` +
   `reason` (field baru, aditif). Aturan pemilihan metode terbaik **tidak berubah**.
3. Test yang dulu mengandalkan "TF tidak terpasang" diganti engine palsu supaya deterministik di runtime mana pun.

**Konsekuensi.** Image +±1 GB, RAM training naik, run otomatis lebih lama (LSTM dilatih 2× per produk, 100 epoch).
Run lama (sebelum perubahan ini) tidak punya `failed_methods` → LSTM tetap tidak muncul di run lama; jalankan run baru.

**Susulan — 502 saat generate di VPS (24 Nov 2026).** Setelah deploy, generate membalas "Permintaan gagal
(status 502)": TensorFlow mematikan proses worker uvicorn (OOM-kill / SIGILL), yang tidak bisa ditangkap
`except Exception`. Keputusan: training LSTM dipindah ke **child process** (`engines/_isolation.py`) — tetap sync,
tanpa Celery/Redis (AGENTS #11). Crash/timeout → LSTM gagal dengan alasan, run selesai. Kontrak engine tetap
1 fungsi murni (`forecast_lstm`), isolasi adalah detail implementasinya.

## Biaya Evaluasi Inventory Berbasis Proyeksi Stok (28 Nov 2026)

**Masalah.** Langkah "4. Evaluasi usulan inventory" menampilkan biaya pesan/simpan 0 walau ringkasan template
biaya sudah terisi: rumus EOQ memakai S manual template (seed thesis = 0), dan S = 0 → EOQ klasik & dinamis
sama-sama menghasilkan biaya 0. Ringkasan template (overhead, depresiasi, Saran H) hanya referensi.

**Keputusan user.**
1. Biaya pesan = qty pembelian material × harga material per unit.
2. Biaya simpan dari ringkasan template: overhead + perawatan + depresiasi aset per bulan → dipakai sebagai
   **tarif H per dus per bulan** (÷ kapasitas gudang = "Saran H") × stok akhir per bulan, per skenario —
   dipilih dari opsi "total tetap × bulan" (tidak membedakan existing vs usulan) dan "alokasi nilai stok".
3. Cakupan: **hanya cost-summary** (Evaluasi & dashboard). EOQ/qty pesan tetap S/H/i manual template.

**Keputusan teknis (assistant, bisa dikoreksi):**
- Qty pembelian & stok akhir = `stock_projections.order_qty` / `ending_qty` skenario `proposed` & `baseline`.
- Stok material (pcs) dikonversi ke dus lewat `pcs_per_dus` kapasitas grup material; unit dus-like → 1.
- Periode non-bulanan diskalakan hari ÷ (365/12). Run tanpa proyeksi → `cost_basis = "eoq"` (perilaku lama).
- Tanpa migration; field cost-summary additive. Biaya kekurangan tidak berubah (qty tak terpenuhi × harga jual).

## σ Harian Safety Stock dari Pemakaian Aktual vs Standar (1 Des 2026)

**Masalah (laporan user).** Rumus standar deviasi permintaan harian salah: σ_d diambil dari deret forecast
(σ_p ÷ √hari per periode, Fase 11.0), padahal seharusnya dari selisih pemakaian aktual vs standar.

**Keputusan user.**
- σ_d = (Σ actual usage − Σ standard usage) ÷ (jumlah periode data historis × jumlah hari per bulan).
- Actual & standard usage dari template upload pemakaian aktual (Menu Persediaan Material,
  `material_usage_history`); total = seluruh data historis (contoh: Jan 2024 – Des 2025 = 24 bulan).
- Jumlah hari per bulan = 30.
- Contoh PF01 (Preform White): (36.442.747 − 35.831.688) ÷ (24 × 30) = 848,69 ≈ 849.

**Keputusan teknis (assistant, bisa dikoreksi):**
- Jumlah periode = jumlah **periode distinct** per material (baris per produk pada bulan sama dihitung 1).
- Aktual < standar → σ_d = 0 (SS tidak negatif).
- Material tanpa data pemakaian → **fallback** σ forecast lama (σ_p ÷ √d), ditandai `sigma_source = forecast`.
- 30 hari = konstanta `USAGE_DAYS_PER_MONTH` (belum master data).
- μ_d (ROP, demand selama lead time) tetap dari forecast. Fungsi murni `compute_daily_usage_deviation` di
  `reorder_service`; α efektif adjust kapasitas otomatis memakai σ_d baru.
- Migration additive `c9e5a1f4d637`: `sigma_daily`, `sigma_source`, `usage_actual_total`, `usage_standard_total`,
  `usage_periods`. Rekomendasi lama tidak dihitung ulang — jalankan ulang perencanaan.

## Biaya Pesan = Total Kebutuhan Material × Harga Beli (1 Des 2026)

**Keputusan user.** Rumus biaya pesan (biaya pembelian) di evaluasi inventory =
**total kebutuhan material × harga beli material per unit**; total kebutuhan = MRP + Safety Stock + Buffer
Stock; harga beli dari master data material. Menggantikan butir 1 §"Biaya Evaluasi Inventory Berbasis
Proyeksi Stok" (Σ qty pembelian proyeksi × harga).

**Keputusan teknis (assistant, bisa dikoreksi):**
- Cakupan sama dengan 28 Nov: cost-summary basis `projection` (Evaluasi & dashboard). EOQ & reorder
  (`reorder_recommendations.ordering_cost`, S manual template) tidak berubah; basis `eoq` (run tanpa
  proyeksi) tidak berubah.
- MRP = Σ `stock_projections.usage_qty` per skenario pada horizon (usulan: forecast × BOM, existing:
  planning × BOM).
- SS/B: usulan = nilai berlaku (setelah adjust kapasitas); existing = SS/B **sistem** (sama dengan skenario
  baseline proyeksi). Material tanpa rekomendasi → SS = B = 0.
- `materials[].total_requirement/baseline_total_requirement` ditampilkan sebagai subteks sel ordering cost.
  Tanpa migration.

## EOQ Tidak Dihitung Bila Biaya Belum Lengkap (6 Des 2026)

**Masalah (laporan user, run `fa000354`).** Tab "4. EOQ & kebijakan" menampilkan S = Rp 0, H = Rp 0/unit/periode,
"i (%) template biaya belum diisi — EOQ dinamis", EOQ hitung = A (n = 1), biaya & TIC 0.

**Akar masalah.** S, H, i diambil dari template biaya **aktif** (`resolve_cost_params`; template aktif selalu
menang atas env `DEFAULT_*`), C dari `materials.unit_price`. Tidak ada mapping S/H per material/grup — satu nilai
global per run. Template aktif berisi S = 0, H = 0, i kosong → `choose_eoq` jatuh ke EOQ dinamis dengan S = H = 0 →
semua kandidat n berbiaya 0 → n = 1 terpilih → EOQ = seluruh kebutuhan.

**Keputusan (assistant, bisa dikoreksi):**
- Opsi "tandai biaya belum lengkap" dipilih, bukan default yang dapat dikonfigurasi: default diam-diam akan
  menghasilkan EOQ/TIC yang terlihat sah padahal bukan data perusahaan. Env `DEFAULT_*` tetap hanya fallback saat
  tidak ada template aktif.
- Status baru `MISSING_COST`: S ≤ 0, atau (klasik tak bisa dipakai dan H ≤ 0). EOQ, biaya, TIC = NULL; kebijakan
  `eoq` jatuh ke order-up-to (aturan lama "EOQ ≤ 0"). Baseline cost-summary melewati material itu.
- Satuan H: template H per unit per bulan; EOQ dinamis kini memakai H × bulan/periode (bulanan tidak berubah,
  mingguan/harian kini benar). Klasik tetap tahunan (A, i·C).
- Test lama yang memakai H = 0 untuk memaksa n = 1 diganti H > 0 dengan hitungan manual.
- Run yang sudah tersimpan tidak berubah — perencanaan run harus dijalankan ulang setelah template diisi.

## Biaya Inventory dari Rumus Kebutuhan, EOQ Tidak Dihitung; Langkah Reorder Disembunyikan (7 Des 2026)

**Masalah (laporan user).** CR biaya pesan (1 Des 2026: biaya pembelian = total kebutuhan × harga beli master,
total kebutuhan = MRP + SS + B) baru dipakai di Evaluasi inventory; tab "4. EOQ & kebijakan" masih membaca S/H/i
isian manual template biaya. User: "untuk biaya pesan, biaya simpan, i% per tahun gunakan rumus itu; jika harga di
master data 0, hanya diambil biaya overhead saja."

**Keputusan user (dikonfirmasi lewat pertanyaan, 7 Des 2026):**
- Isian manual S/H/i template **tidak dipakai** lagi di perhitungan mana pun. Per material (`requirement_costs`):
  - biaya pesan = (Σ MRP + SS + B) × harga beli master material; harga 0/kosong → 0 dan TIC = biaya simpan saja.
  - H = tarif overhead gudang = "Saran H" template aktif (overhead + perawatan + depresiasi ÷ kapasitas dus)
    ÷ pcs per dus grup material (`app/services/holding_rate.py`, dipakai bersama `CostService`).
  - biaya simpan = stok akhir per periode × H × bulan/periode × jumlah periode; qty pesan = kebutuhan periode
    (order-up-to), sehingga stok akhir = SS + B. *(Asumsi assistant — bisa dikoreksi.)*
  - i (%) per tahun = biaya simpan setahun ÷ biaya pesan × 100 (harga 0 → tidak terdefinisi).
- **EOQ tidak dihitung** (opsi "qty = total kebutuhan"): EOQ klasik dengan S = nilai pembelian membuat C saling
  menghilangkan dan qty tidak bermakna. `eoq_qty`/`eoq_raw_qty`/`eoq_method`/`ordering_cost_per_order` = NULL,
  `order_qty_policy_used = order_up_to`; metode EOQ & kebijakan "eoq" di Pengaturan Forecast diabaikan.
  Fungsi EOQ murni (`compute_eoq`, `choose_eoq`) tetap ada.
- Status: `MISSING_UNIT_PRICE` = harga 0 (TIC = overhead); `MISSING_COST` = tarif overhead tak tersedia (tanpa
  template aktif / item overhead / kapasitas grup / pcs per dus) → biaya simpan NULL, TIC = biaya pesan.
- Baseline cost-summary basis "eoq" (run tanpa proyeksi) memakai rumus yang sama dengan SS/B sistem. Basis
  "projection" (Evaluasi) tidak berubah.
- Tab rincian perencanaan "4. EOQ & kebijakan" → "4. Biaya & kebijakan"; teks UI template biaya diperbarui (S/H/i
  manual ditandai tidak dipakai; kolom DB tetap, aturan migrasi additive).
- Langkah run "Reorder & gudang" **disembunyikan** (`HIDDEN_STEPS` di `frontend/src/lib/runSteps.ts`; kode tetap):
  pipeline berhenti di "4. Evaluasi inventory". Tautan dashboard `?step=reorder` → `?step=planning`/`evaluation`;
  `?step=reorder` lama jatuh ke langkah default. Override qty planner tidak lagi bisa diakses dari halaman run.
- Run yang sudah tersimpan tidak berubah — jalankan ulang perencanaan.

## Skenario Existing Material dari Planning Bulan Sama Tahun Terakhir (7 Des 2026)
Bug: kolom "Existing (planning)" di langkah "4. Evaluasi usulan inventory" selalu kosong/Rp 0 untuk scope
material (fulfilment, stockout, turnover, biaya pesan/simpan, shortage), sementara baris produk terisi.
- **Root cause**: `StockProjectionService._series` hanya membuat skenario `baseline` bila planning tersedia untuk
  SELURUH periode horizon (Fase 11.6 butir 8). Upload demand mewajibkan `actual`, jadi planning untuk bulan
  horizon (masa depan) tidak pernah ada → tak ada baris `stock_projections.scenario='baseline'` → tak ada
  `inventory_metrics` material scope `baseline` → biaya & shortage existing basis proyeksi = 0. Baris produk
  terisi karena memakai periode HISTORIS (actual vs planning) — basis periode berbeda.
- **Keputusan (membalik Fase 11.6 butir 8, menunggu konfirmasi user)**: `planning_for_horizon` — per bulan
  horizon pakai planning bulan itu bila ada, else planning **bulan kalender yang sama dari tahun terakhir** yang
  tersedia (Jan-2026 ← Jan-2025). Satu bulan horizon tanpa planning di tahun mana pun → produk dilewati (seperti
  sebelumnya). Pencocokan per (tahun, bulan), jadi tidak peka tanggal awal/akhir bulan.
- Kebijakan pesan existing tetap kebijakan SISTEM sebelum adjust kapasitas (`system_policy_from_rec`, Fase 11.17)
  — data kebijakan pesan riil perusahaan belum ada.
- Hilir (metrik material, cost-summary basis proyeksi, shortage) tidak berubah; membaca skenario `baseline`.
- Run tersimpan tidak berubah — jalankan ulang perencanaan.

## Histori Demand Satu Baris per Periode — Upload Terbaru (7 Des 2026, pilihan A user)
Temuan dari run a2319333 (VPS): tiap produk YD01–YD07 ter-link ke **3 upload** untuk periode yang sama
(1 upload kode KBY via `product_id` berisi planning, 2 upload kode YD identik tanpa planning).
`list_for_product` (cocok id ATAU code) mengembalikan semua baris dan `to_period_series` **menjumlah**
actual per bulan → histori, forecast, kebutuhan material & biaya usulan menggelembung 2–3×, sedangkan
existing (hanya baris KBY yang punya planning) 1× — perbandingan existing vs usulan tidak sebanding.
- **Keputusan**: `list_for_product` mengembalikan SATU baris per periode (`app/services/demand_rows.py`,
  `latest_per_period`), urut `upload_sessions.created_at`: **actual = upload terbaru**; `planning` &
  `forecast_existing` = upload terbaru yang mengisi kolom itu (upload tanpa planning tidak menghapus
  planning upload lama).
- Berlaku untuk semua pembaca histori per produk: training forecast, metrik produk, proyeksi stok
  (planning existing), cost-summary basis "eoq".
- Baris `demand_history` tidak diubah/dihapus (AGENTS.md §6) — hasil berupa objek baru (`DemandRow`).
  Detail per upload (`list_by_upload_session`) tetap menampilkan baris mentah.
- Run lama yang dilatih dari histori dobel **tidak** dihitung ulang otomatis — buat forecast run baru.

## Inventory Turnover dalam Hari di Evaluasi Inventory (13 Des 2026, revisi thesis)
Revisi: keterangan inventory turnover di langkah "4. Evaluasi usulan inventory" terbalik terhadap thesis —
thesis mendefinisikan turnover dalam **hari** (REVISI_V2 §3.9: rata-rata persediaan ÷ rata-rata pemakaian
per hari; makin kecil makin baik), sedangkan langkah ini menampilkan rasio kali (Σ pemakaian ÷ rata-rata
persediaan; makin besar makin baik).
- **Keputusan**: ringkasan & rincian per material memakai `inventory_days` (format "hari",
  `higherIsBetter: false`). Hanya membalik label pada rasio kali ditolak — badge jadi salah konsep.
- Backend tidak berubah: `inventory_turnover` (rasio) & `inventory_days` tetap dihitung dan dipakai di
  dashboard/ekspor; definisi rasio (§Fase 7) tidak diganti.
- Catatan interpretasi: skenario yang sering stockout punya persediaan rata-rata rendah → hari kecil;
  baca bersama stockout rate & fulfilment rate.

## Double Exponential Smoothing — Brown & Holt sebagai Metode Baru (13 Des 2026, keputusan user)
Revisi: Exponential Smoothing diganti ke Double Exponential Smoothing (DES). SES (`exponential_smoothing`)
proyeksinya flat sehingga tidak menangkap tren.
- **Keputusan (Cara A)**: DES ditambahkan sebagai DUA metode baru — `des_brown` (satu parameter α) dan
  `des_holt` (α & β) — bukan mengganti rumus SES. User memilih lewat centang metode di Pengaturan Forecast
  (`enabled_methods`) dan meng-uncheck SES. Alasan: run lama yang tercatat `exponential_smoothing` tetap
  sesuai rumusnya (tidak ada perubahan definisi diam-diam, larangan #16), varian bisa dibandingkan dalam satu
  run, dan bisa kembali ke SES tanpa deploy. Kode ≤ 30 karakter (`forecast_results.method_used`).
- **Grid**: grid β Holt = grid α (keputusan user) → memakai `es_alpha_grid` yang sama (default thesis
  0,01/0,05/0,15/0,2/0,8/0,95/0,99); Holt mencoba seluruh kombinasi α × β (49 kombinasi default).
  Metrik pemilihan = `es_alpha_metric` (default MAD). Tidak ada kolom/migrasi baru.
- **Inisialisasi** (thesis tidak menentukan → default umum, keputusan user):
  Brown S′₁ = S″₁ = D₁; Holt L₁ = D₁, T₁ = D₂ − D₁.
- **Galat pemilihan parameter** (in-sample one-step): Brown mulai t = 2 (seperti SES); Holt mulai t = 3
  karena F₂ = L₁ + T₁ = D₂ selalu tepat akibat inisialisasi (bila ikut dinilai, galat bias ke nol).
- **Backtest & proyeksi** mengikuti tren: Fₜ₊ₘ = aₜ + bₜ·m (Brown) / Lₜ + Tₜ·m (Holt), bukan flat.
  Nilai negatif dipotong ke 0 (demand tidak mungkin negatif) — berlaku juga pada prediksi backtest.
- Minimum data = `BACKTEST_MIN_PERIODS` (12), sama dengan SES. Urutan tabel format thesis: setelah SES.
- Pengaturan yang sudah tersimpan (`enabled_methods` terisi) TIDAK otomatis mencentang metode baru —
  admin mencentang DES Brown/Holt di Pengaturan Forecast. Run lama tidak dihitung ulang.

## Moving Average — Proyeksi Multi-Periode Rekursif (14 Des 2026, koreksi user)
Revisi: proyeksi MA tidak bergerak — seluruh horizon bernilai sama (rata-rata n periode terakhir, flat).
Hitungan manual user (YD01, window 6, Jul–Des 2025 → Jan–Des 2026) memakai cara rekursif: forecast
periode sebelumnya ikut masuk window periode berikutnya, mis. Feb 2026 = rata-rata(Agu–Des 2025, F Jan 2026).
- **Keputusan**: rumus `moving_average` diubah langsung menjadi rekursif (bukan metode baru) — flat adalah
  bug terhadap rumus thesis, bukan varian metode. Periode pertama tidak berubah (rata-rata n periode terakhir).
- Backtest memakai cara yang sama (prediksi holdout rekursif dari data train) sehingga MAD/MAPE/MFE
  konsisten dengan proyeksi. Akibatnya metrik MA bisa berbeda dari run lama; run lama tidak dihitung ulang.
- Test acuan: `test_proyeksi_rekursif_sesuai_hitungan_manual_yd01` (12 angka manual user, toleransi 0,001).

# Product Requirements Document (PRD)
## ForecastIQ — ML Forecasting, Inventory Decision & Warehouse Capacity Constraint (Produk Minuman RTD)

| | |
|---|---|
| **Product Owner** | Budi |
| **Dokumen** | PRD v3.0 (pivot — implementasi metodologi Thesis Noviana Asmoro) |
| **Tanggal** | 4 Agustus 2026 (sync dengan kode per Fase Migrasi 0–9) |
| **Status** | Implemented — Fase Migrasi 0–9 selesai & merged ke `main` |

> **Catatan versi:** v3.0 menggantikan v2.0 (raw material + klasifikasi ADI/CV² + ETS/ARIMA/LightGBM/Croston). Objek forecasting kini **produk jadi (SKU minuman RTD)** dengan kebutuhan raw material diturunkan lewat **BOM**, pemilihan metode lewat **Comparative Selection** (bandingkan semua metode, bukan klasifikasi kuadran), plus tiga modul baru: **EOQ & total biaya persediaan**, **validasi kapasitas gudang**, dan **evaluasi kinerja inventory**. Alasan pivot ada di `RECONCILIATION.md` §"Rekonsiliasi v3.0"; keputusan migrasi kode existing di §"Rekonsiliasi v3.1".
>
> Delta terhadap v2.0 ditandai inline: **[NEW]** fitur baru, **[CHANGED]** perilaku berubah, **[DROPPED]** tidak lagi di jalur aktif.

---

## 1. Latar Belakang & Masalah

Tim PPIC (Production Planning & Inventory Control) saat ini menentukan kebutuhan raw material dan level stok inventory secara manual (Excel), berdasarkan intuisi/rata-rata sederhana dari pemakaian bulan-bulan sebelumnya. Pendekatan ini menimbulkan beberapa masalah:

- Stok raw material sering **kehabisan (stockout)** saat demand naik tiba-tiba, menyebabkan produksi terhenti.
- Stok **menumpuk berlebih (overstock)** saat demand turun, mengikat cash dan menambah biaya gudang.
- Konsumsi raw material sering **tidak beraturan (intermittent/lumpy)** — bukan pola harian yang mulus seperti penjualan retail — sehingga metode forecasting sederhana (rata-rata) sering meleset jauh.
- Tidak ada visibilitas standar tentang kapan harus melakukan reorder dan berapa jumlahnya.
- Perhitungan manual di Excel rentan human error dan tidak scalable untuk banyak item material.
- Planner tidak punya cara sistematis untuk mempercayai (atau mengoreksi) angka forecast — keputusan akhir tetap butuh judgment manusia, tapi tanpa jejak/alasan yang tercatat.

**[CHANGED]** Dua masalah tambahan yang jadi fokus v3.0:

- Perusahaan sudah punya angka **Forecast eksisting** dan **Planning** sendiri, tapi tidak punya cara membuktikan apakah metode baru lebih akurat dari yang dipakai sekarang.
- Rekomendasi pengadaan sering **tidak muat secara fisik di gudang** — jumlah ekonomis (EOQ) dihitung tanpa memperhatikan kapasitas gudang yang tersedia, sehingga rekomendasi tidak bisa dieksekusi apa adanya.

**ForecastIQ** dibangun untuk mengotomatisasi prediksi demand **produk jadi**, menurunkannya jadi kebutuhan raw material via **BOM**, lalu mengubahnya jadi keputusan pengadaan (safety stock, buffer stock, EOQ) yang **tervalidasi terhadap kapasitas gudang** dan **terukur total biayanya** — dengan mesin seleksi model otomatis (**Comparative Selection**) yang membandingkan seluruh metode aktif, menjelaskan *mengapa* metode itu menang dalam bahasa natural, dan tetap memberi planner kendali penuh untuk override dengan audit trail.

**Value proposition inti:** bukan sekadar "menjalankan forecast", tapi rantai keputusan utuh **demand → material → pesanan ekonomis → muat di gudang → berapa hemat biayanya**, dengan pemilihan metode yang **bisa dipercaya & dijelaskan** ke user non-teknis.

## 2. Tujuan Produk

1. **[CHANGED]** Memprediksi demand **produk jadi** (SKU) untuk periode mendatang (bulanan) berdasarkan data historis, dengan metode yang dipilih otomatis lewat perbandingan akurasi seluruh metode aktif.
2. **[NEW]** Menurunkan hasil forecast produk menjadi **kebutuhan raw material** melalui BOM (Bill of Material).
3. **[CHANGED]** Memberikan rekomendasi **safety stock**, **buffer stock**, **reorder point**, dan **EOQ (jumlah pesanan ekonomis)** per item material.
4. **[NEW]** Memvalidasi apakah forecast produk **muat kapasitas gudangnya**, per produk (kapasitas isian bebas planner — **[CHANGED 24 Agustus 2026]** bukan turunan luas gudang × dimensi palet).
5. **[NEW]** Mengukur **total biaya persediaan (TIC)** usulan sistem dibanding baseline perusahaan, dan melaporkan **% penghematan**.
6. **[NEW]** Mengevaluasi **kinerja inventory** (service level, fill rate, stock out rate, inventory turnover) untuk skenario baseline vs ForecastIQ.
7. Menjelaskan hasil forecast dalam bahasa natural (bukan angka statistik mentah) agar planner non-teknis memahami dasar keputusan sistem.
8. Memberikan planner kemampuan **override** rekomendasi sistem, dengan alasan & jejak audit yang tercatat penuh.
9. Memberikan visibilitas (dashboard) tentang tren demand, akurasi forecast, biaya, dan status stok.
10. Mengurangi waktu yang dibutuhkan tim PPIC untuk menyiapkan rencana pengadaan, dari manual Excel menjadi otomatis.

## 3. Target Pengguna

| Peran | Kebutuhan Utama |
|---|---|
| Staff/Supervisor PPIC (Planner) | Upload data historis, menjalankan forecast produk, melihat rekomendasi order, override jika perlu |
| Tim Purchasing | Melihat rekomendasi reorder, EOQ, & jumlah pengadaan per material |
| Manajer Produksi/Supply Chain | Melihat dashboard ringkasan, tren, akurasi forecast, **[NEW]** total biaya persediaan & metrik kinerja inventory, dan riwayat override untuk pengambilan keputusan |
| Admin | Mengelola master data **produk, material, dan BOM**, user, **[NEW]** konfigurasi kapasitas gudang per produk, dan konfigurasi sistem (engine aktif, metrik yang ditampilkan) |

## 4. Lingkup (Scope)

### 4.1 Dalam Lingkup (In-Scope) — MVP
- **[CHANGED]** Upload data historis demand **produk jadi** via file **CSV/Excel**, dengan **tiga seri paralel per SKU per periode**: `forecast_existing` (angka forecast perusahaan saat ini), `planning` (rencana produksi), dan `actual` (realisasi). Tiga kolom ini yang memungkinkan sistem membuktikan peningkatan akurasi dibanding metode existing.
- Validasi & pembersihan data (deteksi kolom wajib, format tanggal, nilai kosong/anomali) sebelum diproses.
- **[CHANGED]** Master data **produk** (kode SKU, nama), **material** (kode, nama, satuan, kategori, lead time supplier, MOQ, **[NEW]** dimensi fisik), dan **[NEW] BOM** (produk → material, qty per unit).
- **[CHANGED 23 Nov 2026]** **Comparative Engine**: jalankan **seluruh** metode aktif untuk tiap SKU, hitung MAD/MFE/MSE/MAPE tiap metode via backtest, tampilkan semuanya berdampingan, lalu **sistem memilih metode terbaik** berdasarkan pengujian peramalan (MAD, MFE, MAPE) dan menjelaskan alasannya. Planner tetap bisa mengganti metode per produk. Tanpa klasifikasi kuadran demand. (10 Nov 2026–22 Nov 2026: sistem tidak memilih pemenang, Fase 11.15.)
- **Penjelasan bahasa natural** untuk setiap hasil forecast (metode apa yang dipilih dan mengapa).
- **[NEW] BOM breakdown**: forecast produk × BOM → kebutuhan raw material per periode.
- **[CHANGED]** Perhitungan **safety stock**, **[NEW] buffer stock**, **reorder point**, dan **[NEW] EOQ dinamis** per item material berdasarkan hasil forecast, lead time, MOQ, dan service level yang dikonfigurasi.
- **[NEW] Validasi kapasitas gudang**: kapasitas per produk (isian bebas planner) dibandingkan dengan total qty forecast produk itu — tampil sebagai flag non-blocking, per produk.
- **[NEW] Total biaya persediaan (TIC)**: ordering cost + holding cost, usulan ForecastIQ vs baseline perusahaan, beserta % penghematan.
- **[NEW] Evaluasi kinerja inventory**: service level, fill rate, stock out rate, inventory turnover — dihitung untuk dua skenario (baseline & ForecastIQ).
- **[CHANGED]** **Planner override**: planner dapat mengubah manual hasil forecast atau rekomendasi reorder; wajib menyertakan alasan, tersimpan sebagai revisi (bukan overwrite) dengan audit trail lengkap.
- Dashboard visualisasi: tren aktual vs forecast, status stok per item, daftar item yang perlu segera di-reorder, riwayat override, **[NEW]** ringkasan biaya & metrik inventory, **[NEW]** indikator kapasitas gudang.
- Export hasil forecast & rekomendasi reorder ke Excel/PDF.
- Manajemen user dasar (login, role: Admin/PPIC/Purchasing/Viewer).
- Riwayat/audit trail lengkap: batch upload, hasil forecast per run, dan override.

> **[DROPPED]** Klasifikasi pola demand ADI/CV² (kuadran smooth/erratic/intermittent/lumpy) dan weighted scoring (MASE + guardrail + kecocokan kuadran) **tidak lagi dipakai di jalur aktif**. Kodenya dipertahankan di `backend/app/services/forecasting/legacy/` (tidak dipanggil) sebagai referensi — lihat `RECONCILIATION.md` §Keputusan Terbuka v3.0 poin 2. **[DROPPED]** Jalur forecasting raw material langsung (poin 1) dilepas 4 Agustus 2026: tabel `consumption_history` di-drop dan ingestion hanya menerima `product_code`.

### 4.2 Di Luar Lingkup (Out of Scope) — MVP
- Integrasi langsung ke sistem ERP/database perusahaan (real-time sync) — direncanakan untuk versi berikutnya.
- Multi-tenant/multi-perusahaan (konsep "organization/project" terpisah) — MVP diasumsikan 1 perusahaan/instance.
- Optimasi multi-supplier / negosiasi harga otomatis.
- **[NEW]** Racking/penyimpanan bertingkat di gudang — kapasitas dihitung berbasis footprint lantai saja (`WAREHOUSE_PALLET_NO_RACKING=true`), sesuai batasan masalah thesis.
- Aplikasi mobile native (MVP berbasis web responsive).
- Notifikasi otomatis via WhatsApp/email (fase lanjutan).
- Async job processing (Celery/Redis) — MVP synchronous, ditambahkan hanya jika ada sinyal kebutuhan nyata (volume/waktu proses).

## 5. Functional Requirements

**[NEW]** Alur utama v3.0, untuk membaca urutan FR di bawah:

```
upload demand produk (FR-1) → forecast produk (FR-3)   ← hasil forecast berhenti di sini
  → reorder + buffer + EOQ (FR-4, pakai BOM di memori) → validasi kapasitas gudang (FR-10)
  → TIC & metrik kinerja inventory (FR-11) → dashboard (FR-6) / export (FR-7)
```

Planner override (FR-5) dapat menyentuh dua titik dalam alur ini: hasil forecast dan rekomendasi reorder. (Titik ketiga, kebutuhan material, dihapus 24 Agustus 2026 — lihat FR-9.)

### FR-1 Data Ingestion
- FR-1.1 **[CHANGED]** User dapat mengupload file CSV/Excel berisi data historis demand produk jadi. Kolom wajib: `product_code`, `period`, `actual`; ditambah dua seri opsional `forecast_existing` dan `planning` yang dipakai sebagai pembanding baseline. **[DROPPED]** Format lama berbasis `material_code` **tidak lagi diterima** — upload raw material langsung dilepas dari scope v3.0 (keputusan 4 Agustus 2026, lihat `RECONCILIATION.md`).
- FR-1.2 Sistem memvalidasi format file dan menampilkan error yang jelas jika format tidak sesuai (kolom hilang, tipe data salah, dsb) — sebelum data dipakai untuk forecast.
- FR-1.3 Sistem menampilkan preview data (beberapa baris pertama) sebelum diproses, agar user bisa mengecek hasil parsing.
- FR-1.4 Setiap upload disimpan sebagai `upload_session` dengan riwayat (siapa upload, kapan, jumlah baris, jumlah produk/material terdeteksi).
- FR-1.5 File upload disimpan sementara (temp storage, TTL 1 jam) sampai divalidasi, lalu dipindah ke penyimpanan permanen jika valid.

### FR-2 Master Data: Produk, Material & BOM
- FR-2.1 CRUD master data material: kode, nama, kategori, satuan, lead time supplier (hari), minimum order quantity (MOQ), safety stock manual (opsional override), **[NEW]** dimensi fisik material.
- FR-2.2 Import master data material via Excel/CSV.
- FR-2.3 **[NEW]** CRUD + import master data **produk** (SKU): kode unik, nama. Kode duplikat ditolak dengan `PRODUCT_CODE_EXISTS`.
- FR-2.4 **[NEW]** CRUD + import **BOM**: relasi produk → material dengan qty per unit produk. Referensi produk/material yang tidak ada ditolak dengan `BOM_NOT_FOUND`.
- FR-2.5 **[NEW 2 Okt 2026]** Harga (IDR, opsional, ≥ 0): material punya **harga beli per unit** (`unit_price`); produk punya **satu harga: Harga produk** (`selling_price`). Halaman BOM menampilkan biaya material per unit produk (Σ qty × harga material) berdampingan dengan harga produk sebagai pembanding. *[10 Nov 2026] HPP (`cost_price`) dihapus — lihat RECONCILIATION §"Satu Harga Produk".*
- FR-2.6 **[NEW 2 Okt 2026]** Seluruh master data dikelompokkan dalam satu menu **Master Data**: Produk, Material, BOM, Kapasitas Gudang, Template Biaya.
- FR-2.7 **[NEW 2 Okt 2026]** **Master template biaya**: admin dapat membuat beberapa template, **tepat satu aktif**. Isi template: biaya pesan per pesanan (**S**), biaya simpan per unit per bulan (**H**, diisi manual), daftar **overhead** bulanan (listrik, dll), dan daftar **aset penyimpanan** (pallet, rak, alat handling) dengan harga beli, nilai sisa, umur ekonomis, dan jumlah. Sistem menghitung depresiasi bulanan (garis lurus) dan menampilkan **saran H** = (Σ depresiasi + Σ overhead) ÷ total kapasitas gudang (dus) sebagai referensi. Biaya pembelian material ditampilkan dari harga master material (informasi).

### FR-3 Comparative Selection Engine
> **[CHANGED]** Seluruh FR-3 ditulis ulang. v2.0 memilih metode lewat klasifikasi kuadran + weighted scoring; v3.0 membandingkan langsung akurasi seluruh metode aktif. FR-3.1–3.4 dan FR-3.6 versi v2.0 **[DROPPED]**.

- FR-3.1 **[CHANGED]** Untuk tiap produk, sistem menjalankan **seluruh** metode forecasting yang aktif (tanpa penyaringan berdasarkan pola demand lebih dulu).
- FR-3.2 **[CHANGED]** Tiap metode menjalankan holdout backtest dan melaporkan empat metrik akurasi: **MAD, MFE, MSE, MAPE**. MASE dihitung sebagai metrik tambahan opsional (`COMPUTE_MASE`), tidak dipakai untuk ranking. **[CHANGED 21 Nov 2026]** Metrik pengujian peramalan yang DITAMPILKAN hanya **MAD, MFE, MAPE** (checkbox Pengaturan Forecast); MSE & MASE tetap dihitung & disimpan, tidak ditampilkan.
- FR-3.3 **[CHANGED 23 Nov 2026]** Forecast run **tidak menawarkan pilihan metode**. Sistem menjalankan semua metode aktif dan **memilih SATU metode terbaik untuk seluruh produk di run** (bukan per produk — keputusan user 23 Nov 2026): metrik pengujian (yang dicentang di Pengaturan Forecast) **dirata-rata atas seluruh produk** lalu dinilai dengan **urutan prioritas 1) MAD, 2) MAPE, 3) MFE** — MAD terkecil menang; MAPE menentukan bila MAD seri; |MFE| bila MAD & MAPE seri. Metode terbaik langsung berlaku. Planner tetap bisa **mengganti** metode per produk (atau satu metode untuk semua produk di run) dengan **alasan wajib**, dicatat append-only di audit trail override. Run lama (Fase 11.15) yang metodenya belum dipilih tetap **dilewati** di perencanaan hilir.
- FR-3.4 **[CHANGED 10 Nov 2026]** Seluruh metode yang berhasil dievaluasi disimpan di `candidates_evaluated` (metode + metrik + **deret forecast** + penjelasan) **dan ditampilkan di UI** berdampingan, tanpa diurutkan dan tanpa kolom peringkat. Kolom metrik yang tampil mengikuti checkbox **Pengaturan Forecast** (MAD/MFE/MSE/MAPE, minimal satu). Tiap baris punya aksi "Pilih"; metode yang dipakai ditandai.
- FR-3.5 **[CHANGED 23 Nov 2026]** Sistem menghasilkan penjelasan bahasa natural per metode (karakteristik + interpretasi MAPE) dan, di mode otomatis, **analisis kenapa metode terpilih terbaik**: cara penilaian, nilai & peringkat tiap metrik pengujian dibanding metode lain, arah bias (MFE), interpretasi MAPE (Lewis), dan selisih dengan pembanding terdekat. Bila planner mengganti metode, analisis sistem tetap tampil beserta catatan penggantian & alasan planner.
- FR-3.5a **[NEW 23 Nov 2026, CR v3.7]** Langkah 1 "Forecast" detail run menampilkan hasil **per metode dalam format thesis** (default; tampilan per produk tetap lewat toggle): untuk tiap metode (urutan Random Forest, LSTM, XGBoost, Moving Average, Exponential Smoothing) (a) tabel hasil ramalan varian × bulan + Total, (b) tabel pengujian varian × MAD, MAPE, MFE + baris **Average** (MFE bertanda; catatan "n = x dari y varian" bila ada varian gagal), lalu **analisis pemilihan metode terbaik** untuk seluruh varian (peringkat rata-rata, kesimpulan & alasan, peringatan cakupan, tabel varian → metode dipakai). Tiap tabel bisa disalin (TSV) ke Word/Excel; export forecast menambah sheet "Format Thesis" dengan isi yang sama.
- FR-3.6 **[CHANGED]** Metode yang gagal saat fit/backtest di mode otomatis **dikecualikan dari perbandingan** dan run tetap lanjut dengan metode yang tersisa. Jika **semua** metode gagal → `MODEL_SELECTION_FAILED`. (Fallback berurutan versi v2.0 tidak berlaku — tidak ada urutan skor untuk di-fallback-i.)
- FR-3.7 User dapat melihat metode yang dipakai per item dan (opsional) memicu ulang forecast dengan metode berbeda secara manual.
- FR-3.8 **[CHANGED]** Daftar metode aktif dan metrik yang ditampilkan dikonfigurasi admin lewat master data **Pengaturan Forecast** (menu Master Data → Pengaturan Forecast) tanpa mengubah kode maupun env (Fase 11.2a). Metode aktif = kandidat mode otomatis sekaligus pilihan mode manual; minimal satu metode.
- FR-3.9 **[CHANGED]** **Sebelum menjalankan forecast** (belum generate), user dapat memilih mode: **"Bandingkan Otomatis (Direkomendasikan)"** — sistem membandingkan seluruh metode aktif — atau **memilih metode secara manual** dari daftar metode yang tersedia (Moving Average / Exponential Smoothing / Double Exponential Smoothing Brown / Holt / Random Forest / XGBoost / LSTM) untuk run tersebut.
- FR-3.10 **[CHANGED]** Jika user memilih metode manual, sistem **langsung memakai metode itu** (tanpa perbandingan), tapi tetap menjalankan backtest untuk melaporkan MAD/MFE/MSE/MAPE dan tetap menghasilkan penjelasan bahasa natural — supaya user tetap tahu seberapa akurat pilihannya secara historis.
- FR-3.11 Jika metode manual yang dipilih gagal dijalankan (mis. data tidak cukup untuk metode itu), sistem mengembalikan error yang jelas (`UNSUPPORTED_FORECAST_METHOD` atau `MODEL_SELECTION_FAILED`), bukan diam-diam pindah ke metode lain — karena user sudah memilih secara sadar.

### FR-4 Rekomendasi Reorder, Buffer Stock & EOQ
- FR-4.1 Sistem menghitung safety stock berdasarkan variabilitas demand, lead time, dan target service level (master data Pengaturan Forecast `service_level_pct` sejak Fase 11.4 — bukan env; default 95 → Z ≈ 1.645; 99 → Z ≈ 2.326). σ dan μ demand dihitung **harian** (dikonversi dari periode forecast) karena lead time dalam hari.
- FR-4.2 **[CHANGED 7 Nov 2026]** Sistem menghitung reorder point = (demand rata-rata selama lead time) + safety stock, **ditambah buffer stock** bila rumus `with_buffer` (default) dipilih di Pengaturan Forecast (`rop_formula`: `standard` | `with_buffer`).
- FR-4.3 **[CHANGED 7 Nov 2026]** Sistem menghasilkan **satu** rekomendasi jumlah order sesuai kebijakan di Pengaturan Forecast (`order_qty_policy`): `eoq` (**default sejak 23 Nov 2026**) = kelipatan EOQ terkecil sampai stok ≥ ROP (EOQ belum tersedia → `order_up_to`), atau `order_up_to` = max(MOQ, S − stok) dengan S = ROP + demand selama lead time. Pesan bila stok ≤ ROP.
- FR-4.3a **[NEW 7 Nov 2026]** Titik pesan & qty pesan di tabel Reorder dan Proyeksi Stok (FR-12.8) **identik** untuk stok yang sama — satu sumber rumus. Rekomendasi menyimpan rumus & kebijakan yang dipakai (audit).
- FR-4.4 Sistem menandai item dengan status "Perlu Reorder Segera", "Aman", atau "Overstock".
- FR-4.5 **[CHANGED 30 Okt 2026]** Sistem menghitung **buffer stock** untuk mengantisipasi waste produksi = max(0, faktor waste − 1) × kebutuhan periode, faktor waste = Σ Aktual Pemakaian ÷ Σ Standar Pemakaian (Standar = Output Produksi × BOM) — rincian FR-12.4. ~~Standar − Aktual~~ (selalu 0 saat ada waste, diganti Fase 11.1).
- FR-4.6 **[NEW]** Sistem menghitung **EOQ dinamis** dengan mencari jumlah siklus pemesanan yang meminimalkan total biaya `TC = nS + Σ(Iₜ × H)`, lalu membulatkan ke kelipatan MOQ.
- FR-4.7 **[NEW]** Tiap rekomendasi menyimpan komponen biayanya: `ordering_cost`, `holding_cost`, dan `total_inventory_cost`.
- FR-4.8 **[CHANGED]** Rekomendasi digenerate lewat `POST` dengan `current_stock` dikirim sebagai parameter request (bukan kolom tersimpan), lalu bisa dibaca ulang lewat `GET`.

### FR-5 Planner Override & Audit Trail
- FR-5.1 **[CHANGED]** Planner dapat override manual hasil forecast atau rekomendasi reorder untuk item tertentu. ~~kebutuhan material hasil BOM breakdown (`material_requirement`)~~ **[REMOVED 24 Agustus 2026]** — hasil forecast berhenti di level produk, target override itu ikut dihapus (lihat FR-9).
- FR-5.2 Setiap override wajib menyertakan alasan (tidak boleh kosong — ditolak dengan error jika kosong).
- FR-5.3 Override disimpan sebagai revisi baru (append-only), tidak menghapus/menimpa hasil sistem asli.
- FR-5.4 Riwayat override (siapa, kapan, nilai sebelum/sesudah, alasan) dapat dilihat kembali oleh Admin/Manajer.
- FR-5.5 **[NEW 7 Nov 2026]** Override qty pesan dilakukan dari tabel Reorder (tombol per baris → dialog qty baru + alasan + riwayat). Qty override yang berlaku ditampilkan di samping qty sistem, dipakai Proyeksi Stok skenario usulan sebagai pesanan periode pertama, dan ikut di export. Riwayat tetap lengkap setelah rekomendasi di-generate ulang (dicari per run + material). Override hasil forecast via UI **belum** tersedia (ditunda).

### FR-6 Dashboard & Visualisasi
- FR-6.1 **[CHANGED]** Dashboard ringkasan: jumlah item perlu reorder, akurasi forecast rata-rata (21 Nov 2026: metrik terkecil di antara rata-rata MAD, |MFE|, MAPE, beserta namanya), tren demand total, **[NEW]** total biaya persediaan run terakhir, **[NEW]** indikator kapasitas gudang, **[NEW]** ringkasan metrik inventory per skenario.
- FR-6.2 Grafik tren aktual vs forecast per item, termasuk confidence interval (lower/upper).
- FR-6.3 Tabel status stok seluruh item dengan filter/sort (kategori, status, urgensi).
- FR-6.4 Tampilan riwayat override per item.
- FR-6.6 **[NEW CR v3.6]** Alur layar forecast: **Forecast** (`/forecast`, daftar run) → **Forecast baru** (wizard: data demand → produk & parameter → generate) → **Detail run** (`/forecast/runs/{id}`, bisa dibuka ulang/refresh) dengan stepper *Forecast → Metode terbaik → Perencanaan → Evaluasi inventory → Reorder & gudang* (langkah Evaluasi ditambah 23 Nov 2026, FR-12.12). Langkah terkunci menampilkan prasyaratnya (+ tombol ke langkah prasyarat). Tiap langkah memakai header seragam (judul, deskripsi, aksi di kanan) dan navigasi bawah **Kembali / Lanjut** (Lanjut disembunyikan bila langkah berikutnya terkunci; 23 Nov 2026). Hasil per produk = tabel ringkasan (filter/search) + panel detail (Ringkasan · Perbandingan metode · Faktor · Angka); grafik menampilkan histori aktual → forecast. Dashboard: KPI (akurasi = metrik MAD/MFE/MAPE rata-rata terkecil, material perlu reorder, service level α, TIC + penghematan), kartu run terakhir + link detail, bar status reorder, kinerja inventory per scope, produk melebihi kapasitas, daftar "Butuh perhatian".
- FR-6.5 **[NEW]** Widget ringkasan biaya (TIC usulan vs baseline + % penghematan) dan tabel metrik kinerja inventory, tampil di halaman hasil forecast setelah rekomendasi reorder dihitung.

### FR-7 Export & Laporan
- FR-7.1 Export hasil forecast & rekomendasi reorder ke Excel. **[NEW]** Kolom `buffer_stock`, `eoq_qty`, `ordering_cost`, `holding_cost`, `total_inventory_cost` ditambahkan **setelah** kolom lama, agar file yang sudah dipakai downstream tidak berubah posisi kolomnya.
- FR-7.1a **[NEW 23 Nov 2026, CR v3.7]** Export forecast (Excel) menambah sheet **"Format Thesis"** (per metode: hasil ramalan, pengujian + Average; lalu analisis metode terbaik). Sheet "Forecast" lama tidak berubah.
- FR-7.2 Export laporan ringkasan ke PDF.

### FR-8 User Management
- FR-8.1 Login dengan role: Admin, PPIC (Planner), Purchasing, Viewer.
- FR-8.2 Role menentukan akses. Akses yang ditolak karena role mengembalikan `AUTH_FORBIDDEN` (403). Matriks final (CR v3.5, keputusan 20 Nov 2026; ✅ tulis · 👁 baca · ❌ tidak ada akses — Admin = superset PPIC):

  | Modul / aksi | Admin | PPIC | Purchasing | Viewer |
  |---|:-:|:-:|:-:|:-:|
  | Master data: produk, material, BOM, komponen material, kapasitas gudang, template biaya (CRUD + import) | ✅ | 👁 | 👁 | 👁 |
  | Pengaturan Forecast | ✅ | 👁 | 👁 | 👁 |
  | Variabel eksternal — definisi (CRUD, hapus nilai) | ✅ | 👁 | 👁 | 👁 |
  | Variabel eksternal — import nilai bulanan (+ dry-run) | ✅ | ✅ | 👁 | 👁 |
  | Upload demand | ✅ | ✅ | ❌ | ❌ |
  | Import stok ERP & pemakaian aktual | ✅ | ✅ | ❌ | ❌ |
  | Jalankan forecast run, pilih metode, override forecast & qty reorder | ✅ | ✅ | ❌ | ❌ |
  | Generate reorder / plan / proyeksi stok, adjust kapasitas | ✅ | ✅ | ❌ | ❌ |
  | Lihat run, reorder, kedatangan material, proyeksi, metrik, biaya, dashboard, audit trail | ✅ | ✅ | ✅ | ✅ |
  | Export (xlsx/pdf) & download template | ✅ | ✅ | ✅ | ✅ |
  | Manajemen User (daftar, tambah, ubah role, nonaktifkan) — CR v3.7 | ✅ | ❌ | ❌ | ❌ |

- FR-8.3 Visibilitas run (MVP, single-tenant): **semua run terlihat semua role** — Purchasing melihat reorder & kedatangan material dari run buatan PPIC (user story #5). Yang dibatasi hanya aksi tulis (FR-8.2); pelaku tetap tercatat (`user_id`). Post-MVP: run berstatus "Final/Disetujui" (`DRAFT`/`FINAL`) yang menjadi default tampilan Purchasing & Viewer.
- FR-8.4 Manajemen User (CR v3.7, 21 Nov 2026) — halaman `/users`, khusus Admin: daftar user; tambah user (email + nama + role; akun login/password tetap dibuat di Supabase Auth dengan email yang sama); ubah role; nonaktifkan/aktifkan (user tidak dihapus karena riwayat run/override menyimpan pelakunya). Admin tidak bisa menurunkan role atau menonaktifkan dirinya sendiri, sehingga selalu ada minimal satu admin. Perubahan role/status berlaku saat user login berikutnya.

### FR-9 BOM Breakdown & Kebutuhan Material **[REMOVED 24 Agustus 2026]**
> **Dibatalkan.** Hasil forecast adalah **produk**, titik — tidak ada entitas kebutuhan material yang tersimpan per run. Tabel `material_requirements`, endpoint `GET /forecast/runs/{run_id}/material-requirements`, dan target override `material_requirement` dihapus (lihat `RECONCILIATION.md` §"Forecast produk-only").

- ~~FR-9.1 Sistem menurunkan hasil forecast produk menjadi kebutuhan raw material per periode.~~ **[REMOVED]**
- ~~FR-9.2 Hasil breakdown disimpan sebagai `material_requirements` per forecast run.~~ **[REMOVED]**
- ~~FR-9.3 Produk tanpa BOM: forecast tetap tersimpan, breakdown dilewati.~~ **[REMOVED]** — tidak relevan lagi karena forecast tak pernah menyentuh BOM.

> BOM tetap ada sebagai **master data** dan tetap dipakai FR-4 (reorder/EOQ) & FR-11 (biaya) lewat perhitungan di memori, bukan lewat tabel turunan per run.

### FR-10 Validasi Kapasitas Gudang **[NEW, redesain 24 Agustus 2026]**
- FR-10.1 Admin dapat mengatur kapasitas gudang **per produk**: satu baris per produk, `capacity_qty` diisi bebas oleh planner (unit sama dengan unit produk) — **bukan** diturunkan dari luas gudang atau dimensi palet. Satu produk maksimal satu baris (`WAREHOUSE_CONFIG_EXISTS` bila duplikat). Setiap baris juga punya `uom` (satuan) isian bebas teks — **tidak ada tabel master UOM**.
- FR-10.2 Sistem membandingkan, per produk yang dikonfigurasi: kebutuhan = total qty forecast produk itu di satu run, terhadap `capacity_qty` konfigurasinya.
- FR-10.3 Produk tanpa konfigurasi kapasitas, atau tanpa forecast COMPLETED di run itu, dilewati (tak bisa dibandingkan) — tidak menggagalkan validasi produk lain.
- FR-10.4 Hasil validasi tampil sebagai **flag non-blocking**, per produk (muat / tidak muat) di halaman hasil forecast — sistem tidak menolak rekomendasi, hanya memberi peringatan agar planner bisa menyesuaikan. Flag agregat run = True hanya bila SEMUA produk yang dibandingkan muat.
- FR-10.5 Belum ada konfigurasi kapasitas sama sekali menghasilkan `WAREHOUSE_CONFIG_NOT_FOUND`, bukan diam-diam memakai angka default.
- FR-10.6 **[NEW 2 Okt 2026]** Kapasitas diinput dalam **pallet**, **dus**, atau **kombinasi** keduanya (`dus_per_pallet` per baris). Bila unit produk bukan dus/karton/box, planner mengisi `pcs_per_dus`. Sistem menghitung `capacity_qty` (unit produk) dari input tersebut; FR-10.2–10.4 tidak berubah. Ini menggantikan isian `capacity_qty`/`uom` bebas di FR-10.1.
- FR-10.7 **[NEW 19 Nov 2026]** **Loop kapasitas → adjust SS & Buffer**: bila stok akhir proyeksi (skenario usulan) suatu grup material melebihi kapasitas di periode mana pun, sistem **mengusulkan** penurunan service level SS per grup (99 → 98 → 97 → 95 → 92,5 → 90 %, batas bawah 90%), lalu pemotongan Buffer proporsional, dengan mengulang tahap 2 (MRP) → 3 (proyeksi). Planner **menerima usulan atau mengisi SS/Buffer custom** (alasan wajib), lalu perencanaan dijalankan ulang. Adjust disimpan per run (append-only, bisa dikembalikan ke nilai sistem), tidak mengubah master data; skenario baseline tidak di-adjust; α efektif ditampilkan. Bila tetap tidak muat → status *infeasible* + penyebab (stok awal / kedatangan / MOQ / cycle stock). Tetap flag, bukan blok (FR-10.4).

### FR-11 Total Biaya & Evaluasi Kinerja Inventory **[NEW]**
- FR-11.1 Sistem menghitung **TIC (Total Inventory Cost)** = ordering cost + holding cost, untuk dua skenario: **usulan ForecastIQ** (dari rekomendasi tersimpan) dan **baseline perusahaan** (dari seri `planning`, lewat jalur BOM → EOQ yang sama agar perbandingannya simetris).
- FR-11.2 Sistem melaporkan **% penghematan** = (TIC baseline − TIC usulan) ÷ TIC baseline × 100.
- FR-11.3 **[CHANGED 7 Nov 2026]** Sistem menghitung empat metrik kinerja inventory per skenario (`baseline` dan `forecastiq`): **service level (α)** = 1 − stock out rate (berbasis periode), **fulfilment rate (β)** = 1 − Σ kekurangan ÷ Σ demand (berbasis qty; field API `fill_rate`), **stock out rate** = periode kekurangan ÷ jumlah periode (berbasis periode, bukan qty), dan **inventory turnover**. Definisi sama untuk level produk dan material. Bila thesis mendefinisikan stock out rate berbasis qty, ditambahkan sebagai opsi — bukan mengganti definisi diam-diam.
- FR-11.4 Definisi rumus keempat metrik tidak tersedia di sumber thesis; definisi standar yang dipakai disepakati bersama user dan dicatat di `RECONCILIATION.md` §Fase 7 agar bisa dipertanggungjawabkan.
- FR-11.5 **[NEW 2 Okt 2026]** S & H untuk EOQ/TIC diambil dari **template biaya aktif** (FR-2.7); bila belum ada template aktif, memakai nilai default env seperti sebelumnya. Ringkasan biaya menampilkan sumbernya (template/env) dan **biaya pembelian material** sebagai informasi — **tidak** dijumlahkan ke TIC.

### FR-12 Alur Perencanaan Persediaan Material (thesis v3.2) **[NEW 30 Okt 2026]**
- FR-12.1 Master data **Pengaturan Forecast** (admin): **[CHANGED 10 Nov 2026]** metrik pengujian (checkbox MAD/MFE/MAPE, default semua — ditampilkan **dan** menjadi kriteria metode terbaik sejak 23 Nov 2026), metode aktif, grid α ES (default thesis 0,01/0,05/0,15/0,2/0,8/0,95/0,99, dipilih by MAD), grid search ML, cap outlier IQR, target service level (95/99%), metode EOQ (klasik/dinamis), **[NEW 7 Nov 2026]** rumus titik pesan & kebijakan qty pesan (FR-4.2/4.3). **Tidak ada pengaturan metode di env.**
- FR-12.2 Hasil forecast menampilkan **3 kolom peringkat** (MAD, |MFE|, MAPE), label interpretasi MAPE (Lewis), α terpilih, dan **feature importance** RF/XGBoost.
- FR-12.3 Master data **Variabel Eksternal** dinamis (musim, cuaca/temperatur, harga, promo/event, …): tipe numerik/flag, cakupan global/per produk, toggle aktif; nilai per periode di-upload. RF/XGBoost memakai variabel aktif yang nilainya lengkap untuk histori + horizon. CR v3.4: hasil forecast menampilkan variabel yang dipakai / di-drop beserta alasannya; halaman variabel menampilkan kolom Kelengkapan; import menerima format lebar (sesuai sheet Excel) + validasi dulu (dry-run) + template unduhan.
- FR-12.4 **Buffer stock** = max(0, Σaktual ÷ Σstandar − 1) × kebutuhan periode, dari upload pemakaian aktual (standar = output produksi × BOM).
- FR-12.5 **BOM multi-level**: komponen material (mis. Preform ← Bottle) sebagai informasi level 2; siklus ditolak.
- FR-12.6 **[CHANGED 23 Nov 2026]** Dasar EOQ = **total kebutuhan material** (MRP + safety stock + buffer stock; SS + B dibagi rata ke tiap periode), untuk usulan maupun baseline. **EOQ klasik** √(2AS/iC) per material bila harga & i (%) tersedia (i diturunkan otomatis dari biaya simpan tahunan ÷ rata-rata nilai persediaan, bisa di-override di template biaya); selain itu EOQ dinamis dengan status per item.
- FR-12.7 **[CHANGED 20 Nov 2026] Stok ERP & kedatangan**: upload snapshot stok. Stok untuk reorder = snapshot terakhir (`current_stock` request jadi fallback). Kedatangan **tidak lagi diinput/diupload** — dihitung sistem dari ROP (FR-12.8) dan ditampilkan read-only di halaman **Kedatangan Material** (`/material-arrivals`, pilih forecast run): periode tiba, material, stok sebelum pesan, ROP, qty tiba, kebijakan qty.
- FR-12.8 **Kapasitas gudang material** (pallet → CTN → pcs) + **proyeksi stok** per periode: stok akhir = stok awal + kedatangan − pemakaian (**[CHANGED 20 Nov 2026]** kedatangan = pesanan hasil ROP: kebijakan qty pesan FR-4.3 bila stok sebelum pesan ≤ ROP, diasumsikan tiba di periode yang sama — tidak digeser lead time); utilisasi stok awal & akhir; dua skenario (forecast vs planning).
- FR-12.9 **Evaluasi material**: fulfilment rate (β)/service level (α), stockout rate, turnover, **inventory days**, **shortage cost** (qty produk tak terpenuhi × harga produk).
- FR-12.10 Tombol **Jalankan perencanaan** menjalankan tahap 2→4 berurutan (`POST /forecast/runs/{id}/plan`).
- FR-12.12 **[NEW 23 Nov 2026]** Langkah stepper baru **"4. Evaluasi usulan inventory"** setelah Perencanaan (Reorder bergeser jadi langkah 5 "Reorder & gudang"): ringkasan existing (planning) vs usulan ForecastIQ — fulfilment rate (β, service level), service level (α), stockout rate, inventory turnover (rata-rata material), ordering cost, holding cost, shortage cost, TIC & % penghematan — dengan selisih dan label lebih baik/buruk; rincian per material; kartu biaya & tabel metrik per produk/material dipindah ke langkah ini.
- FR-12.11 **[NEW 23 Nov 2026]** Langkah "3. Perencanaan persediaan" di `/forecast/runs/{id}` **menampilkan perhitungan** tiap tahap dalam tab: (1) MRP per bulan per material (forecast × BOM) + total horizon; (2) safety stock (μ, Σ pemakaian aktual & standar, periode historis, σ harian = (Σ aktual − Σ standar) ÷ (periode × 30) — fallback σ forecast bila tanpa data pemakaian, L, Z/service level) & buffer stock (faktor waste); (3) total kebutuhan = Σ MRP + SS + buffer; (4) EOQ (A, S, i·C/H, EOQ hitung, MOQ, EOQ dipakai) + kebijakan inventory (rumus ROP, kebijakan qty pesan, order-up-to, biaya pesan/simpan/TIC); (5) ROP (μ harian × L + SS [+ B]) + jadwal pesan/kedatangan dari proyeksi; (6) kapasitas & utilisasi gudang **per grup material** (kedatangan = jadwal ROP, qty = kebijakan qty pesan — default kelipatan EOQ; peringatan bila admin memilih order-up-to); (7) simulasi stok in/out tanpa utilisasi. Angka hasil dibaca dari backend; rekomendasi lama tanpa input perhitungan menampilkan "—" + ajakan jalankan ulang.
- FR-12.12 **[CHANGED 7 Des 2026]** Biaya pesan, biaya simpan, dan i (%) per tahun di rincian perencanaan dihitung dari **rumus**, bukan isian manual template biaya: biaya pesan = total kebutuhan (MRP + SS + buffer) × harga beli master material; biaya simpan = stok akhir (SS + buffer) × tarif overhead gudang (saran H ÷ pcs per dus) per periode; i (%) = biaya simpan setahun ÷ biaya pembelian. Harga beli 0 → hanya biaya simpan (overhead) yang dihitung. EOQ tidak dihitung — qty pesan = total kebutuhan (order-up-to); tab 4 menjadi "Biaya & kebijakan". Langkah run "Reorder & gudang" disembunyikan — pipeline berakhir di "4. Evaluasi inventory".
- FR-12.12 **[CHANGED 13 Des 2026]** Inventory turnover di langkah "4. Evaluasi usulan inventory" (ringkasan & rincian per material) ditampilkan dalam **hari** (`inventory_days` = rata-rata persediaan ÷ rata-rata pemakaian per hari, definisi thesis) dan **makin kecil makin baik**; rasio kali (×) tidak ditampilkan di langkah ini.

## 6. Metode Forecasting yang Didukung

**[CHANGED]** Daftar metode diganti total mengikuti Bab III thesis: dua baseline konvensional + tiga metode machine learning, semuanya dibandingkan secara langsung.

| Kategori | Metode | Catatan | Status |
|---|---|---|---|
| Baseline konvensional | Moving Average | Window diatur di Pengaturan Forecast (`ma_window`, default 3, 1–12) | MVP |
| Baseline konvensional | Exponential Smoothing | Pembanding klasik untuk metode ML | MVP |
| Baseline konvensional | Double Exponential Smoothing (Brown) | **[NEW 13 Des 2026]** Satu parameter α; menangkap tren (SES proyeksinya flat). Kode `des_brown` | Aktif bila dicentang |
| Baseline konvensional | Double Exponential Smoothing (Holt) | **[NEW 13 Des 2026]** Dua parameter α & β (grid β = grid α). Kode `des_holt` | Aktif bila dicentang |
| Machine Learning | Random Forest | Regressor atas fitur lag | MVP |
| Machine Learning | XGBoost | Regressor atas fitur lag | MVP |
| Machine Learning | LSTM | Butuh histori lebih panjang (`LSTM_MIN_PERIODS`, default 24) dan TensorFlow | MVP — TensorFlow aktif di `requirements.txt` sejak 24 Nov 2026 (Python ≤ 3.13: image & CI). Bila gagal (mis. TF tak terpasang), LSTM tetap tampil di hasil run dengan status gagal + alasannya |
| **[DROPPED]** Legacy v2.0 | ETS, ARIMA, LightGBM, Croston/SBA, Prophet | Dipindah ke `engines/legacy/`, tidak terdaftar di `MODEL_REGISTRY` (tidak muncul di Pengaturan Forecast). **Tidak dihapus** — kandidat reuse untuk forecasting raw material intermittent di luar scope thesis | Nonaktif |
| Post-MVP | SARIMA, Holt-Winters, Theta, TBATS, N-HiTS, TFT | Musiman kompleks / long-horizon multivariate | Post-MVP |

Sistem menjalankan **seluruh metode aktif** untuk tiap SKU, menghitung **MAD/MFE/MSE/MAPE** lewat backtest, lalu menampilkan semuanya berdampingan dan memilih satu metode terbaik untuk keseluruhan SKU berdasarkan rata-rata pengujian seluruh SKU beserta analisis alasannya (planner tetap bisa mengganti; 23 Nov 2026) — bukan satu metode yang dipaksakan untuk semua item, dan bukan pula penyaringan kandidat berdasarkan klasifikasi pola demand lebih dulu.

> **Konsekuensi biaya komputasi [CHANGED]:** menjalankan semua metode selalu lebih mahal daripada menyaring kandidat dulu seperti v2.0. Ini trade-off yang disengaja — metodologi thesis menuntut perbandingan langsung antar metode agar klaim akademiknya bisa dipertanggungjawabkan. Timeout per engine (`ENGINE_TIMEOUT_SECONDS` 45 detik; LSTM 120 detik) yang menjaga satu metode lambat tidak memblokir seluruh run.

## 7. Non-Functional Requirements

- **Usability**: Interface mudah digunakan oleh staff PPIC yang terbiasa dengan Excel; hasil forecast disertai penjelasan bahasa natural, bukan hanya angka statistik.
- **Performance**: **[CHANGED]** Forecasting run untuk ratusan SKU selesai dalam hitungan detik–menit; timeout per engine (`ENGINE_TIMEOUT_SECONDS` 45 detik, `LSTM_ENGINE_TIMEOUT_SECONDS` 120 detik) dan timeout run (`FORECAST_TIMEOUT_SECONDS` 180 detik) agar satu item/metode bermasalah tidak memblokir seluruh run.
- **Reliability**: Validasi data ketat; kegagalan satu engine tidak boleh menggagalkan seluruh proses seleksi (exclude & lanjut dengan metode yang tersisa). **[NEW]** Produk tanpa BOM tidak menggagalkan forecast run — breakdown material untuk produk itu saja yang dilewati.
- **Security**: Autentikasi JWT (Supabase Auth), role-based access control, file upload divalidasi (tipe, ukuran maksimum).
- **Scalability**: Registry/Factory pattern untuk model engine — metode baru bisa ditambah tanpa mengubah orchestrator/endpoint/test yang sudah ada.
- **Auditability**: Setiap upload, forecast run, dan override tercatat lengkap (siapa, kapan, versi data, alasan).
- **Data & Model Integrity**: Data historis asli tidak pernah dimodifikasi secara silent; hasil forecast/override tidak pernah di-overwrite, selalu sebagai entri baru.
- **Testability**: **[CHANGED]** Seluruh logic inti (metrik evaluasi, tiap engine, reorder/EOQ, kapasitas gudang, TIC, metrik inventory) dikembangkan dengan TDD dan coverage minimum sesuai `AGENTS.md`. Rumus yang punya konsekuensi angka (EOQ, TIC, kapasitas gudang per produk, 4 metrik inventory) diverifikasi manual di test, bukan hanya di-snapshot.

## 8. Asumsi & Batasan

- Data historis minimal 12 periode (`BACKTEST_MIN_PERIODS`, default 12) agar backtesting bermakna; di bawah itu → error `INSUFFICIENT_DATA` sebelum backtest dijalankan (fail fast). **[NEW]** LSTM menuntut minimal 24 periode (`LSTM_MIN_PERIODS`).
- **[NEW]** Periode data adalah **bulanan** (mengikuti data thesis), bukan harian.
- Format file upload mengikuti template kolom wajib yang disediakan sistem.
- **[NEW]** Kapasitas gudang dihitung berbasis **footprint lantai tanpa racking** (`WAREHOUSE_PALLET_NO_RACKING=true`) — penyimpanan bertingkat tidak diperhitungkan, sesuai batasan masalah thesis.
- **[NEW]** `DEFAULT_ORDERING_COST` dan `DEFAULT_HOLDING_COST_RATE` default 0 — angka biaya riil harus diisi user, jika tidak maka TIC & EOQ tidak bermakna secara ekonomis (hasilnya nol, bukan salah).
- **[NEW]** Baseline pembanding adalah seri `planning` perusahaan; kalau kolom itu tidak diisi saat upload, perbandingan TIC dan metrik inventory skenario `baseline` tidak bisa dihitung.
- MVP tidak terhubung real-time ke ERP — proses berbasis upload manual berkala.
- MVP diasumsikan 1 perusahaan/instance (bukan multi-tenant SaaS) — lihat "Keputusan Terbuka" di `RECONCILIATION.md`.
- Forecasting dijalankan synchronous untuk MVP; async processing (Celery/Redis) hanya ditambahkan jika ada sinyal kebutuhan nyata.

## 9. Metrik Keberhasilan (Success Metrics)

- **[NEW]** **Akurasi ForecastIQ lebih baik daripada forecast eksisting perusahaan** — MAPE metode terpilih dibandingkan langsung dengan MAPE kolom `forecast_existing` atas `actual` yang sama. Ini metrik keberhasilan utama v3.0 karena jadi klaim inti thesis.
- **[NEW]** **% penghematan total biaya persediaan** (TIC usulan vs TIC baseline) positif dan konsisten lintas periode.
- **[NEW]** Seluruh rekomendasi pengadaan **muat dalam kapasitas gudang** — jumlah run dengan flag "tidak muat" menurun setelah planner menyesuaikan.
- **[CHANGED]** Metrik kinerja inventory skenario ForecastIQ lebih baik dari baseline: service level & fill rate naik, stock out rate turun, inventory turnover (hari) turun.
- Pengurangan kejadian stockout raw material minimal 30% dalam 3 bulan penggunaan.
- Pengurangan waktu penyusunan rencana pengadaan dari manual Excel (berjam-jam) menjadi < 30 menit.
- Tingkat kepercayaan planner terhadap sistem (diukur dari frekuensi override — target: override menurun seiring waktu karena planner makin percaya, bukan karena dipaksa).

## 10. Contoh User Stories

1. **[CHANGED]** Sebagai **Planner PPIC**, saya ingin mengupload data demand produk bulan lalu (banyak SKU sekaligus, berikut angka forecast & planning yang kami pakai sekarang) dalam satu file CSV, agar sistem otomatis memproses forecast tanpa saya hitung manual per item **dan bisa menunjukkan apakah hasilnya lebih akurat dari cara kami sekarang**.
2. Sebagai **Planner PPIC**, saya ingin melihat preview & validasi data sebelum diproses, agar saya bisa memperbaiki data yang salah lebih dulu.
3. Sebagai **Planner PPIC**, saya ingin membaca penjelasan bahasa natural kenapa sistem memilih metode tertentu untuk suatu item, agar saya bisa menilai apakah masuk akal sebelum dipakai untuk keputusan pengadaan.
4. Sebagai **Planner PPIC**, saya ingin bisa override rekomendasi sistem untuk item tertentu (mis. karena ada informasi dari lapangan yang sistem tidak tahu), dengan mencatat alasannya.
5. Sebagai **Tim Purchasing**, saya ingin melihat daftar material yang perlu segera di-reorder beserta jumlah rekomendasinya, agar saya bisa langsung membuat PO.
6. Sebagai **Manajer**, saya ingin melihat dashboard akurasi forecast dan riwayat override, agar saya bisa menilai keandalan sistem dan pola judgment planner dari waktu ke waktu.
7. **[CHANGED]** Sebagai **Admin**, saya ingin mengatur lead time & MOQ per material, BOM per produk, **[NEW]** kapasitas gudang per produk (angka bebas), serta daftar metode aktif dan metrik yang ditampilkan, agar perhitungan reorder point, kapasitas, dan perbandingan model sesuai kondisi riil.
8. **[CHANGED]** Sebagai **Planner PPIC**, saya ingin bisa memilih sendiri metode forecasting (mis. paksa pakai XGBoost) sebelum generate, karena saya sudah tahu dari pengalaman metode mana yang biasanya cocok untuk item tertentu — tanpa harus menunggu hasil perbandingan otomatis dulu baru override.
9. **[NEW]** Sebagai **Planner PPIC**, saya ingin melihat kebutuhan raw material yang otomatis diturunkan dari forecast produk lewat BOM, agar saya tidak perlu menghitung sendiri berapa bahan yang dibutuhkan untuk memenuhi rencana produksi.
10. **[NEW]** Sebagai **Manajer Gudang**, saya ingin diperingatkan kalau rekomendasi pengadaan tidak muat di gudang, agar saya bisa menyesuaikan jadwal pengiriman sebelum barang terlanjur datang dan menumpuk di lorong.
11. **[NEW]** Sebagai **Manajer Supply Chain**, saya ingin melihat berapa total biaya persediaan usulan sistem dibanding cara kami sekarang, agar saya punya angka konkret untuk membenarkan perubahan cara kerja ke manajemen.
12. **[NEW]** Sebagai **Planner PPIC**, saya ingin melihat metrik mana saja yang dipakai membandingkan kelima metode dan berapa nilainya, agar saya bisa menilai apakah selisih akurasinya cukup berarti — bukan sekadar menerima "sistem memilih X".

## 11. Roadmap Setelah MVP (Future Considerations)

- Integrasi langsung ke ERP/database perusahaan (real-time atau scheduled sync).
- Notifikasi otomatis (email/WhatsApp) saat item mencapai reorder point.
- **[NEW]** Jalur forecasting raw material langsung (untuk perusahaan tanpa BOM lengkap, atau item berpola intermittent) — dilepas dari v3.0 pada 4 Agustus 2026. Menghidupkannya lagi **bukan sekadar mengaktifkan metode di Pengaturan Forecast**: butuh tabel histori raw material baru (`consumption_history` sudah di-drop di `c9d0e1f2a3b4`), mode ingestion `material_code`, dan jalur forecast/reorder level material. Engine legacy di `legacy/` masih ada sebagai titik awal.
- **[NEW]** Racking / penyimpanan bertingkat dalam perhitungan kapasitas gudang.
- Multi-lokasi/gudang, multi-tenant (organization/project) untuk dijual sebagai SaaS ke banyak perusahaan.
- Engine tambahan: SARIMA, Holt-Winters, TBATS, NeuralProphet, dan tier enterprise (N-HiTS/TFT).
- Async job processing (Celery/Redis) bila volume data/waktu proses sudah menuntutnya.

**[DROPPED] dari roadmap — sudah terimplementasi di v3.0:** forecasting demand produk jadi + backward calculation via BOM (FR-3/FR-9), XGBoost & LSTM (§6).

---
*Dokumen ini adalah living document. Lihat `RECONCILIATION.md` untuk histori keputusan: §"Rekonsiliasi v3.0" untuk alasan pivot metodologi, §"Rekonsiliasi v3.1" untuk keputusan migrasi kode existing.*

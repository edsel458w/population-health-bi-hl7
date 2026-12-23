# Population Health Dashboard: Diabetes Surveillance (HL7 v2.5.1 & HL7 FHIR R4)

Proyek **IFB-353 Basis Data Lanjut — Module 13: Analytics & BI Integration** yang mengintegrasikan **SuiteCRM (PRM)**, **MySQL (`suitecrm_db`)**, **Microsoft Power BI**, dan **Web Dashboard Interaktif** untuk memantau tren penyakit diabetes lintas provinsi di Indonesia sesuai konteks studi kasus **Kementerian Kesehatan**.

Data klinis telah distandardisasi secara semantik mengikuti **HL7 v2.5.1** (`PID`, `PV1`, `DG1`, `OBX`, `FT1`) dan **HL7 FHIR R4** (`Patient`, `Encounter`, `Condition`, `Observation`, `Claim`) dengan anonimisasi ketat (**tanpa mengekspos `PID-5` / nama pasien**).

---

## Arsitektur Sistem End-to-End

```mermaid
flowchart LR
    CRM["SuiteCRM (PRM)<br/>contacts & accounts"] --> DB["MySQL suitecrm_db<br/>5 Tabel HL7 v2.5.1<br/>(PID, PV1, DG1, OBX, FT1)"]
    DB --> VIEW["Anonymized BI View<br/>vw_hl7_kemenkes_diabetes<br/>(Tanpa PID-5)"]
    DB --> BRIDGE["Semantic Bridge View<br/>vw_suitecrm_to_hl7_bridge"]
    VIEW --> PBI["Microsoft Power BI Desktop<br/>hl7_diabetes_bi.pbix"]
    VIEW --> API["Live API (Python / PHP)<br/>JSON • CSV • FHIR R4 • HL7 v2.5.1"]
    API --> WEB["Web Dashboard Interaktif<br/>dashboard_diabetes_hl7.html"]
```

---

## Struktur File Repository

| File | Deskripsi |
| :--- | :--- |
| `module13_hl7_diabetes_bi.sql` | Skema 5 tabel HL7 v2.5.1 di `suitecrm_db`, 120 record data (Jan 2025 – Des 2026), view anonimisasi `vw_hl7_kemenkes_diabetes`, dan view jembatan `vw_suitecrm_to_hl7_bridge`. |
| `hl7_diabetes_bi.csv` | Snapshot dataset hasil export view yang sinkron 100% dengan MySQL (termasuk kode HL7 Table 0078: `N`, `H`, `HH`). |
| `hl7_diabetes_bi.pbix` | Laporan **Microsoft Power BI Desktop** (halaman `Diabetes Surveillance`, kanvas `1920×1080`, terkoneksi langsung ke MySQL `suitecrm_db`). |
| `dashboard_diabetes_hl7.html` | Portal **Web Dashboard Interaktif** (*standalone*, mendukung mode **Live MySQL** dan *fallback* **Snapshot Offline**). |
| `server_bi_live.py` | Server lokal Python (`pymysql`, port `8050`) penyedia endpoint JSON, CSV, HL7 FHIR R4, dan HL7 v2.5.1 `ORU^R01`. |
| `api_diabetes.php` | Alternatif backend native **PHP 8+ (PDO)** untuk dijalankan melalui Laragon Apache. |
| `db_config.example.json` | Template konfigurasi database & URL integrasi (salin menjadi `db_config.json`). |
| `start_live_dashboard.bat` | *Launcher* 1 klik untuk menjalankan server live Python dan membuka browser otomatis. |
| `.gitignore` | Mengecualikan kredensial (`db_config.json`), file sementara, duplikat CSV, dan materi referensi kuliah. |

---

## Standardisasi Semantik HL7 v2.5.1 & HL7 FHIR R4

| Entitas SuiteCRM (CRM Generik) | Segmen HL7 v2.5.1 | Resource HL7 FHIR R4 | Terminologi & Kode Standar |
| :--- | :--- | :--- | :--- |
| `contacts` (`last_name` = MRN) | `PID` (`PID-3`, `PID-7`, `PID-8`, `PID-11`) | `Patient` *(tanpa `name`)* | HL7 Table 0001 (`M/F/O/U`), Identifier MRN |
| `accounts` (RS) / Kunjungan | `PV1` (`PV1-2`, `PV1-3`, `PV1-19`, `PV1-44`) | `Encounter` (`AMB/IMP/EMER`) | HL7 Table 0004 (`O/I/E`), `v3-ActCode` |
| Diagnosa Klinis | `DG1` (`DG1-2`, `DG1-3`, `DG1-4`, `DG1-6`) | `Condition` | ICD-10 (`I10`: `E10.9`, `E11.9`, `E11.65`), Table 0052 (`F`) |
| Hasil Lab HbA1c | `OBX` (`OBX-2/3/5/6/7/8/11`) | `Observation` | LOINC `4548-4`, UCUM `%`, Table 0125 (`NM`), Table 0078 (`N/H/HH`), Table 0085 (`F`) |
| Transaksi / Biaya Perawatan | `FT1` (`FT1-6`, `FT1-11`) | `Claim` | HL7 Table 0017 (`CG`), ISO-4217 (`IDR`) |

> **Pemetaan HL7 Table 0078 (`obx_8_abnormal_flag`):** `N` = Normal/Low (`< 6,5%`), `H` = High/Medium (`6,5% – 8,0%`), `HH` = Critical High/High (`> 8,0%`). Atribut `pid_5_patient_name` sengaja tidak diekspos ke view BI, FHIR `Patient`, maupun pesan `ORU^R01` untuk menjaga privasi pasien.

---

## Penjelasan Visualisasi Dashboard

Baik **Power BI (`hl7_diabetes_bi.pbix`)** maupun **Web Dashboard (`dashboard_diabetes_hl7.html`)** menampilkan komponen analitik yang selaras:

### 1. Kartu KPI Utama (4 Metrik)
* **Total Pasien Aktif:** **120** pasien (2025: 51 pasien; 2026: 69 pasien atau **+35,3% YoY**).
* **Rata-rata HbA1c (%):** **8,42%** *(di atas target kontrol klinis `< 7,0%`)*.
* **Rata-rata Biaya Perawatan (IDR):** **Rp 4.197.167** (`Rp 4,20 Jt` / pasien).
* **Total Biaya Perawatan (IDR):** **Rp 503.660.000** (`Rp 503,66 Jt`).

### 2. Visualisasi & Analitik Interaktif
* **Stratifikasi Risiko Pasien (*Donut Chart*):**
  * **High Risk (`HH`):** 69 pasien (**57,5%**)
  * **Medium Risk (`H`):** 35 pasien (**29,2%**)
  * **Low Risk (`N`):** 16 pasien (**13,3%**)
* **Distribusi Pasien per Provinsi (*Clustered Bar Chart* + *Slicer*):**
  * Jawa Barat (**34**), DKI Jakarta (**30**), Jawa Timur (**18**), Jawa Tengah (**16**), Sulawesi Selatan (**14**), Sumatera Utara (**8**).
* **Kunjungan Berdasarkan Kelas Layanan (`PV1-2`) & ICD-10 (`DG1-3`):**
  * `Outpatient` **68** (56,7%), `Inpatient` **33** (27,5%), `Emergency` **19** (15,8%).
  * `E11.9` **59** (49,2%), `E11.65` **48** (40,0%), `E10.9` **13** (10,8%).
* **Tren Pasien Bulanan & Forecast (*Predictive Analytics*):**
  * Data historis 24 bulan (Jan 2025 – Des 2026) dengan tren naik **+0,135 kunjungan/bulan**.
  * Proyeksi permintaan **2027** dengan pita *confidence interval* **95%** (Power BI: *built-in Forecast* 10 periode; Web: toggle ON/OFF, pilihan horizon **6 / 10 bulan**).
* **Performa Rumah Sakit (*Hospital Performance Table* — 14 RS):**
  * Menampilkan volume pasien, persentase *High Risk*, rata-rata HbA1c, total biaya, dan rata-rata biaya per pasien (dilengkapi pencarian & *sorting* di versi Web).

### 3. Fitur Tambahan pada Web Dashboard
* **Tab 1 — `Dashboard Analitik`:** *Cross-filter* interaktif (klik irisan donut/bar untuk memfilter seluruh KPI, grafik, dan tabel), *Reset Filter*, dan *Print / PDF*.
* **Tab 2 — `Interpretasi & Diskusi (Modul 13)`:** Ringkasan arsitektur *end-to-end*, analisis deskriptif/prediktif berbasis angka asli dataset, serta jawaban **2 Discussion Questions** (*healthcare equity* dan keterbatasan dashboard).
* **Tab 3 — `Integrasi SuiteCRM & Power BI`:** Status koneksi live MySQL (`contacts`, `accounts`, `hl7_pid_patients`), *Embed Power BI Service* (`<iframe>` opsional), kode Power Query M, serta **Preview & Download** langsung untuk **HL7 FHIR R4 Bundle (`.json`)** dan **HL7 v2.5.1 `ORU^R01` (`.hl7`)**.

---

## Cara Menjalankan Proyek

### 1. Setup Database MySQL (`suitecrm_db`)
1. Pastikan MySQL/MariaDB (misalnya **Laragon**) sudah berjalan dan database `suitecrm_db` tersedia.
2. Buka `module13_hl7_diabetes_bi.sql` di **HeidiSQL** lalu jalankan (`F9`) untuk membuat 5 tabel HL7 v2.5.1, mengisi 120 data, serta membentuk view `vw_hl7_kemenkes_diabetes` dan `vw_suitecrm_to_hl7_bridge`.

### 2. Konfigurasi Koneksi Lokal
Salin `db_config.example.json` menjadi `db_config.json`, lalu sesuaikan kredensial MySQL kamu (file `db_config.json` otomatis diabaikan oleh `.gitignore`):

```json
{
  "db_host": "127.0.0.1",
  "db_port": 3306,
  "db_name": "suitecrm_db",
  "db_user": "root",
  "db_pass": "",
  "suitecrm_url": "http://localhost/SuiteCRM/public",
  "powerbi_embed_url": ""
}
```

### 3. Membuka Dashboard Power BI
1. Pastikan **MySQL Connector/NET 8.0.28** (MSI, *Complete*) sudah terpasang agar Power BI Desktop dapat membaca MySQL.
2. Buka `hl7_diabetes_bi.pbix` di **Power BI Desktop**, lalu klik **Refresh** jika ada pembaruan data di `suitecrm_db`.
   > Koneksi Power Query M yang digunakan:
   > ```powerquery
   > let
   >     Source = MySQL.Database("127.0.0.1", "suitecrm_db", [ReturnSingleDatabase=true]),
   >     suitecrm_db_vw_hl7_kemenkes_diabetes = Source{[Schema="suitecrm_db",Item="vw_hl7_kemenkes_diabetes"]}[Data]
   > in
   >     suitecrm_db_vw_hl7_kemenkes_diabetes
   > ```

### 4. Menjalankan Web Dashboard
* **Opsi A — Mode LIVE (Python Server, direkomendasikan):**
  * Pastikan `pymysql` terpasang (`pip install pymysql`), lalu klik dua kali **`start_live_dashboard.bat`**.
  * Browser akan terbuka otomatis di `http://127.0.0.1:8050` dengan badge **`LIVE: MySQL suitecrm_db + SuiteCRM`**.
* **Opsi B — Mode LIVE (Laragon Apache/PHP):**
  * Salin `dashboard_diabetes_hl7.html`, `api_diabetes.php`, dan `db_config.json` ke `C:\laragon\www\bi-diabetes\`, lalu buka `http://localhost/bi-diabetes/dashboard_diabetes_hl7.html`.
* **Opsi C — Mode Offline (Snapshot):**
  * Klik dua kali `dashboard_diabetes_hl7.html` langsung tanpa menyalakan server (menggunakan 120 record tertanam sebagai *fallback*).

### Endpoint API Live

| Endpoint (Python) | Endpoint (PHP / Laragon) | Format | Keterangan |
| :--- | :--- | :--- | :--- |
| `/api/diabetes` | `api_diabetes.php` | `application/json` | Data 120 pasien HL7 + telemetri live SuiteCRM |
| `/api/fhir` | `api_diabetes.php?action=fhir` | `application/fhir+json` | **HL7 FHIR R4 Bundle** (600 resource teranonimisasi) |
| `/api/hl7v2` | `api_diabetes.php?action=hl7v2` | `text/plain` | Pesan **HL7 v2.5.1 `ORU^R01`** pipe-delimited |
| `/api/export_csv` | `api_diabetes.php?action=export_csv` | `text/csv` | Export CSV langsung dari `vw_hl7_kemenkes_diabetes` |

---

## Ringkasan Temuan Utama

* **Beban Risiko Tinggi:** 69 dari 120 pasien (**57,5%**) berisiko tinggi (`HH`) dengan rata-rata HbA1c **8,42%**.
* **Konsentrasi Wilayah:** Jawa Barat (**34**) dan DKI Jakarta (**30**) menyumbang **53,3%** total kasus.
* **Performa Rumah Sakit:**
  * Volume tertinggi: **RS Santosa Bandung** (13 pasien, avg HbA1c 8,68%, Rp 52,80 Jt).
  * Total biaya tertinggi: **RSUP Dr. Hasan Sadikin Bandung** (11 pasien, Rp 61,62 Jt).
  * Avg HbA1c paling terkontrol: **RSUP Dr. Kariadi Semarang** (7,41%).
  * Avg HbA1c tertinggi: **RSUP H. Adam Malik Medan** (10,67%, avg biaya Rp 7,08 Jt, *catatan: sampel kecil `n=3`*).
* **Proyeksi 2027:** Tren linier naik **+0,135 pasien/bulan**, diproyeksikan mencapai **~7,4 kunjungan/bulan** pada +6 bulan dan **~7,9 kunjungan/bulan** pada +10 bulan.

---

## Referensi
* Microsoft Power BI Documentation.
* Tableau Healthcare Dashboards.
* Kimball, R., & Ross, M. (2013). *The Data Warehouse Toolkit: The Definitive Guide to Dimensional Modeling* (3rd ed.). Wiley.
* Shmueli, G., et al. (2017). *Data Mining for Business Analytics*. Wiley.
* Raghupathi, W., & Raghupathi, V. (2014). *Big data analytics in healthcare: promise and potential*. Health Information Science and Systems, 2(1), 3.

# SolarSight — Phase 0 Dataset Feasibility Report

**Date:** 2026-12-20  
**Source:** NREL PVDAQ — 2023 DOE Solar Data Prize (OEDI Public AWS S3 Data Lake)  
**Bucket:** `s3://oedi-data-lake/pvdaq/2023-solar-data-prize/` (accessed via `--no-sign-request`)  
**Audit script:** [phase0_audit.py](file:///e:/project/Intern2/scripts/phase0_audit.py)  
**Raw audit JSON:** [audit_summary.json](file:///e:/project/Intern2/data/raw/phase0_audit/audit_summary.json)

---

## 1. Executive Decision

**Both PVDAQ systems (`2107` and `9068`) are live, publicly downloadable, and suitable for SolarSight.**

- **Recommended primary MVP system:** **System `2107` (`Farm Solar Array`, Arbuckle, CA — 893 kW DC fixed ground-mount)**
  - Why: Small, fast, laptop-friendly core dataset (~37 MiB for all years of meter + irradiance + environment), clean revenue-grade meter (`0.00` to `705.92 kW`), fixed tilt (`25°`) and azimuth (`180°`) making `pvlib` physics modelling straightforward, and **real data-engineering challenges** (mixed 5-min / 15-min intervals, imperial units `°F`/`mph`/`kw`, hard sensor cap at `1,400 W/m²`, and 15,049 missing irradiance intervals in 2024).
- **Recommended secondary cross-asset / sensor-drift system:** **System `9068` (`SR_CO`, Kersey, CO — 4.74 MW DC single-axis tracker)**
  - Why: Uniform 5-minute intervals, **two redundant Class A pyranometers** (Pad 1 & Pad 2, raw + temp-compensated = 4 POA channels) ideal for investigating **sensor drift vs real degradation**, clean inverter module AC power channels, metric units (`°C`/`m/s`/`kW`/`W/m2`), and extreme real-world meter outliers (`-2,666 kW` to `+16,595 kW` on a 4.74 MW DC plant).
  - Why not primary MVP: Full dataset is ~1.8 GiB (vs ~600 MiB for 2107 including all inverter files) and single-axis tracking adds modelling complexity for the first iteration.

---

## 2. Side-by-Side System Metadata Comparison

| Attribute | System `2107` (`Farm Solar Array`) | System `9068` (`SR_CO`) |
| :--- | :--- | :--- |
| **Site ID / Name** | `7211` / `FSA_1` | `7213` / `s_SR_CO_1` |
| **Location** | Arbuckle, CA (`38.9963, -122.1341`) | Kersey, CO (`40.3864, -104.5512`) |
| **Elevation** | 10.0 m | 1,407.0 m |
| **Climate Type** | `Csa` (Mediterranean) | `Bsk` (Cold semi-arid) |
| **DC Capacity** | 893.0 kW DC | 4,738.0 kW DC |
| **Mounting** | Fixed ground-mount (`Schletter`), tilt `25.0°`, azimuth `180.0°` | Single-axis tracker, tilt `0.0°`, azimuth `180.0°` |
| **Metadata `timezone_code`** | `"PST8PDT"` *(string)* | `7` *(integer — UTC offset, inconsistent format)* |
| **Inverters / Meters** | 24 inverters / 1 revenue-grade meter | 2 inverters / 1 revenue-grade meter |
| **Total Metadata Channels** | 125 | 438 |
| **Metadata `first_timestamp`–`last_timestamp`** | `2018-12-15` to `2023-11-15` *(stale — S3 has 2024–2025 files)* | `2017-08-23` to `2023-11-16` *(stale — S3 has 2024–2025 files)* |
| **Unit System** | **Imperial** (`kw`, `F`, `mph`, `W/m^2`, `degree`, `A`, `V`) | **Metric** (`kW`, `C`, `m/s`, `W/m2`, `degree`, `A`, `V`, `-`) |

> **Key discovery:** Both metadata JSONs have stale `last_timestamp` values from late 2023, while the S3 bucket contains updated 2024 and 2025 CSV files. In addition, `timezone_code` uses two different data types across systems (`string` vs `int`).

---

## 3. S3 File Inventory & Storage Requirements

### System `2107` (`s3://oedi-data-lake/pvdaq/2023-solar-data-prize/2107_OEDI/`)

| File | Size | Category | Notes |
| :--- | ---: | :--- | :--- |
| `metadata/2107_system_metadata.json` | 63.1 KiB | Metadata | Full equipment + 125 metric definitions |
| `data/2107_meter_15m_data.csv` (+ `2024`, `2025`) | 6.0 + 0.8 + 1.7 MiB | Meter (15 min) | Core actual generation |
| `data/2107_irradiance_data.csv` (+ `2024`, `2025`*) | 13.3 + 1.8 + 2.7 MiB | Irradiance | *2025 file is `15m` |
| `data/2107_environment_data.csv` (+ `2024`, `2025`*) | 7.3 + 1.1 + 2.4 MiB | Environment | *2025 file is `15m` |
| `data/2107_electrical_data.csv` (+ `2024`, `2025`) | 418.3 + 60.4 + 108.5 MiB | Inverters | String/inverter-level electrical |
| `data/2107_electrical_data_v1.csv` | 418.3 MiB | Duplicate/old | Do not double-ingest |

- **MVP core download (meter + irradiance + environment, all years):** **~37 MiB**
- **Full download (excluding `v1` duplicate):** **~624 MiB**

### System `9068` (`s3://oedi-data-lake/pvdaq/2023-solar-data-prize/9068_OEDI/`)

| File | Size | Category |
| :--- | ---: | :--- |
| `metadata/9068_system_metadata.json` | 181.7 KiB | Metadata (438 metrics) |
| `data/9068_ac_power_data.csv` (+ `20240101_20250430`) | 62.0 + 10.4 MiB | Inverter AC power |
| `data/9068_irradiance_data.csv` (+ `20240101_20250430`) | 29.7 + 6.4 MiB | 4 Class A POA channels |
| `data/9068_meter_pf_data.csv` + `meter_data_20240101_20250430` | 31.3 + 14.2 MiB | Meter power/voltage/current |
| `data/9068_environment_data.csv` (+ `20240101_20250430`) | 274.6 + 63.0 MiB | Temp/wind/environment |
| `data/9068_acvolt_curr_data.csv` (+ `20240101_20250430`) | 151.1 + 26.8 MiB | AC voltage & current |
| `data/9068_dc_combiner_data.csv` (+ `20240101_20250430`) | 184.1 + 40.5 MiB | DC combiner box |
| `data/9068_tracker_data.csv` (+ `20240101_20250430`) | 829.3 + 179.6 MiB | Tracker angles |

---

## 4. Sample Data Quality Audit (Actual Measured Results)

### System `2107` (2024 Sample Files)

| File | Rows | Cols | Modal Interval | Date Range | Duplicates | Missing Timestamps | Avg Null % |
| :--- | ---: | ---: | :--- | :--- | ---: | ---: | ---: |
| `2107_meter_15m_data_2024.csv` | 32,155 | 2 | `15 min` | `2024-01-01` – `2024-11-30` | 0 | 4 | 0.00% |
| `2107_irradiance_data_2024.csv` | 73,077 | 2 | `5 min` | `2024-01-01` – `2024-11-01` | 0 | **15,049** | 0.00% |
| `2107_environment_data_2024.csv` | 32,132 | 4 | `15 min` | `2024-01-01` – `2024-11-30` | 0 | 24 | 5.78% |

**Observed ranges & real-world issues (`2107`):**
- `meter_revenue_grade_ac_output_meter_149578`: `0.00` to `705.92 kW` (p95 `627.84 kW`, 0 negatives). Note: unit `kw` is **not** in the column header — it must be resolved from `2107_system_metadata.json`.
- `poa_irradiance_o_149574`: `0.00` to `1,400.00 W/m²` (p95 `967.60 W/m²`, likely upper-clamped at `1,400`). Has **5-min** cadence vs **15-min** meter/environment, plus 15,049 missing timestamps and ends `2024-11-01` (one month earlier than meter/environment).
- `ambient_temperature_o_149575`: `31.10` to `105.60 °F` (requires °F → °C conversion!).
- `wind_speed_o_149576`: `1.00` to `24.00 mph`, **8.64% null** (requires mph → m/s conversion!).

### System `9068` (`2024-01-01` to `2025-04-30` Sample Files)

| File | Rows | Cols | Modal Interval | Date Range | Duplicates | Missing Timestamps | Avg Null % |
| :--- | ---: | ---: | :--- | :--- | ---: | ---: | ---: |
| `9068_ac_power_data_20240101_20250430.csv` | 137,249 | 13 | `5 min` | `2024-01-01` – `2025-04-30` | 0 | 2,603 | 0.53% |
| `9068_irradiance_data_20240101_20250430.csv` | 137,243 | 5 | `5 min` | `2024-01-01` – `2025-04-30` | 0 | 2,608 | 0.53% |
| `9068_meter_data_20240101_20250430.csv` | 123,872 | 15 | `5 min` | `2024-01-01` – `2025-04-30` | 0 | **15,980** | 0.00% |

**Observed ranges & real-world issues (`9068`):**
- Inverter module AC power (`inv_150135`..`inv_150139`): `0.00` to `492.30 kW` per module (clean, 0 negatives, 0.06%–1.00% null).
- Class A POA pyranometers (Pad 1 & Pad 2): **negative nighttime readings** (`-6.23` to `-7.64 W/m²`, ~66,900 rows each — classic radiative cooling zero-offset!), peaks `1,467–1,510 W/m²`.
- `meter_ac_power_(kw)_meter_150150`: **`-2,666.00` to `+16,595.00 kW`** on a 4,738 kW DC plant! Severe outlier/spike problem requiring quality filtering and reconciliation against inverter totals.

---

## 5. Phase 0 Feasibility Checklist (9/9 Completed)

- [x] Found PVDAQ system `2107` data files and metadata on OEDI S3.
- [x] Found PVDAQ system `9068` data files and metadata on OEDI S3.
- [x] Recorded available sensor channels (125 for `2107`, 438 for `9068`).
- [x] Identified AC power & revenue-grade meter channels for both systems.
- [x] Identified POA irradiance, ambient temperature, and wind measurements.
- [x] Recorded time resolution, timezone metadata quirks, and date coverage (through 2025).
- [x] Measured missing values, duplicates (`0`), and timestamp gaps on real 2024–2025 samples.
- [x] Estimated download sizes (~37 MiB MVP core for `2107`; ~1.8 GiB full for `9068`).
- [x] Selected **`2107` as primary MVP system** and **`9068` as secondary cross-asset / sensor-drift system**.

---

## 6. Answers to Core Feasibility Questions

1. **Can we calculate actual energy generation?** **Yes.** Both systems have continuous AC power channels (`kW`) at 15-min (`2107`) and 5-min (`9068`) resolution, convertible to interval energy (`kWh = kW × Δt_hours`) only across validated intervals (never summing instantaneous power as energy).
2. **Is there enough environmental data to estimate expected output?** **Yes.** Both systems provide POA irradiance, ambient temperature, wind speed, location, elevation, and mounting geometry (`tilt`, `azimuth`, `tracking`), sufficient for a `pvlib` physics-informed baseline and statistical/ML comparisons.
3. **Missing Python packages for Phase 1+:** Currently installed: `pandas 2.2.1`, `pyarrow 21.0.0`, `numpy 1.26.4`, `scikit-learn 1.4.1`, `streamlit 1.50.0`, `plotly 6.5.0`. To install in Phase 1: `duckdb`, `pvlib`, `pvanalytics`, `rdtools`, `openpyxl`, `pytest`.

---

## 7. Known Limitations to Carry Into Phase 1

- No ground-truth equipment fault labels exist in PVDAQ; anomaly detection must be evaluated via false-alert rates, chronological holdouts, and reviewed case studies (with TECNALIA kept strictly separate as a controlled module-fault experiment).
- `2107` lacks module temperature in the environment CSV (must estimate cell temperature from POA, ambient temp, and wind speed using `pvlib` SAPM/Faiman models).
- `2107` irradiance ends `2024-11-01` in the 2024 file; 2025 files switch to `15m` naming.
- `9068` meter AC power contains physically impossible spikes (`-2,666` to `16,595 kW`) and nighttime tare draw (`-1.0 kW`).

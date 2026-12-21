# SolarSight — Solar Asset Performance & Loss Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-Star_Schema-FFF000?logo=duckdb&logoColor=black)
![Power BI](https://img.shields.io/badge/Power_BI-PBIP_%7C_20_DAX-F2C811?logo=powerbi&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-6_Screens-FF4B4B?logo=streamlit&logoColor=white)
![Tests](https://img.shields.io/badge/pytest-10%2F10_passing-10B981)
![Data](https://img.shields.io/badge/Data-NREL_PVDAQ_%7C_ERA5-0EA5E9)

**SolarSight** is an end-to-end solar time-series data engineering, business intelligence, and performance analytics platform built entirely on **real, public field telemetry** (no synthetic data, no simulated customers).

> **Core Question:** *A solar plant is generating less electricity than expected. Is that caused by weather, missing or drifting sensor data, normal operating conditions, or a persistent underperformance event worth investigating — and how much energy may have been lost?*

---

## Key Highlights

- **Real Public Telemetry:** Integrates two **NREL PVDAQ** (2023 DOE Solar Data Prize) systems — **System `2107`** (*Farm Solar Array*, Arbuckle, CA, 893 kW DC, `2017–2025`, 315,551 15-min intervals) and **System `9068`** (*SR_CO*, Kersey, CO, 4.74 MW DC, dual Class A pyranometers) — cross-checked against independent **Open-Meteo ERA5** reanalysis.
- **Production Data Engineering:** Idempotent OEDI S3 ingestion with SHA-256 provenance, metadata-driven sensor & unit harmonization (`°F → °C`, `mph → m/s`, `kw → kW`), timezone normalization, explicit gap preservation (never silently fills missing values with zero), and **12 automated QC rules**.
- **BI & Reporting Suite:** Native **Power BI Project (`powerbi/SolarSight.pbip`)** with 11 CSV imports, 8 star-schema relationships, **20 DAX measures**, and **21 visuals across 5 pages**, plus a **9-sheet Excel reconciliation workbook** with live formulas and an **Executive PDF report**.
- **Interactive Web App:** Clean 6-screen commercial Solar APM interface (`app.py`) with persistent SQLite event status & analyst notes and self-service CSV/Parquet onboarding.

---

## Architecture

```text
NREL PVDAQ (OEDI Public S3)          Open-Meteo ERA5 Archive
            │                                   │
            ▼                                   │
  Ingestion & SHA-256 Log (solarsight/ingest.py)│
            │                                   │
            ▼                                   │
  Canonical Model & Unit Harmonization          │
  (°F→°C, mph→m/s, kw→kW, no zero-fill)         │
            │                                   │
            ▼                                   ▼
  Data Quality Engine (12 QC rules + 9068 Dual-Sensor Audit)
            │
            ▼
  DuckDB Star Schema + SQL Views (sql/views.sql)
            │
   ┌────────┼────────────────┬──────────────────┐
   ▼        ▼                ▼                  ▼
Expected  Events &        Power BI PBIP     Streamlit APM
Models    SQLite Notes    (20 DAX, 5pg)     (6 Screens)
(3-way)   (14 events)     + Excel + PDF     + CSV Upload
```

---

## Verified Analytical Results (Real Data)

### 1. Actual vs Expected Generation (`PVDAQ 2107`, 893 kW DC)

![Monthly Generation vs Weather-Adjusted Expected Output](docs/images/overview_monthly_generation.png)

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Operating Days | `3,287` | `2017-12-01` – `2025` (15-min spine) |
| Total Actual Energy | `11,850,321.0 kWh` | Integrated as `kW × 0.25 h` on valid intervals |
| Matched Actual Energy | `9,001,422.2 kWh` | Restricted to intervals with valid expected baseline |
| Expected Energy (`pvlib` PVWatts) | `9,356,041.4 kWh` | Faiman cell temp + PVWatts DC/AC |
| Deviation (`Matched Actual - Expected`) | `-354,619.2 kWh` (`-3.8%`) | Apples-to-apples comparison |
| Valid Data Coverage | `70.61%` | `222,806 / 315,551` intervals |

---

### 2. Expected-Generation Model Comparison (Strict Chronological Holdout)

All three models were evaluated on the **exact same `32,008` holdout intervals** (`2022-09-18` to `2024-11-01`). Training used only `2017-12-01` to `2022-09-17` (`74,524` obs) with **zero future/rolling features** and **zero target leakage**.

![Chronological Holdout MAE by Season](docs/images/model_evaluation_seasonal.png)

| Model | Family | Test MAE (kW) | Test RMSE (kW) | NMAE (% cap) | Test Bias (kW) | Test R² |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `linear_poa` | Simple Reference | 65.68 | 87.49 | 7.36% | +18.59 | 0.8477 |
| `pvlib_pvwatts` | Physics-Informed | 62.36 | 82.19 | 6.98% | **-3.48** | 0.8656 |
| `hgbr_ml` | Machine Learning | **46.96** | **65.83** | **5.26%** | +13.64 | **0.9138** |

`hgbr_ml` achieves **24.7% lower MAE** than `pvlib_pvwatts` and wins across **all four seasons** (Winter `47.18`, Spring `52.59`, Summer `46.15`, Fall `41.70 kW`). Because `pvlib_pvwatts` has lower mean bias (`-3.48` vs `+13.64 kW`), both are retained side by side.

---

### 3. Data Quality & Cross-Sensor Drift Audit

![Daily Valid Data Coverage](docs/images/data_quality_coverage.png)

![Pyranometer Drift Audit PVDAQ 9068](docs/images/sensor_drift_9068.png)

- **`PVDAQ 9068` dual Class A pyranometers:** Diverged by **`>5%` on `36.62%`** of daylight observations (MAE `53.35 W/m²`), illustrating NREL/RdTools's warning that irradiance sensor drift can mimic real plant degradation.
- **`PVDAQ 9068` revenue meter spikes:** Recorded **`1,713` spikes `>110%` DC capacity** (max `16,595 kW` vs clean inverter sum max `3,840.8 kW`) and **`10,800` readings `< -50 kW`**.

---

### 4. Event Detection & External Weather Validation

- **Alert-Volume Reduction (`2,324` operating days):** Fixed residual threshold (`-120 kW`) flagged `10,085` intervals (`4.34/day`). Rolling Median + 3×MAD reduced that to `834` (`0.36/day`, **`-91.7%` alert volume**). Grouping runs `≥ 1 hour` produced **`14` persistent investigation events** (`12` high, `2` medium; avg `5.8 h`, cumulative `-40,781.4 kWh` shortfall).
- **Independent ERA5 Weather Check (`2024`, `7,310` hourly obs):** Ambient temperature agreed within **`1.12 °C` MAE (Winter)** and **`1.51 °C` (Spring)** (`r = 0.9463` overall), while revealing a real **`-4.5 °C` to `-4.7 °C` Summer/Fall offset** between the on-site station and ~31 km gridded ERA5 reanalysis.

---

## Deliverables & Repository Structure

| Path | Description |
| :--- | :--- |
| `app.py` | 6-screen commercial Solar APM Streamlit application |
| `solarsight/` | Modular ETL, canonical mapping, QC, DuckDB, modelling, event, investigation, PDF & Excel code |
| `sql/views.sql` | Standalone DuckDB analytical views (CTEs, window functions, `LAG()`) |
| `powerbi/SolarSight.pbip` | Native Power BI Project (12 tables, 8 relationships, 20 DAX measures, 21 visuals on 5 pages) |
| `powerbi/dax_measures.md` | Full DAX reference & star-schema specification |
| `data/exports/SolarSight_Executive_Report.pdf` | Auto-generated executive PDF summary |
| `data/exports/SolarSight_Reconciliation_Workbook.xlsx` | 9-sheet Excel audit workbook with live formulas |
| `docs/evaluation_and_interview_audit.md` | Leakage audit, seasonal breakdown, ERA5 caveats & Power BI reconciliation SQL |
| `docs/phase0_dataset_feasibility_report.md` | Live S3 sensor & feasibility audit |
| `docs/kpi_and_data_dictionary.md` | Metric & canonical schema definitions |
| `tests/test_solarsight.py` | Automated `pytest` verification suite (`10/10` passing) |
| `Dockerfile` & `.github/workflows/ci.yml` | Containerization & GitHub Actions CI |

---

## Quickstart

```powershell
# 1. Install dependencies
python -m pip install -r requirements.txt fpdf2 requests

# 2. (Optional) Re-download raw PVDAQ data anonymously from OEDI S3 (~68 MiB)
python -m solarsight.ingest

# 3. Rebuild DuckDB warehouse, models, events, Power BI CSVs & Excel workbook
python -m solarsight.pipeline

# 4. Run external ERA5 check & executive PDF report
python -m solarsight.external_validation
python -m solarsight.pdf_report

# 5. Run automated tests (10/10 passing)
python -m pytest -v

# 6. Launch interactive dashboard
streamlit run app.py
```

### Deploy
- **Streamlit Community Cloud:** Connect this repo on [share.streamlit.io](https://share.streamlit.io), branch `main`, main file `app.py`. Pre-processed tables in `data/processed/` and `data/exports/` are committed so the demo loads instantly.
- **Docker:** `docker build -t solarsight . && docker run -p 8501:8501 solarsight`

---

## Honest Limitations
- **No ground-truth fault labels:** PVDAQ does not label specific component failures; event detection metrics report **alert-volume reduction**, not supervised fault-classification precision/recall.
- **No fabricated financial loss:** Energy shortfall (`kWh`) is **not** converted to monetary loss without a verified commercial tariff.
- **No module-temperature sensor on `2107`:** Cell temperature is estimated via `pvlib.temperature.faiman` using ambient temperature, POA irradiance, and wind speed.
- **ERA5 ≠ site sensor:** Reanalysis weather is ~31 km gridded data and cannot substitute for on-site pyranometer calibration.

# SolarSight — Solar Asset Performance & Loss Intelligence Platform

Reproducible end-to-end solar time-series data engineering, BI (Power BI / DAX / Excel), and expected-generation analytics platform built on real public **NREL PVDAQ** telemetry (`2107` primary MVP + `9068` cross-sensor drift benchmark) and cross-checked against independent **Open-Meteo ERA5** reanalysis.

## Architecture
```
OEDI S3 (PVDAQ 2107 & 9068)
   → Ingestion (SHA-256 provenance, idempotent)
   → Canonical Model (metadata-driven units, °F→°C, mph→m/s, no zero-fill)
   → Data Quality Engine (12 QC rules + 9068 dual-pyranometer & spike audit)
   → DuckDB Star Schema + SQL Views (sql/views.sql)
   → Expected-Generation Models (linear_poa, pvlib_pvwatts, hgbr_ml)
   → Event Detection (Rolling MAD + 1-hr persistence) & SQLite Notes
   → Streamlit App (6 screens) + Power BI Kit (11 CSVs, 20 DAX) + Excel + PDF
```

## Quickstart
```powershell
python -m pip install -r requirements.txt fpdf2 requests
python -m solarsight.ingest       # Downloads public PVDAQ CSVs (~68 MiB total)
python -m solarsight.pipeline     # Runs Phases 3–8, DuckDB, Power BI CSVs & Excel
python -m solarsight.external_validation  # Independent ERA5 weather cross-check
python -m solarsight.pdf_report   # Generates executive PDF report
python -m pytest -v               # Runs 10 automated checks
streamlit run app.py              # Launches dashboard at http://localhost:8501
```

## Verified Results
- **Data Quality (`2107`):** **70.61%** valid intervals (`222,806 / 315,551` across 3,287 days).
- **Chronological Holdout (`2022-09-18` to `2024-11-01`, 32,008 intervals):**
  - `linear_poa`: MAE `65.68 kW`, RMSE `87.49 kW`, Bias `+18.59 kW`, R² `0.8477`
  - `pvlib_pvwatts`: MAE `62.36 kW`, RMSE `82.19 kW`, Bias **`-3.48 kW`**, R² `0.8656`
  - `hgbr_ml`: MAE **`46.96 kW`** (lowest in all 4 seasons), RMSE **`65.83 kW`**, Bias `+13.64 kW`, R² **`0.9138`**
- **Alert-Volume Reduction (`2,324` operating days):** `4.34` → `0.36` flagged intervals/day (`-91.7%`), grouped into **14** persistent events (`12` high, `2` medium; `-40,781.4 kWh` cumulative shortfall). *Note: PVDAQ lacks ground-truth fault labels; this measures alert-volume reduction, not fault-classification accuracy.*
- **Cross-Sensor Audit (`9068`):** Dual pyranometers differed by `>5%` on `36.62%` of daylight intervals (MAE `53.35 W/m²`); meter recorded `1,713` spikes `>110%` DC capacity (max `16,595 kW` vs clean inverter sum `3,840.8 kW`).
- **External ERA5 Check (`2024`):** Ambient temperature agreed within **`1.12 °C` MAE (Winter)** and **`1.51 °C` (Spring)**, with a **`-4.5 °C` to `-4.7 °C` seasonal offset in Summer/Fall** (microclimate / reanalysis grid vs site station).

## Deploy Options
1. **Streamlit Community Cloud:** Push this repo to GitHub (keep `data/processed/` and `data/exports/` tracked; `.gitignore` skips `data/raw/`), connect on `share.streamlit.io`, set main file to `app.py`.
2. **Docker:**
   ```bash
   docker build -t solarsight .
   docker run -p 8501:8501 solarsight
   ```

## Key Documentation
- [evaluation_and_interview_audit.md](docs/evaluation_and_interview_audit.md) — Leakage audit, seasonal tables, ERA5 caveats & Power BI reconciliation SQL
- [phase0_dataset_feasibility_report.md](docs/phase0_dataset_feasibility_report.md) — Dataset selection & sensor audit
- [kpi_and_data_dictionary.md](docs/kpi_and_data_dictionary.md) — Metric & schema definitions
- [dax_measures.md](powerbi/dax_measures.md) — 20 DAX measures & 5-page Power BI Desktop guide

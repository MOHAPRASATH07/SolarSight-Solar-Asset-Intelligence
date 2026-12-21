# SolarSight — KPI & Data Dictionary

## 1. Core Business & Engineering KPIs

| KPI | Formula / Definition | Grain | Caveats |
| :--- | :--- | :--- | :--- |
| **Actual Energy (kWh)** | `SUM(ac_power_kw × 0.25)` | 15-min → Daily/Monthly | Never sum raw kW directly; valid meter intervals only |
| **Expected Energy (kWh)** | `SUM(expected_ac_kw × 0.25)` (`pvlib` Faiman + PVWatts) | 15-min → Daily/Monthly | Computed only where POA, temp & power pass QC |
| **Matched Actual Energy (kWh)** | Actual energy restricted to intervals with valid expected baseline | Daily/Monthly | Ensures apples-to-apples deviation math |
| **Energy Deviation (kWh)** | `Matched Actual - Expected` | Daily/Monthly/Event | Negative = generation shortfall (not proof of fault) |
| **Energy Deviation (%)** | `(Matched Actual - Expected) / Expected × 100` | Daily/Monthly/Event | Uses `NULLIF` / `DIVIDE` to guard zero denominators |
| **Specific Yield (kWh/kWp)** | `Actual Energy (kWh) / DC Capacity (kW)` | Daily/Monthly | Normalized across plant sizes (`893 kWp` for `2107`) |
| **Data Coverage (%)** | `Valid Intervals / Expected Intervals × 100` | Daily/Monthly | Missing observations remain `NaN`, never zero |
| **MAE / RMSE / NMAE / Bias** | Standard error metrics on chronological holdout | Test split / POA bin | Bias = `Actual - Predicted` |

## 2. Canonical Table Schema (`solarsight.duckdb`)

- **`dim_asset`**: Asset registry (`2107` primary, `9068` drift benchmark) with normalized timezone, capacity, tilt/azimuth.
- **`dim_sensor`**: 563 metadata-backed sensors mapped to canonical units.
- **`dim_date`**: Calendar dimension (`2017-12-01` – `2025`).
- **`dim_model`**: Model registry (`linear_poa`, `pvlib_pvwatts`, `hgbr_ml`).
- **`fact_generation_15m`**: Full continuous 15-min spine (`315,551` rows) with raw/converted units, QC flags, and expected output.
- **`fact_data_quality`**: Daily validity & QC flag counts (`3,287` rows).
- **`fact_events`**: Grouped persistent underperformance events (`14` events, `≥ 1 hr` duration).
- **`fact_model_evaluation`**: Row-level chronological test-set errors (`96,024` rows across 3 models × 32,008 obs).
- **`sensor_drift_9068_monthly`**: Monthly Pad 1 vs Pad 2 Class A pyranometer divergence (`16` months).

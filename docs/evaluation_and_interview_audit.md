# SolarSight — Evaluation & Interview Audit

This document directly answers the toughest technical and analytical questions an interviewer can ask about SolarSight, using **SQL-verified outputs** from `data/processed/solarsight.duckdb`.

---

## 1. HGBR Expected-Generation Model — Leakage & Stability Audit

| Check | Verified Result |
| :--- | :--- |
| **Same test timestamps across all 3 models?** | **Yes** — exact same `32,008` intervals (`2022-09-18 07:30` to `2024-11-01 16:30`) |
| **Strict chronological split?** | **Yes** — Train: `2017-12-01` to `2022-09-17` (`74,524` obs); Test: `2022-09-18` to `2024-11-01` (`32,008` obs) |
| **Future / rolling target features?** | **No** — `hgbr_ml` uses only `[poa_irradiance_wm2, ambient_temp_c, wind_speed_ms, hour, month]` |
| **Preprocessing / target leakage?** | **None** — `LinearRegression` and `HistGradientBoostingRegressor` fit strictly on `train`. `pvlib_pvwatts` uses zero target fitting. |
| **Honest trade-off** | `hgbr_ml` has **24.7% lower MAE** than `pvlib_pvwatts` (`46.96` vs `62.36 kW`), but higher mean bias (`+13.64` vs `-3.48 kW`). Present it as a site-calibrated estimator, not a replacement for physics baselines. |

### Seasonal Holdout Error (`2022-09-18` to `2024-11-01`)

| Season | `linear_poa` MAE (kW) | `pvlib_pvwatts` MAE (kW) | `hgbr_ml` MAE (kW) | `hgbr_ml` Bias (kW) |
| :--- | ---: | ---: | ---: | ---: |
| Winter (DJF) | 70.22 | 58.96 | **47.18** | +14.85 |
| Spring (MAM) | 68.70 | 64.97 | **52.59** | +25.15 |
| Summer (JJA) | 60.03 | 61.08 | **46.15** | +9.98 |
| Fall (SON) | 66.12 | 63.26 | **41.70** | +4.73 |

`hgbr_ml` outperforms both baselines in **all four seasons**.

---

## 2. External Weather Validation (Open-Meteo ERA5 vs PVDAQ `2107`)

Correlation alone (`POA vs GHI r = 0.9183`, `AC power vs GHI r = 0.8981`) is driven partly by the diurnal sunrise-to-sunset cycle and does **not** prove calibration accuracy.

The direct same-quantity physical check (**ambient temperature**, `7,310` hourly obs, Jan–Oct 2024) reveals a **real seasonal bias** that overall correlation (`r = 0.9463`) would hide:

| Season | Hours | MAE (°C) | Bias (°C) (`PVDAQ - ERA5`) | Pearson `r` |
| :--- | ---: | ---: | ---: | ---: |
| Winter (DJF) | 1,440 | **1.12** | **+0.08** | 0.9180 |
| Spring (MAM) | 2,205 | **1.51** | **-0.41** | 0.9607 |
| Summer (JJA) | 2,204 | 4.77 | -4.71 | 0.9427 |
| Fall (SON) | 1,461 | 4.72 | -4.53 | 0.8885 |

- **Interpretation & limitation:** ERA5 is ~31 km gridded reanalysis, not a calibrated on-site sensor. Winter/Spring agreement (`±0.4 °C`) confirms `°F → °C` unit conversion and timestamp alignment; Summer/Fall `-4.5 °C` offset reflects local microclimate/station-siting differences or possible seasonal DST/radiation-shielding effects warranting on-site verification.

---

## 3. Anomaly Detection — Exact Framing & Limitations

- **Verified SQL event breakdown (`2,324` operating days, `2018-03-14` to `2024-01-15`):**
  - Total persistent events (`≥ 1 hr` / 4 consecutive 15-min intervals): **`14`** (avg duration **`5.8 hours`**, cumulative shortfall **`-40,781.4 kWh`**)
  - High severity: **`12`** (`-39,989.4 kWh`)
  - Medium severity: **`2`** (`-792.0 kWh`)
- **Correct resume framing:** Say *"reduced flagged intervals/day by **91.7%** (from `4.34` to `0.36`/day) using rolling Median + 3×MAD with 1-hour persistence grouping"*.
- **Do NOT claim:** *"91.7% more accurate anomaly detection"* — PVDAQ has no ground-truth equipment fault labels. Short genuine trips (<1 hour) are intentionally filtered out to control alert fatigue.

---

## 4. Power BI DAX Reconciliation SQL Queries

Use these queries against `data/processed/solarsight.duckdb` to verify every Power BI visual and DAX measure matches SQL exactly:

```sql
-- 1. Total KPIs (compare against Executive Overview cards with no slicers)
SELECT
    ROUND(SUM(actual_energy_kwh), 1)         AS actual_energy_kwh,
    ROUND(SUM(matched_actual_energy_kwh), 1) AS matched_actual_kwh,
    ROUND(SUM(expected_energy_kwh), 1)       AS expected_energy_kwh,
    ROUND(SUM(energy_deviation_kwh), 1)      AS energy_deviation_kwh,
    ROUND(AVG(data_coverage_pct), 2)         AS avg_daily_coverage_pct
FROM v_daily_performance;

-- 2. Monthly check (compare against FactMonthlySummary / DimDate[Year-Month] slicer)
SELECT month_start, actual_energy_kwh, expected_energy_kwh, energy_deviation_pct
FROM v_monthly_summary
WHERE month_start >= DATE '2024-01-01'
ORDER BY month_start;

-- 3. Event counts by severity (compare against FactEvents card & matrix)
SELECT severity, COUNT(DISTINCT event_id) AS total_events,
       ROUND(SUM(energy_deviation_kwh), 1) AS shortfall_kwh
FROM v_events_enriched
GROUP BY severity;

-- 4. Model evaluation holdout metrics (compare against Model Evaluation page)
SELECT model_name,
       ROUND(AVG(absolute_error), 2) AS mae_kw,
       ROUND(AVG(prediction_error), 2) AS bias_kw
FROM fact_model_evaluation
GROUP BY model_name
ORDER BY mae_kw;
```

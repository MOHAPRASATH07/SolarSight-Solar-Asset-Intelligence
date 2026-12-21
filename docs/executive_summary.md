# SolarSight — Executive Summary & Case Study

**Project:** SolarSight — Solar Asset Performance & Loss Intelligence Platform  
**Data Sources:** Public NREL PVDAQ 2023 Solar Data Prize (`s3://oedi-data-lake/pvdaq/2023-solar-data-prize/`)  
**Systems Audited:** PVDAQ `2107` (*Farm Solar Array*, Arbuckle, CA — 893 kW DC fixed ground-mount) and PVDAQ `9068` (*SR_CO*, Kersey, CO — 4,738 kW DC single-axis tracker)

---

## Key Verified Findings (Reproducible from Public Data)

1. **Data Quality & Coverage (`2107`, 3,287 days / 315,551 15-min intervals):**
   - **70.61% valid intervals** (`222,806 / 315,551`). Missing observations are explicitly preserved as `NaN` rather than silently filled with zero.
   - Imperial units (`°F`, `mph`, lowercase `kw`) and inconsistent timezone metadata (`"PST8PDT"` string vs `7` integer across systems) are harmonized deterministically via metadata JSON joins.

2. **Expected-Generation Model Comparison (Strict Chronological 70/30 Holdout):**
   - *Train:* `2017-12-01` to `2022-09-17` (74,524 valid daylight obs)
   - *Test:* `2022-09-18` to `2024-11-01` (32,008 valid daylight obs)

   | Model | Test MAE (kW) | Test RMSE (kW) | Test NMAE (% cap) | Test Bias (kW) | Test R² |
   | :--- | ---: | ---: | ---: | ---: | ---: |
   | `linear_poa` (Simple ref) | 65.68 | 87.49 | 7.36% | +18.59 | 0.8477 |
   | `pvlib_pvwatts` (Physics) | 62.36 | 82.19 | 6.98% | **-3.48** | 0.8656 |
   | `hgbr_ml` (ML) | **46.96** | **65.83** | **5.26%** | +13.64 | **0.9138** |

   - Physics (`pvlib_pvwatts`) outperforms linear POA with near-zero bias (`-3.48 kW`).
   - ML (`hgbr_ml`) reduces out-of-time MAE by **24.7%** vs physics (`62.36 → 46.96 kW`).

3. **False-Alert Reduction in Event Detection (2,324 Operating Days):**
   - Fixed threshold (`-120 kW`): **10,085 flagged intervals** (`4.34 alerts/day`)
   - Rolling Median + 3×MAD: **834 flagged intervals** (`0.36 alerts/day` — **91.7% reduction**)
   - Persistence grouping (≥1 hr / 4 intervals): **14 high-signal investigation events** (`0.006 events/day`), totaling **-40,781.42 kWh** estimated shortfall relative to `pvlib`.

4. **Cross-Sensor Drift & Meter Spike Audit (`9068`, 2024–2025):**
   - Dual Class A pyranometers diverge by **>5% on 36.62%** of daylight intervals (MAE `53.35 W/m²`), demonstrating why single-sensor degradation estimates can mislead analysts.
   - Revenue meter recorded **1,713 physically impossible spikes >110% DC capacity** (max `16,595 kW` vs clean inverter sum max `3,840.8 kW`) and **10,800 readings < -50 kW**.

## Honest Limitations
- PVDAQ does not provide ground-truth equipment fault labels; therefore supervised precision/recall are **not** fabricated.
- Energy shortfall (kWh) is **not** converted to monetary loss without a verified commercial tariff.
- System `2107` lacks a module-temperature sensor; cell temperature is estimated via `pvlib.temperature.faiman`.

# SolarSight — Power BI Star Schema & DAX Measures Library

Import all CSVs from `data/exports/powerbi/` into Power BI Desktop.

## 1. Star Schema Relationships

| From (Fact) | To (Dimension) | Key | Cardinality |
| :--- | :--- | :--- | :--- |
| `FactGenerationDaily[generation_date]` | `DimDate[date]` | Date | Many-to-One (`*:1`) |
| `FactGenerationDaily[asset_id]` | `DimAsset[asset_id]` | Asset | Many-to-One (`*:1`) |
| `FactDataQuality[date]` | `DimDate[date]` | Date | Many-to-One (`*:1`) |
| `FactDataQuality[asset_id]` | `DimAsset[asset_id]` | Asset | Many-to-One (`*:1`) |
| `FactEvents[event_date]` | `DimDate[date]` | Date | Many-to-One (`*:1`) |
| `FactEvents[asset_id]` | `DimAsset[asset_id]` | Asset | Many-to-One (`*:1`) |
| `FactModelEvaluation[date]` | `DimDate[date]` | Date | Many-to-One (`*:1`) |
| `FactModelEvaluation[model_name]` | `DimModel[model_name]` | Model | Many-to-One (`*:1`) |

## 2. 20 Production DAX Measures

```dax
-- 1. Actual Energy (kWh) — correctly integrated from interval power
Actual Energy (kWh) = SUM(FactGenerationDaily[actual_energy_kwh])

-- 2. Matched Actual Energy (only intervals with valid expected estimate)
Matched Actual Energy (kWh) = SUM(FactGenerationDaily[matched_actual_energy_kwh])

-- 3. Expected Energy (pvlib physics baseline)
Expected Energy (kWh) = SUM(FactGenerationDaily[expected_energy_kwh])

-- 4. Energy Deviation (kWh)
Energy Deviation (kWh) = [Matched Actual Energy (kWh)] - [Expected Energy (kWh)]

-- 5. Energy Deviation (%)
Energy Deviation % = DIVIDE([Energy Deviation (kWh)], [Expected Energy (kWh)])

-- 6. Total DC Capacity (kWp)
DC Capacity (kWp) = SUM(DimAsset[dc_capacity_kw])

-- 7. Specific Yield (kWh / kWp)
Specific Yield = DIVIDE([Actual Energy (kWh)], [DC Capacity (kWp)])

-- 8. Rolling 7-Day Actual Energy
Rolling 7D Energy (kWh) =
AVERAGEX(
    DATESINPERIOD(DimDate[date], MAX(DimDate[date]), -7, DAY),
    [Actual Energy (kWh)]
)

-- 9. Prior Month Actual Energy (Time Intelligence)
Prev Month Energy (kWh) =
CALCULATE(
    [Actual Energy (kWh)],
    DATEADD(DimDate[date], -1, MONTH)
)

-- 10. Month-over-Month Energy Change %
MoM Energy Change % =
DIVIDE([Actual Energy (kWh)] - [Prev Month Energy (kWh)], [Prev Month Energy (kWh)])

-- 11. Year-to-Date Actual Energy
YTD Actual Energy (kWh) =
TOTALYTD([Actual Energy (kWh)], DimDate[date])

-- 12. Valid Intervals Count
Valid Intervals = SUM(FactDataQuality[valid_intervals])

-- 13. Expected Intervals Count
Expected Intervals = SUM(FactDataQuality[expected_intervals])

-- 14. Data Coverage %
Data Coverage % = DIVIDE([Valid Intervals], [Expected Intervals])

-- 15. Total Underperformance Events
Total Events = DISTINCTCOUNT(FactEvents[event_id])

-- 16. High-Severity Events
High Severity Events =
CALCULATE(
    [Total Events],
    FactEvents[severity] = "high"
)

-- 17. Total Event Energy Shortfall (kWh)
Event Shortfall (kWh) = SUM(FactEvents[energy_deviation_kwh])

-- 18. Model MAE (kW)
Model MAE (kW) = AVERAGE(FactModelEvaluation[absolute_error])

-- 19. Model Bias (kW) — Actual minus Predicted
Model Bias (kW) = AVERAGE(FactModelEvaluation[prediction_error])

-- 20. Model RMSE (kW)
Model RMSE (kW) =
SQRT(AVERAGEX(FactModelEvaluation, FactModelEvaluation[prediction_error] ^ 2))
```

## 3. Recommended 5-Page Power BI Report Layout
1. **Executive Overview:** KPI cards (`Actual`, `Expected`, `Deviation %`, `Data Coverage %`), monthly trend line, asset slicer.
2. **Asset Performance:** Daily generation vs 7D rolling average, specific yield, irradiance & temperature trends, MoM comparison.
3. **Data Quality Centre:** Daily coverage % line, flagged intervals bar chart by rule & severity, missing POA vs missing power trend.
4. **Events & Investigation:** Event table with conditional formatting on severity/deviation %, drill-through to daily context, event count KPIs.
5. **Model Performance:** Holdout MAE / RMSE / Bias comparison across `linear_poa`, `pvlib_pvwatts`, and `hgbr_ml`, sliced by irradiance regime (`poa_bin`).

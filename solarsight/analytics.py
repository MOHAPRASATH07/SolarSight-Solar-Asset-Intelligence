"""Phase 5: Build DuckDB star-schema warehouse, SQL views, and Power BI exports."""

from __future__ import annotations

import json
from typing import Any

import duckdb
import pandas as pd

from solarsight.config import DUCKDB_PATH, EXPORTS_DIR, PROCESSED_DIR, SQL_DIR


def _build_dim_date(start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
    dates = pd.date_range(start_date.normalize(), end_date.normalize(), freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "date_key": dates.strftime("%Y%m%d").astype(int),
            "year": dates.year,
            "quarter": dates.quarter,
            "month": dates.month,
            "month_name": dates.strftime("%B"),
            "year_month": dates.strftime("%Y-%m"),
            "day": dates.day,
            "day_of_week": dates.dayofweek + 1,
            "day_name": dates.strftime("%A"),
            "is_weekend": dates.dayofweek >= 5,
        }
    )


def run_analytics() -> dict[str, Any]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    pbi_dir = EXPORTS_DIR / "powerbi"
    pbi_dir.mkdir(parents=True, exist_ok=True)

    fact_gen = pd.read_parquet(PROCESSED_DIR / "fact_generation_15m.parquet")
    dim_date = _build_dim_date(fact_gen["date"].min(), fact_gen["date"].max())
    dim_date.to_parquet(PROCESSED_DIR / "dim_date.parquet", index=False)

    if DUCKDB_PATH.exists():
        DUCKDB_PATH.unlink()

    con = duckdb.connect(str(DUCKDB_PATH))
    try:
        tables = {
            "dim_asset": PROCESSED_DIR / "dim_asset.parquet",
            "dim_sensor": PROCESSED_DIR / "dim_sensor.parquet",
            "dim_date": PROCESSED_DIR / "dim_date.parquet",
            "dim_model": PROCESSED_DIR / "dim_model.parquet",
            "fact_generation_15m": PROCESSED_DIR / "fact_generation_15m.parquet",
            "fact_data_quality": PROCESSED_DIR / "fact_data_quality.parquet",
            "fact_events": PROCESSED_DIR / "fact_events.parquet",
            "fact_model_evaluation": PROCESSED_DIR / "fact_model_evaluation.parquet",
            "sensor_drift_9068_monthly": PROCESSED_DIR / "sensor_drift_9068_monthly.parquet",
            "quality_issues_2107": PROCESSED_DIR / "quality_issues_2107.parquet",
        }
        row_counts = {}
        for name, path in tables.items():
            con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet('{path.as_posix()}')")
            cnt = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            row_counts[name] = int(cnt)

        # Execute standalone SQL views
        sql_text = (SQL_DIR / "views.sql").read_text(encoding="utf-8")
        con.execute(sql_text)

        # Export star-schema CSVs ready for direct Power BI import
        export_queries = {
            "DimAsset.csv": "SELECT * FROM dim_asset",
            "DimSensor.csv": "SELECT * FROM dim_sensor",
            "DimDate.csv": "SELECT * FROM dim_date",
            "DimModel.csv": "SELECT * FROM dim_model",
            "FactGenerationDaily.csv": "SELECT * FROM v_daily_performance",
            "FactMonthlySummary.csv": "SELECT * FROM v_monthly_summary",
            "FactDataQuality.csv": "SELECT * FROM fact_data_quality",
            "FactEvents.csv": "SELECT * FROM v_events_enriched",
            "FactModelEvaluation.csv": "SELECT * FROM fact_model_evaluation",
            "QualityIssues2107.csv": "SELECT * FROM quality_issues_2107",
            "SensorDrift9068Monthly.csv": "SELECT * FROM sensor_drift_9068_monthly",
        }
        for fname, query in export_queries.items():
            df_out = con.execute(query).df()
            df_out.to_csv(pbi_dir / fname, index=False)

        # Pull KPI snapshot for reporting
        kpis = con.execute(
            """
            SELECT
                COUNT(*) AS total_days,
                ROUND(SUM(actual_energy_kwh), 1) AS total_actual_kwh,
                ROUND(SUM(matched_actual_energy_kwh), 1) AS total_matched_actual_kwh,
                ROUND(SUM(expected_energy_kwh), 1) AS total_expected_kwh,
                ROUND(SUM(energy_deviation_kwh), 1) AS total_deviation_kwh,
                ROUND(AVG(data_coverage_pct), 2) AS avg_daily_coverage_pct
            FROM v_daily_performance
            """
        ).df().to_dict(orient="records")[0]
    finally:
        con.close()

    result = {
        "duckdb_path": str(DUCKDB_PATH),
        "table_row_counts": row_counts,
        "powerbi_exports_dir": str(pbi_dir),
        "kpi_snapshot_2107": kpis,
    }
    (PROCESSED_DIR / "analytics_summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    print(json.dumps(run_analytics(), indent=2))

"""Generate SolarSight Excel Audit & Reconciliation Workbook (openpyxl)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils.dataframe import dataframe_to_rows

from solarsight.config import DUCKDB_PATH, EXPORTS_DIR, PROCESSED_DIR

HEADER_FILL = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def _write_df_sheet(wb: Workbook, title: str, df: pd.DataFrame) -> None:
    ws = wb.create_sheet(title=title)
    for r_idx, row in enumerate(dataframe_to_rows(df, index=False, header=True), 1):
        ws.append(row)
        if r_idx == 1:
            for cell in ws[r_idx]:
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
    ws.freeze_panes = "A2"
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col[:100]), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 2, 12), 42)


def build_excel_workbook() -> dict[str, Any]:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORTS_DIR / "SolarSight_Reconciliation_Workbook.xlsx"

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        dim_asset = con.execute("SELECT * FROM dim_asset").df()
        dim_sensor_2107 = con.execute("SELECT * FROM dim_sensor WHERE asset_id = '2107' LIMIT 50").df()
        monthly = con.execute("SELECT * FROM v_monthly_summary").df()
        daily_sample = con.execute("SELECT * FROM v_daily_performance ORDER BY generation_date DESC LIMIT 180").df()
        quality_issues = con.execute("SELECT * FROM quality_issues_2107").df()
        events = con.execute("SELECT * FROM v_events_enriched ORDER BY energy_deviation_kwh ASC LIMIT 100").df()
        drift_9068 = con.execute("SELECT * FROM sensor_drift_9068_monthly").df()
    finally:
        con.close()

    model_metrics = pd.read_parquet(PROCESSED_DIR / "model_metrics_summary.parquet")

    # Convert tz-naive datetimes cleanly for Excel
    for df in (monthly, daily_sample, events):
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].astype(str)

    wb = Workbook()
    # Sheet 1: Executive Reconciliation Summary with live Excel formulas
    ws = wb.active
    ws.title = "Executive Summary"
    ws["A1"] = "SolarSight — Audit & Reconciliation Workbook (PVDAQ 2107)"
    ws["A1"].font = Font(size=14, bold=True, color="1B365D")
    ws["A2"] = "Source: Public NREL PVDAQ 2023 Solar Data Prize (OEDI S3)"
    ws["A4"] = "Metric"
    ws["B4"] = "Excel Formula Result"
    ws["C4"] = "Notes"
    for c in ("A4", "B4", "C4"):
        ws[c].fill = HEADER_FILL
        ws[c].font = HEADER_FONT

    n_m = len(monthly) + 1
    rows = [
        ("Total Actual Energy (kWh)", f"=SUM('Monthly Summary'!D2:D{n_m})", "All valid meter intervals"),
        ("Matched Actual Energy (kWh)", f"=SUM('Monthly Summary'!E2:E{n_m})", "Intervals with valid expected baseline"),
        ("Total Expected Energy (kWh)", f"=SUM('Monthly Summary'!F2:F{n_m})", "pvlib PVWatts physics estimate"),
        ("Energy Deviation (kWh)", "=B6-B7", "Matched Actual minus Expected"),
        ("Energy Deviation (%)", "=IF(B7=0,0,B8/B7)", "Relative to expected baseline"),
        ("Average Daily Coverage (%)", f"=AVERAGE('Monthly Summary'!I2:I{n_m})", "Mean monthly valid-interval coverage"),
        ("Top Events Shown", f"=COUNTA('Events Top 100'!A2:A{len(events)+1})", "Ranked by estimated shortfall"),
    ]
    for i, (label, formula, note) in enumerate(rows, start=5):
        ws[f"A{i}"] = label
        ws[f"B{i}"] = formula
        ws[f"C{i}"] = note
    ws["B9"].number_format = "0.0%"
    for col, w in [("A", 32), ("B", 24), ("C", 42)]:
        ws.column_dimensions[col].width = w

    _write_df_sheet(wb, "Monthly Summary", monthly)
    _write_df_sheet(wb, "Daily Sample 180d", daily_sample)
    _write_df_sheet(wb, "Data Quality Issues", quality_issues)
    _write_df_sheet(wb, "Events Top 100", events)
    _write_df_sheet(wb, "Model Evaluation", model_metrics)
    _write_df_sheet(wb, "Assets", dim_asset)
    _write_df_sheet(wb, "Data Dictionary 2107", dim_sensor_2107)
    _write_df_sheet(wb, "9068 Pyranometer Drift", drift_9068)

    wb.save(out_path)
    return {"workbook_path": str(out_path), "sheets": wb.sheetnames, "size_bytes": out_path.stat().st_size}


if __name__ == "__main__":
    print(json.dumps(build_excel_workbook(), indent=2))

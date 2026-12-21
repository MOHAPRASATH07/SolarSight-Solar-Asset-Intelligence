"""Automated pytest suite verifying SolarSight end-to-end correctness."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from solarsight.canonical import convert_unit, normalize_timezone
from solarsight.config import DUCKDB_PATH, EXPORTS_DIR, PROCESSED_DIR


def test_unit_conversions_exact():
    # Freezing and boiling points F -> C
    c_vals, u = convert_unit(pd.Series([32.0, 212.0]), "F")
    assert u == "C"
    assert np.allclose(c_vals.to_numpy(), [0.0, 100.0])

    # Wind speed mph -> m/s
    ms_vals, u_ws = convert_unit(pd.Series([10.0]), "mph")
    assert u_ws == "m/s"
    assert np.isclose(ms_vals.iloc[0], 4.4704)

    # Lowercase kw -> canonical kW
    kw_vals, u_kw = convert_unit(pd.Series([500.0]), "kw")
    assert u_kw == "kW"
    assert kw_vals.iloc[0] == 500.0


def test_timezone_normalization():
    assert normalize_timezone("PST8PDT") == "America/Los_Angeles"
    assert normalize_timezone(7) == "Etc/GMT+7"
    assert normalize_timezone(None) == "UTC"


def test_canonical_outputs_exist_and_no_zero_imputation():
    df = pd.read_parquet(PROCESSED_DIR / "canonical_2107_15m.parquet")
    assert len(df) > 100_000
    assert df["timestamp_local"].is_monotonic_increasing
    assert df["timestamp_local"].duplicated().sum() == 0
    # Missing POA must stay NaN (not silently filled with 0)
    assert df["poa_irradiance_wm2"].isna().sum() > 0
    # Energy formula kWh = kW * 0.25 wherever AC power is valid
    valid = df["ac_power_kw"].notna()
    assert np.allclose(
        df.loc[valid, "actual_energy_kwh"],
        df.loc[valid, "ac_power_kw"] * 0.25,
    )


def test_duckdb_warehouse_and_views():
    assert DUCKDB_PATH.exists()
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        for view in ["v_daily_performance", "v_monthly_summary", "v_events_enriched"]:
            cnt = con.execute(f"SELECT COUNT(*) FROM {view}").fetchone()[0]
            assert cnt > 0, f"Expected rows in {view}"
        assets = con.execute("SELECT asset_id FROM dim_asset ORDER BY asset_id").df()["asset_id"].tolist()
        assert assets == ["2107", "9068"]
    finally:
        con.close()


def test_chronological_split_no_leakage():
    df = pd.read_parquet(PROCESSED_DIR / "fact_generation_15m.parquet")
    train_max = df.loc[df["split"] == "train", "date"].max()
    test_min = df.loc[df["split"] == "test", "date"].min()
    assert train_max < test_min, "Temporal leakage detected between train and test splits!"


def test_exports_and_excel_workbook_exist():
    xlsx = EXPORTS_DIR / "SolarSight_Reconciliation_Workbook.xlsx"
    assert xlsx.exists() and xlsx.stat().st_size > 10_000
    pbi_dir = EXPORTS_DIR / "powerbi"
    expected_csvs = [
        "DimAsset.csv",
        "DimDate.csv",
        "DimModel.csv",
        "DimSensor.csv",
        "FactGenerationDaily.csv",
        "FactMonthlySummary.csv",
        "FactDataQuality.csv",
        "FactEvents.csv",
        "FactModelEvaluation.csv",
        "SensorDrift9068Monthly.csv",
    ]
    for name in expected_csvs:
        p = pbi_dir / name
        assert p.exists() and p.stat().st_size > 0, f"Missing Power BI CSV: {name}"


def test_investigations_json_structure():
    recs = json.loads((PROCESSED_DIR / "investigations_2107.json").read_text(encoding="utf-8"))
    assert isinstance(recs, list) and len(recs) > 0
    sample = recs[0]
    for key in ["event_id", "severity", "energy_deviation_kwh", "summary", "hypotheses"]:
        assert key in sample
    assert len(sample["hypotheses"]) >= 1


def test_pdf_report_valid():
    pdf_path = EXPORTS_DIR / "SolarSight_Executive_Report.pdf"
    assert pdf_path.exists() and pdf_path.stat().st_size > 2000
    assert pdf_path.read_bytes().startswith(b"%PDF-")


def test_state_store_roundtrip(tmp_path):
    from solarsight.state_store import get_event_state, upsert_event_state

    db = tmp_path / "test_state.db"
    initial = get_event_state("EVT-TEST-0001", db_path=db)
    assert initial["status"] == "open"
    upsert_event_state("EVT-TEST-0001", "acknowledged", "Verified cloud transient", db_path=db)
    saved = get_event_state("EVT-TEST-0001", db_path=db)
    assert saved["status"] == "acknowledged"
    assert saved["analyst_note"] == "Verified cloud transient"


def test_external_era5_validation_physical_alignment():
    p = PROCESSED_DIR / "external_validation_summary.json"
    assert p.exists()
    ext = json.loads(p.read_text(encoding="utf-8"))
    assert ext["ambient_temp_pearson_r"] > 0.90
    assert ext["poa_vs_ext_ghi_pearson_r"] > 0.85
    assert ext["actual_ac_vs_ext_ghi_pearson_r"] > 0.85


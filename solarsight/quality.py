"""Phase 4: Data quality validation engine for SolarSight.

Never silently fills missing observations with zero. Flags:
- Missing intervals / null measurements
- Physically implausible / out-of-range values
- Upper-clamped or stuck sensor values (constant daylight runs)
- Nighttime generation inconsistencies
- Cross-sensor pyranometer divergence & meter spikes (System 9068)
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from solarsight.config import PLAUSIBILITY_BOUNDS, PROCESSED_DIR


def _flag_stuck(series: pd.Series, window: int = 8) -> pd.Series:
    """Flag runs where a sensor reports the exact same non-zero value >= window steps."""
    nonzero = series.notna() & (series > 1.0)
    same_as_prev = series.eq(series.shift(1)) & nonzero
    # Count consecutive identical non-zero values
    groups = (~same_as_prev).cumsum()
    run_len = same_as_prev.groupby(groups).transform("sum") + 1
    return nonzero & (run_len >= window)


def evaluate_2107_quality(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, list[dict[str, Any]]]:
    """Attach boolean QC flags, build daily fact_data_quality, and issue summary."""
    q = df.copy()
    dc_cap = 893.0

    q["flag_missing_power"] = q["ac_power_kw"].isna()
    q["flag_missing_poa"] = q["poa_irradiance_wm2"].isna()
    q["flag_missing_temp"] = q["ambient_temp_c"].isna()
    q["flag_missing_wind"] = q["wind_speed_ms"].isna()

    q["flag_power_out_of_range"] = q["ac_power_kw"].notna() & (
        (q["ac_power_kw"] < 0.0) | (q["ac_power_kw"] > dc_cap * 1.1)
    )
    lo_p, hi_p = PLAUSIBILITY_BOUNDS["poa_irradiance"]
    q["flag_poa_out_of_range"] = q["poa_irradiance_wm2"].notna() & (
        (q["poa_irradiance_wm2"] < lo_p) | (q["poa_irradiance_wm2"] > hi_p)
    )
    # Specifically detect the 1,400 W/m2 upper clip found in Phase 0
    q["flag_poa_clamped_1400"] = q["poa_irradiance_wm2"].notna() & (q["poa_irradiance_wm2"] >= 1399.0)

    lo_t, hi_t = PLAUSIBILITY_BOUNDS["ambient_temperature"]
    q["flag_temp_out_of_range"] = q["ambient_temp_c"].notna() & (
        (q["ambient_temp_c"] < lo_t) | (q["ambient_temp_c"] > hi_t)
    )

    q["flag_stuck_power"] = _flag_stuck(q["ac_power_kw"], window=12)  # 3+ hours identical > 1 kW
    q["flag_stuck_poa"] = _flag_stuck(q["poa_irradiance_wm2"], window=12)

    # Nighttime generation inconsistency: power > 5 kW when POA explicitly measured <= 5 W/m2
    q["flag_night_generation"] = (
        q["poa_irradiance_wm2"].notna()
        & q["ac_power_kw"].notna()
        & (q["poa_irradiance_wm2"] <= 5.0)
        & (q["ac_power_kw"] > 5.0)
    )

    # Daylight zero generation: POA > 200 W/m2 but AC power <= 1 kW (possible outage/trip!)
    q["flag_daylight_zero_gen"] = (
        q["poa_irradiance_wm2"].notna()
        & q["ac_power_kw"].notna()
        & (q["poa_irradiance_wm2"] > 200.0)
        & (q["ac_power_kw"] <= 1.0)
    )

    # Inverter clipping indicator (pvanalytics-style): output hitting >= 700 kW ceiling
    q["flag_inverter_clipping"] = (
        q["ac_power_kw"].notna()
        & ~q["flag_power_out_of_range"]
        & (q["ac_power_kw"] >= 700.0)
    )

    q["is_valid_for_modeling"] = (
        ~q["flag_missing_power"]
        & ~q["flag_missing_poa"]
        & ~q["flag_missing_temp"]
        & ~q["flag_power_out_of_range"]
        & ~q["flag_poa_out_of_range"]
        & ~q["flag_temp_out_of_range"]
        & ~q["flag_stuck_poa"]
    )

    # Daily fact_data_quality table (star schema grain: asset_id x date)
    daily = (
        q.groupby(["asset_id", "date"], as_index=False)
        .agg(
            expected_intervals=("timestamp_local", "count"),
            valid_intervals=("is_valid_for_modeling", "sum"),
            missing_power_intervals=("flag_missing_power", "sum"),
            missing_poa_intervals=("flag_missing_poa", "sum"),
            missing_temp_intervals=("flag_missing_temp", "sum"),
            missing_wind_intervals=("flag_missing_wind", "sum"),
            power_out_of_range=("flag_power_out_of_range", "sum"),
            poa_out_of_range=("flag_poa_out_of_range", "sum"),
            poa_clamped_1400=("flag_poa_clamped_1400", "sum"),
            stuck_power_intervals=("flag_stuck_power", "sum"),
            stuck_poa_intervals=("flag_stuck_poa", "sum"),
            night_gen_intervals=("flag_night_generation", "sum"),
            daylight_zero_gen_intervals=("flag_daylight_zero_gen", "sum"),
        )
    )
    daily["data_coverage_pct"] = (
        daily["valid_intervals"] / daily["expected_intervals"].replace(0, np.nan) * 100.0
    ).round(2)

    # Issue summary table
    flag_defs = [
        ("missing_power", "flag_missing_power", "high", "Missing AC meter power observation"),
        ("missing_poa", "flag_missing_poa", "high", "Missing POA irradiance observation"),
        ("missing_temp", "flag_missing_temp", "medium", "Missing ambient temperature observation"),
        ("missing_wind", "flag_missing_wind", "low", "Missing wind speed observation"),
        ("power_out_of_range", "flag_power_out_of_range", "high", "AC power < 0 or > 110% DC capacity"),
        ("poa_out_of_range", "flag_poa_out_of_range", "high", "POA < 0 or > 1,450 W/m2"),
        ("poa_clamped_1400", "flag_poa_clamped_1400", "medium", "POA hitting >= 1,399 W/m2 upper clip"),
        ("temp_out_of_range", "flag_temp_out_of_range", "medium", "Ambient temp outside [-40, 55] C"),
        ("stuck_power", "flag_stuck_power", "medium", "AC power stuck > 1 kW for >= 3 hours"),
        ("stuck_poa", "flag_stuck_poa", "medium", "POA stuck > 1 W/m2 for >= 3 hours"),
        ("night_generation", "flag_night_generation", "medium", "AC power > 5 kW when POA <= 5 W/m2"),
        ("daylight_zero_gen", "flag_daylight_zero_gen", "high", "AC power <= 1 kW when POA > 200 W/m2"),
        ("inverter_clipping", "flag_inverter_clipping", "low", "AC power >= 700 kW inverter clipping ceiling"),
    ]
    issues = []
    total = len(q)
    for code, col, severity, desc in flag_defs:
        cnt = int(q[col].sum())
        issues.append(
            {
                "asset_id": "2107",
                "rule_code": code,
                "severity": severity,
                "description": desc,
                "flagged_intervals": cnt,
                "total_intervals": total,
                "pct_of_intervals": round(cnt / total * 100.0, 3) if total else 0.0,
            }
        )
    return q, daily, issues


def evaluate_9068_cross_sensor(irr_9068: pd.DataFrame, mtr_inv_9068: pd.DataFrame) -> dict[str, Any]:
    """Cross-sensor drift & meter spike audit on System 9068 (dual Class A pyranometers)."""
    day_irr = irr_9068[(irr_9068["poa_pad1_tc_wm2"] > 100.0) & (irr_9068["poa_pad2_tc_wm2"] > 100.0)].copy()
    day_irr["abs_diff_wm2"] = day_irr["pad1_minus_pad2_wm2"].abs()
    day_irr["rel_diff_pct"] = (
        day_irr["pad1_minus_pad2_wm2"] / day_irr["poa_pad2_tc_wm2"] * 100.0
    )
    day_irr["month"] = day_irr["timestamp_local"].dt.to_period("M").astype(str)
    monthly_drift = (
        day_irr.groupby("month", as_index=False)
        .agg(
            obs_count=("pad1_minus_pad2_wm2", "count"),
            mean_diff_wm2=("pad1_minus_pad2_wm2", "mean"),
            mae_wm2=("abs_diff_wm2", "mean"),
            median_rel_diff_pct=("rel_diff_pct", "median"),
            pct_gt_5pct_diff=("rel_diff_pct", lambda s: (s.abs() > 5.0).mean() * 100.0),
        )
        .round(3)
    )
    monthly_drift.to_parquet(PROCESSED_DIR / "sensor_drift_9068_monthly.parquet", index=False)

    dc_cap = 4738.0
    mtr = mtr_inv_9068["meter_ac_kw"]
    summary = {
        "asset_id": "9068",
        "nighttime_negative_poa_pad1": int((irr_9068["poa_pad1_wm2"] < 0).sum()),
        "nighttime_negative_poa_pad2": int((irr_9068["poa_pad2_wm2"] < 0).sum()),
        "daylight_obs_compared": int(len(day_irr)),
        "pyranometer_mae_wm2": round(float(day_irr["abs_diff_wm2"].mean()), 2) if len(day_irr) else None,
        "pyranometer_bias_wm2": round(float(day_irr["pad1_minus_pad2_wm2"].mean()), 2) if len(day_irr) else None,
        "pyranometer_pct_gt_5pct_diff": round(float((day_irr["rel_diff_pct"].abs() > 5.0).mean() * 100.0), 2)
        if len(day_irr)
        else None,
        "meter_spike_gt_110pct_cap": int((mtr > dc_cap * 1.1).sum()),
        "meter_negative_lt_minus50kw": int((mtr < -50.0).sum()),
        "meter_min_kw": round(float(mtr.min()), 2) if mtr.notna().any() else None,
        "meter_max_kw": round(float(mtr.max()), 2) if mtr.notna().any() else None,
        "inv_sum_min_kw": round(float(mtr_inv_9068["inverter_sum_ac_kw"].min()), 2)
        if mtr_inv_9068["inverter_sum_ac_kw"].notna().any()
        else None,
        "inv_sum_max_kw": round(float(mtr_inv_9068["inverter_sum_ac_kw"].max()), 2)
        if mtr_inv_9068["inverter_sum_ac_kw"].notna().any()
        else None,
    }
    return summary


def run_quality() -> dict[str, Any]:
    df_2107 = pd.read_parquet(PROCESSED_DIR / "canonical_2107_15m.parquet")
    irr_9068 = pd.read_parquet(PROCESSED_DIR / "canonical_9068_irradiance_5m.parquet")
    mtr_inv_9068 = pd.read_parquet(PROCESSED_DIR / "canonical_9068_meter_vs_inv_5m.parquet")

    q_2107, daily_q, issues_2107 = evaluate_2107_quality(df_2107)
    cross_9068 = evaluate_9068_cross_sensor(irr_9068, mtr_inv_9068)

    q_2107.to_parquet(PROCESSED_DIR / "quality_2107_15m.parquet", index=False)
    daily_q.to_parquet(PROCESSED_DIR / "fact_data_quality.parquet", index=False)
    pd.DataFrame(issues_2107).to_parquet(PROCESSED_DIR / "quality_issues_2107.parquet", index=False)

    summary = {
        "2107_total_intervals": int(len(q_2107)),
        "2107_valid_intervals": int(q_2107["is_valid_for_modeling"].sum()),
        "2107_valid_pct": round(float(q_2107["is_valid_for_modeling"].mean() * 100.0), 2),
        "2107_issues": issues_2107,
        "9068_cross_sensor": cross_9068,
    }
    (PROCESSED_DIR / "quality_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_quality(), indent=2))

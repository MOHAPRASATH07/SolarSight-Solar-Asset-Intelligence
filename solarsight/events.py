"""Phase 7: Residual anomaly detection and persistent event grouping.

Compares fixed threshold vs rolling median/MAD on valid daylight residuals,
groups persistent underperformance into investigation events (never one alert per noise spike),
and quantifies estimated energy shortfall (kWh) without fabricating monetary loss.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from solarsight.config import PROCESSED_DIR


def detect_underperformance_events(
    perf: pd.DataFrame,
    fixed_threshold_kw: float = -120.0,
    min_consecutive_intervals: int = 4,  # >= 1 hour persistent underperformance
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    df = perf.sort_values("timestamp_local").copy()

    # Work strictly on valid daylight observations with modeled expected output
    valid = df[df["is_valid_for_modeling"] & df["residual_kw"].notna() & (df["poa_irradiance_wm2"] > 150.0)].copy()

    # Method 1: Fixed residual threshold
    valid["flag_fixed_underperf"] = valid["residual_kw"] < fixed_threshold_kw

    # Method 2: Rolling median + MAD (robust statistical baseline, 2-week rolling window ~ 500 obs)
    roll_med = valid["residual_kw"].rolling(window=500, min_periods=100, center=False).median()
    roll_abs_dev = (valid["residual_kw"] - roll_med).abs()
    roll_mad = roll_abs_dev.rolling(window=500, min_periods=100, center=False).median() * 1.4826
    valid["mad_threshold_kw"] = (roll_med - 3.0 * roll_mad).clip(upper=-60.0)
    valid["flag_mad_underperf"] = valid["residual_kw"] < valid["mad_threshold_kw"]

    # Primary event grouping uses robust rolling MAD (falling back to fixed where rolling window warms up)
    valid["is_anomaly"] = valid["flag_mad_underperf"].fillna(valid["flag_fixed_underperf"])

    # Break consecutive runs when either anomaly stops OR timestamp gap > 30 min
    time_gap = valid["timestamp_local"].diff() > pd.Timedelta(minutes=30)
    run_break = (~valid["is_anomaly"]) | (valid["is_anomaly"] & ~valid["is_anomaly"].shift(1, fill_value=False)) | time_gap
    valid["run_id"] = run_break.cumsum()

    # Group persistent anomalies into events
    anom = valid[valid["is_anomaly"]].copy()
    events = []
    if len(anom) > 0:
        for _, grp in anom.groupby("run_id"):
            if len(grp) < min_consecutive_intervals:
                continue
            start_ts = grp["timestamp_local"].iloc[0]
            end_ts = grp["timestamp_local"].iloc[-1]
            actual_kwh = float(grp["actual_energy_kwh"].sum())
            expected_kwh = float(grp["expected_energy_kwh"].sum())
            shortfall_kwh = actual_kwh - expected_kwh  # negative = shortfall
            avg_poa = float(grp["poa_irradiance_wm2"].mean())
            avg_temp_c = float(grp["ambient_temp_c"].mean())
            clamped_cnt = int(grp["flag_poa_clamped_1400"].sum())
            zero_gen_cnt = int(grp["flag_daylight_zero_gen"].sum())
            duration_h = len(grp) * 0.25

            abs_sf = abs(shortfall_kwh)
            if abs_sf >= 1000.0 or zero_gen_cnt >= 4:
                severity = "high"
            elif abs_sf >= 300.0:
                severity = "medium"
            else:
                severity = "low"

            # Evidence-strength indicator (no fake root-cause claim!)
            if clamped_cnt > 0:
                data_status = "caution_poa_clipped"
                confidence = "medium"
            elif zero_gen_cnt == len(grp):
                data_status = "valid_zero_output_outage_candidate"
                confidence = "high"
            else:
                data_status = "valid_measurements"
                confidence = "medium"

            events.append(
                {
                    "event_id": f"EVT-2107-{len(events)+1:04d}",
                    "asset_id": "2107",
                    "start_time": start_ts,
                    "end_time": end_ts,
                    "date": start_ts.normalize(),
                    "duration_intervals": int(len(grp)),
                    "duration_hours": round(duration_h, 2),
                    "actual_energy_kwh": round(actual_kwh, 2),
                    "expected_energy_kwh": round(expected_kwh, 2),
                    "energy_deviation_kwh": round(shortfall_kwh, 2),
                    "rel_deviation_pct": round(shortfall_kwh / expected_kwh * 100.0, 2) if expected_kwh > 0 else 0.0,
                    "avg_poa_wm2": round(avg_poa, 1),
                    "avg_ambient_temp_c": round(avg_temp_c, 1),
                    "poa_clamped_intervals": clamped_cnt,
                    "zero_gen_intervals": zero_gen_cnt,
                    "severity": severity,
                    "detection_method": "rolling_median_mad_3sigma",
                    "data_quality_status": data_status,
                    "evidence_confidence": confidence,
                    "investigation_status": "open",
                }
            )

    events_df = pd.DataFrame(events)
    n_days = max(1, int(valid["date"].nunique()))
    method_stats = {
        "operating_days_evaluated": n_days,
        "valid_daylight_intervals": int(len(valid)),
        "fixed_threshold_kw": fixed_threshold_kw,
        "fixed_flagged_intervals": int(valid["flag_fixed_underperf"].sum()),
        "fixed_alerts_per_day": round(float(valid["flag_fixed_underperf"].sum()) / n_days, 2),
        "mad_flagged_intervals": int(valid["flag_mad_underperf"].sum()),
        "mad_alerts_per_day": round(float(valid["flag_mad_underperf"].sum()) / n_days, 2),
        "persistent_events_count": int(len(events_df)),
        "events_per_operating_day": round(len(events_df) / n_days, 3),
        "total_estimated_shortfall_kwh": round(float(events_df["energy_deviation_kwh"].sum()), 2) if len(events_df) else 0.0,
        "note": "PVDAQ lacks ground-truth fault labels; precision/recall are NOT fabricated. False-alert frequency is controlled via rolling MAD + 1-hour persistence grouping.",
    }
    return events_df, valid, method_stats


def run_events() -> dict[str, Any]:
    perf = pd.read_parquet(PROCESSED_DIR / "fact_generation_15m.parquet")
    events_df, valid_anom, stats = detect_underperformance_events(perf)
    events_df.to_parquet(PROCESSED_DIR / "fact_events.parquet", index=False)
    valid_anom[
        [
            "timestamp_local",
            "date",
            "ac_power_kw",
            "expected_ac_kw",
            "residual_kw",
            "mad_threshold_kw",
            "flag_fixed_underperf",
            "flag_mad_underperf",
            "is_anomaly",
        ]
    ].to_parquet(PROCESSED_DIR / "anomaly_residuals_2107.parquet", index=False)
    (PROCESSED_DIR / "events_summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stats


if __name__ == "__main__":
    print(json.dumps(run_events(), indent=2))

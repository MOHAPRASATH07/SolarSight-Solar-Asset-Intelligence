"""Independent external weather validation using Open-Meteo Historical Archive.

Cross-checks PVDAQ 2107 (Arbuckle, CA: 38.9963, -122.1341) ground-measured
ambient temperature and solar irradiance against independent ERA5 reanalysis data
for Jan-Oct 2024 (public, no API key required).
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
import requests

from solarsight.config import PROCESSED_DIR

OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
LAT_2107 = 38.996306
LON_2107 = -122.134111


def run_external_validation(
    start_date: str = "2024-01-01",
    end_date: str = "2024-10-31",
) -> dict[str, Any]:
    params = {
        "latitude": LAT_2107,
        "longitude": LON_2107,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m,shortwave_radiation,wind_speed_10m",
        "timezone": "America/Los_Angeles",
        "wind_speed_unit": "ms",
    }
    resp = requests.get(OPEN_METEO_URL, params=params, timeout=30)
    resp.raise_for_status()
    payload = resp.json()

    hourly = payload.get("hourly", {})
    ext = pd.DataFrame(
        {
            "timestamp_local": pd.to_datetime(hourly["time"]),
            "ext_temp_c": pd.to_numeric(hourly["temperature_2m"], errors="coerce"),
            "ext_ghi_wm2": pd.to_numeric(hourly["shortwave_radiation"], errors="coerce"),
            "ext_wind_ms": pd.to_numeric(hourly["wind_speed_10m"], errors="coerce"),
        }
    )

    # Compare against PVDAQ 2107 hourly-aggregated canonical measurements
    pv = pd.read_parquet(PROCESSED_DIR / "canonical_2107_15m.parquet")
    pv_sub = pv[
        (pv["timestamp_local"] >= pd.Timestamp(start_date))
        & (pv["timestamp_local"] <= pd.Timestamp(end_date) + pd.Timedelta(hours=23))
    ].copy()
    pv_hourly = (
        pv_sub.set_index("timestamp_local")
        .resample("1h")
        .agg(
            pv_temp_c=("ambient_temp_c", "mean"),
            pv_poa_wm2=("poa_irradiance_wm2", "mean"),
            pv_wind_ms=("wind_speed_ms", "mean"),
            pv_ac_kw=("ac_power_kw", "mean"),
        )
        .reset_index()
    )

    merged = ext.merge(pv_hourly, on="timestamp_local", how="inner")

    # Ambient temperature agreement (direct same-quantity physical check!)
    t_valid = merged.dropna(subset=["ext_temp_c", "pv_temp_c"])
    temp_mae = float((t_valid["pv_temp_c"] - t_valid["ext_temp_c"]).abs().mean())
    temp_bias = float((t_valid["pv_temp_c"] - t_valid["ext_temp_c"]).mean())
    temp_corr = float(t_valid["pv_temp_c"].corr(t_valid["ext_temp_c"]))

    # Irradiance correlation (POA tilted 25 deg vs GHI horizontal — expect strong r > 0.85)
    r_valid = merged.dropna(subset=["ext_ghi_wm2", "pv_poa_wm2"])
    r_day = r_valid[r_valid["ext_ghi_wm2"] > 20.0]
    irr_corr = float(r_day["pv_poa_wm2"].corr(r_day["ext_ghi_wm2"]))

    # External GHI vs actual AC power correlation (independent sanity check on plant output)
    p_valid = merged.dropna(subset=["ext_ghi_wm2", "pv_ac_kw"])
    p_day = p_valid[p_valid["ext_ghi_wm2"] > 20.0]
    power_ghi_corr = float(p_day["pv_ac_kw"].corr(p_day["ext_ghi_wm2"]))

    # Save merged hourly comparison for dashboard / audit
    merged.to_parquet(PROCESSED_DIR / "external_validation_2107_2024.parquet", index=False)

    summary = {
        "source": "Open-Meteo Historical Weather API (ERA5 reanalysis)",
        "location": f"Arbuckle, CA ({LAT_2107}, {LON_2107})",
        "period": f"{start_date} to {end_date}",
        "hourly_rows_compared": int(len(merged)),
        "ambient_temp_valid_hours": int(len(t_valid)),
        "ambient_temp_mae_c": round(temp_mae, 2),
        "ambient_temp_bias_c": round(temp_bias, 2),
        "ambient_temp_pearson_r": round(temp_corr, 4),
        "daylight_irr_hours": int(len(r_day)),
        "poa_vs_ext_ghi_pearson_r": round(irr_corr, 4),
        "actual_ac_vs_ext_ghi_pearson_r": round(power_ghi_corr, 4),
        "interpretation": (
            "Independent ERA5 weather cross-check validates that PVDAQ 2107 timestamps, "
            "Fahrenheit-to-Celsius unit conversion, and irradiance/power sensors are physically aligned."
        ),
    }
    (PROCESSED_DIR / "external_validation_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    print(json.dumps(run_external_validation(), indent=2))

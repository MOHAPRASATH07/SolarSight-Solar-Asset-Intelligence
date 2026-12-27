"""Phase 3: Canonical data model, metadata-driven sensor mapping, and unit conversion."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from solarsight.config import PROCESSED_DIR, RAW_DIR

METRIC_ID_RE = re.compile(r"_(\d+)$")


def normalize_timezone(tz_code: Any) -> str:
    """Normalize inconsistent PVDAQ timezone_code values (string vs integer)."""
    if tz_code is None:
        return "UTC"
    if isinstance(tz_code, (int, float)):
        return f"Etc/GMT+{int(tz_code)}" if tz_code >= 0 else f"Etc/GMT{int(tz_code)}"
    s = str(tz_code).strip()
    if s.upper() == "PST8PDT":
        return "America/Los_Angeles"
    return s


def convert_unit(series: pd.Series, source_unit: str) -> tuple[pd.Series, str]:
    """Convert raw numeric measurements into SolarSight canonical units."""
    u = str(source_unit).strip()
    if u in ("F", "degF"):
        return (series - 32.0) * (5.0 / 9.0), "C"
    if u == "mph":
        return series * 0.44704, "m/s"
    if u.lower() == "kw":
        return series, "kW"
    if u.lower() in ("w/m^2", "w/m2"):
        return series, "W/m2"
    if u.lower() in ("degree", "deg"):
        return series, "deg"
    if u in ("C", "degC"):
        return series, "C"
    if u == "m/s":
        return series, "m/s"
    return series, u


def _load_metadata(system_id: str) -> dict[str, Any]:
    path = RAW_DIR / system_id / f"{system_id}_system_metadata.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _metric_lookup(meta: dict[str, Any]) -> dict[str, dict[str, Any]]:
    metrics = meta.get("Metrics", {})
    out: dict[str, dict[str, Any]] = {}
    if isinstance(metrics, dict):
        for mid, info in metrics.items():
            if isinstance(info, dict):
                out[str(mid)] = info
                if info.get("metric_id") is not None:
                    out[str(info["metric_id"])] = info
    return out


def build_dim_asset() -> pd.DataFrame:
    rows = []
    for sys_id in ["2107", "9068"]:
        meta = _load_metadata(sys_id)
        sys_info = meta.get("System", {})
        site_info = meta.get("Site", {})
        mount_dict = meta.get("Mount", {})
        mount0 = next(iter(mount_dict.values()), {}) if isinstance(mount_dict, dict) else {}
        rows.append(
            {
                "asset_id": str(sys_info.get("system_id", sys_id)),
                "public_name": str(sys_info.get("public_name", "")),
                "site_id": str(site_info.get("site_id", "")),
                "location": str(site_info.get("location", "")),
                "climate_type": str(site_info.get("climate_type", "")),
                "latitude": float(site_info.get("latitude", np.nan)),
                "longitude": float(site_info.get("longitude", np.nan)),
                "elevation_m": float(site_info.get("elevation(m)", np.nan)),
                "dc_capacity_kw": float(sys_info.get("power(kW DC)", np.nan)),
                "mount_type": str(mount0.get("type", "")),
                "tracking": str(mount0.get("tracking", "")).lower() == "t",
                "tilt_deg": float(mount0.get("tilt", np.nan)),
                "azimuth_deg": float(mount0.get("azimuth", np.nan)),
                "raw_timezone_code": str(sys_info.get("timezone_code", "")),
                "canonical_timezone": normalize_timezone(sys_info.get("timezone_code")),
                "native_resolution": str(sys_info.get("data_time_resolution", "")),
                "num_metadata_channels": int(sys_info.get("number_data_channels", 0)),
                "role": "primary_mvp" if sys_id == "2107" else "secondary_drift_benchmark",
            }
        )
    return pd.DataFrame(rows)


def build_dim_sensor(system_ids: list[str] | None = None) -> pd.DataFrame:
    if system_ids is None:
        system_ids = ["2107", "9068"]
    rows = []
    for sys_id in system_ids:
        meta = _load_metadata(sys_id)
        lookup = _metric_lookup(meta)
        for mid, info in lookup.items():
            # Deduplicate dict entries where key != metric_id
            if str(info.get("metric_id", mid)) != mid:
                continue
            src_unit = str(info.get("units", ""))
            _, canon_unit = convert_unit(pd.Series(dtype=float), src_unit)
            rows.append(
                {
                    "sensor_id": f"{sys_id}_{mid}",
                    "asset_id": sys_id,
                    "metric_id": str(mid),
                    "source_sensor_name": str(info.get("sensor_name", "")),
                    "common_name": str(info.get("common_name", "")),
                    "source_unit": src_unit,
                    "canonical_unit": canon_unit,
                    "whole_or_part": str(info.get("whole_or_part", "")),
                }
            )
    return pd.DataFrame(rows).drop_duplicates(subset=["sensor_id"]).reset_index(drop=True)


def _concat_csvs(paths: list[Path], local_tz: str = "America/Los_Angeles") -> pd.DataFrame:
    """Concatenate CSVs while normalizing mixed local/UTC timestamp column names.

    In PVDAQ 2107, historical/2024 files use `measured_on` (local time), whereas
    2025 irradiance and environment files switched to `utc_measured_on` (UTC).
    """
    dfs = []
    for p in paths:
        df = pd.read_csv(p, low_memory=False)
        if "measured_on" in df.columns:
            ts = pd.to_datetime(df["measured_on"], errors="coerce")
        elif "utc_measured_on" in df.columns:
            ts_utc = pd.to_datetime(df["utc_measured_on"], errors="coerce", utc=True)
            ts = ts_utc.dt.tz_convert(local_tz).dt.tz_localize(None)
        else:
            raise KeyError(f"No recognized timestamp column in {p.name}: {list(df.columns)}")
        df["measured_on"] = ts
        df["source_file"] = p.name
        dfs.append(df)
    return pd.concat(dfs, ignore_index=True)


def build_canonical_2107() -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build harmonized 15-minute canonical dataset for PVDAQ 2107 across all years."""
    sys_dir = RAW_DIR / "2107"
    meta = _load_metadata("2107")
    lookup = _metric_lookup(meta)

    meter_raw = _concat_csvs(
        [
            sys_dir / "2107_meter_15m_data.csv",
            sys_dir / "2107_meter_15m_data_2024.csv",
            sys_dir / "2107_meter_15m_data_2025.csv",
        ]
    )
    irr_raw = _concat_csvs(
        [
            sys_dir / "2107_irradiance_data.csv",
            sys_dir / "2107_irradiance_data_2024.csv",
            sys_dir / "2107_irradiance_15m_data_2025.csv",
        ]
    )
    env_raw = _concat_csvs(
        [
            sys_dir / "2107_environment_data.csv",
            sys_dir / "2107_environment_data_2024.csv",
            sys_dir / "2107_environment_15m_data_2025.csv",
        ]
    )

    lineage: dict[str, Any] = {
        "meter_raw_rows": int(len(meter_raw)),
        "irradiance_raw_rows": int(len(irr_raw)),
        "environment_raw_rows": int(len(env_raw)),
        "meter_duplicates": int(meter_raw.duplicated(subset=["measured_on"]).sum()),
        "irradiance_duplicates": int(irr_raw.duplicated(subset=["measured_on"]).sum()),
        "environment_duplicates": int(env_raw.duplicated(subset=["measured_on"]).sum()),
        "unit_conversions": [],
    }

    # Resolve units strictly from metadata metric_id
    def resolve_and_convert(df: pd.DataFrame, col: str, canonical_name: str) -> pd.Series:
        m = METRIC_ID_RE.search(col)
        mid = m.group(1) if m else ""
        src_unit = str(lookup.get(mid, {}).get("units", ""))
        raw_vals = pd.to_numeric(df[col], errors="coerce")
        conv_vals, canon_unit = convert_unit(raw_vals, src_unit)
        lineage["unit_conversions"].append(
            {
                "source_column": col,
                "metric_id": mid,
                "canonical_column": canonical_name,
                "source_unit": src_unit,
                "canonical_unit": canon_unit,
                "converted": src_unit != canon_unit,
            }
        )
        return conv_vals

    # Meter (15-min) — keep raw values + deduplicate exact timestamps keeping latest file order
    meter_col = "meter_revenue_grade_ac_output_meter_149578"
    meter = pd.DataFrame(
        {
            "timestamp_local": meter_raw["measured_on"],
            "ac_power_kw": resolve_and_convert(meter_raw, meter_col, "ac_power_kw"),
            "meter_source_file": meter_raw["source_file"],
        }
    ).dropna(subset=["timestamp_local"])
    meter = meter.sort_values("timestamp_local").drop_duplicates(
        subset=["timestamp_local"], keep="last"
    )

    # Irradiance (mixed 5-min + 15-min -> aggregate observed points onto 15-min grid, no zero-fill!)
    irr_col = "poa_irradiance_o_149574"
    irr = pd.DataFrame(
        {
            "timestamp_local": irr_raw["measured_on"],
            "poa_irradiance_wm2": resolve_and_convert(irr_raw, irr_col, "poa_irradiance_wm2"),
        }
    ).dropna(subset=["timestamp_local"])
    irr = irr.sort_values("timestamp_local").drop_duplicates(
        subset=["timestamp_local"], keep="last"
    )
    irr_15m = (
        irr.set_index("timestamp_local")
        .resample("15min", label="right", closed="right")
        .agg(
            poa_irradiance_wm2=("poa_irradiance_wm2", "mean"),
            poa_obs_count=("poa_irradiance_wm2", "count"),
        )
        .reset_index()
    )
    # Preserve NaN when zero observations occurred in the interval
    irr_15m.loc[irr_15m["poa_obs_count"] == 0, "poa_irradiance_wm2"] = np.nan

    # Environment (15-min, imperial -> metric)
    temp_col = "ambient_temperature_o_149575"
    ws_col = "wind_speed_o_149576"
    wd_col = "wind_direction_o_149577"
    env = pd.DataFrame(
        {
            "timestamp_local": env_raw["measured_on"],
            "ambient_temp_f_raw": pd.to_numeric(env_raw[temp_col], errors="coerce"),
            "ambient_temp_c": resolve_and_convert(env_raw, temp_col, "ambient_temp_c"),
            "wind_speed_mph_raw": pd.to_numeric(env_raw[ws_col], errors="coerce"),
            "wind_speed_ms": resolve_and_convert(env_raw, ws_col, "wind_speed_ms"),
            "wind_direction_deg": resolve_and_convert(env_raw, wd_col, "wind_direction_deg"),
        }
    ).dropna(subset=["timestamp_local"])
    env = env.sort_values("timestamp_local").drop_duplicates(
        subset=["timestamp_local"], keep="last"
    )
    env_15m = (
        env.set_index("timestamp_local")
        .resample("15min", label="right", closed="right")
        .mean()
        .reset_index()
    )

    # Full continuous 15-minute spine covering observed meter range (explicitly exposes gaps!)
    t_min = meter["timestamp_local"].min()
    t_max = meter["timestamp_local"].max()
    spine = pd.DataFrame({"timestamp_local": pd.date_range(t_min, t_max, freq="15min")})

    merged = (
        spine.merge(meter, on="timestamp_local", how="left")
        .merge(irr_15m, on="timestamp_local", how="left")
        .merge(env_15m, on="timestamp_local", how="left")
    )
    merged["asset_id"] = "2107"
    merged["interval_hours"] = 0.25
    # Correct physical integration: kWh = kW * 0.25 h (NaN stays NaN, never zero!)
    merged["actual_energy_kwh"] = merged["ac_power_kw"] * merged["interval_hours"]
    merged["is_daylight_poa"] = merged["poa_irradiance_wm2"] > 20.0
    merged["date"] = merged["timestamp_local"].dt.normalize()
    merged["year"] = merged["timestamp_local"].dt.year
    merged["month"] = merged["timestamp_local"].dt.month
    merged["hour"] = merged["timestamp_local"].dt.hour

    lineage["canonical_rows"] = int(len(merged))
    lineage["date_start"] = str(t_min)
    lineage["date_end"] = str(t_max)
    return merged, lineage


def build_canonical_9068_validation() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build dual-pyranometer & meter-vs-inverter validation tables for PVDAQ 9068."""
    sys_dir = RAW_DIR / "9068"

    irr_raw = pd.read_csv(sys_dir / "9068_irradiance_data_20240101_20250430.csv", low_memory=False)
    irr = pd.DataFrame(
        {
            "asset_id": "9068",
            "timestamp_local": pd.to_datetime(irr_raw["measured_on"], errors="coerce"),
            "poa_pad1_wm2": pd.to_numeric(
                irr_raw["pyranometer_(class_a)_pad_1_poa_irradiance_(w/m2)_o_149723"],
                errors="coerce",
            ),
            "poa_pad1_tc_wm2": pd.to_numeric(
                irr_raw["pyranometer_(class_a)_pad_1_poa_irradiance_temp_compensated_(w/m2)_o_149724"],
                errors="coerce",
            ),
            "poa_pad2_wm2": pd.to_numeric(
                irr_raw["pyranometer_(class_a)_pad_2_poa_irradiance_(w/m2)_o_149725"],
                errors="coerce",
            ),
            "poa_pad2_tc_wm2": pd.to_numeric(
                irr_raw["pyranometer_(class_a)_pad_2_poa_irradiance_temp_compensated_(w/m2)_o_149726"],
                errors="coerce",
            ),
        }
    ).dropna(subset=["timestamp_local"])
    irr["pad1_minus_pad2_wm2"] = irr["poa_pad1_tc_wm2"] - irr["poa_pad2_tc_wm2"]

    ac_raw = pd.read_csv(sys_dir / "9068_ac_power_data_20240101_20250430.csv", low_memory=False)
    mtr_raw = pd.read_csv(sys_dir / "9068_meter_data_20240101_20250430.csv", low_memory=False)
    ac_raw["timestamp_local"] = pd.to_datetime(ac_raw["measured_on"], errors="coerce")
    mtr_raw["timestamp_local"] = pd.to_datetime(mtr_raw["measured_on"], errors="coerce")

    inv_cols = [c for c in ac_raw.columns if c.startswith("inverter_") and "ac_power" in c and "module" in c]
    ac = pd.DataFrame(
        {
            "asset_id": "9068",
            "timestamp_local": ac_raw["timestamp_local"],
            "inverter_sum_ac_kw": ac_raw[inv_cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=1),
            "inv1_ac_kw": pd.to_numeric(ac_raw["inverter_1_ac_power_(kw)_inv_150143"], errors="coerce"),
            "inv2_ac_kw": pd.to_numeric(ac_raw["inverter_2_ac_power_(kw)_inv_150144"], errors="coerce"),
        }
    )
    mtr = pd.DataFrame(
        {
            "timestamp_local": mtr_raw["timestamp_local"],
            "meter_ac_kw": pd.to_numeric(mtr_raw["meter_ac_power_(kw)_meter_150150"], errors="coerce"),
        }
    )
    meter_vs_inv = ac.merge(mtr, on="timestamp_local", how="outer").sort_values("timestamp_local")
    meter_vs_inv["meter_minus_inv_kw"] = meter_vs_inv["meter_ac_kw"] - meter_vs_inv["inverter_sum_ac_kw"]
    return irr, meter_vs_inv


def run_canonical() -> dict[str, Any]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    dim_asset = build_dim_asset()
    dim_sensor = build_dim_sensor()
    df_2107, lineage_2107 = build_canonical_2107()
    irr_9068, mtr_inv_9068 = build_canonical_9068_validation()

    dim_asset.to_parquet(PROCESSED_DIR / "dim_asset.parquet", index=False)
    dim_sensor.to_parquet(PROCESSED_DIR / "dim_sensor.parquet", index=False)
    df_2107.to_parquet(PROCESSED_DIR / "canonical_2107_15m.parquet", index=False)
    irr_9068.to_parquet(PROCESSED_DIR / "canonical_9068_irradiance_5m.parquet", index=False)
    mtr_inv_9068.to_parquet(PROCESSED_DIR / "canonical_9068_meter_vs_inv_5m.parquet", index=False)

    lineage_path = PROCESSED_DIR / "lineage_2107.json"
    lineage_path.write_text(json.dumps(lineage_2107, indent=2), encoding="utf-8")
    return {
        "dim_asset_rows": len(dim_asset),
        "dim_sensor_rows": len(dim_sensor),
        "canonical_2107_rows": len(df_2107),
        "irr_9068_rows": len(irr_9068),
        "mtr_inv_9068_rows": len(mtr_inv_9068),
        "lineage_2107": lineage_2107,
    }


if __name__ == "__main__":
    summary = run_canonical()
    print(json.dumps(summary, indent=2))

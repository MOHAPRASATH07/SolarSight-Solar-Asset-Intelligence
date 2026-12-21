"""Phase 0 dataset feasibility audit for NREL PVDAQ systems 2107 and 9068.

Inspects downloaded metadata JSONs and sample CSV files to answer:
- Site/system configuration, capacity, mounting, timezone, location
- Available sensor channels, types, and units (from metadata and CSV headers)
- Time coverage, native sampling interval, and duplicate timestamps
- Missing-value percentages and timestamp gap counts
- Suitability for energy calculation and expected-generation modelling
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

AUDIT_DIR = Path("data/raw/phase0_audit")
OUT_JSON = Path("data/raw/phase0_audit/audit_summary.json")


def load_metadata_summary(meta_path: Path) -> dict[str, Any]:
    with meta_path.open("r", encoding="utf-8") as f:
        meta = json.load(f)

    top_keys = list(meta.keys())
    site = meta.get("Site", {})
    system = meta.get("System", {})
    mount = meta.get("Mount", {})
    metrics = meta.get("Metrics", {})
    inverters = meta.get("Inverters", {})
    meters = meta.get("Meters", {})
    arrays = meta.get("Array", {})
    modules = meta.get("Modules", {})

    metric_rows = []
    if isinstance(metrics, dict):
        for mid, info in metrics.items():
            if isinstance(info, dict):
                metric_rows.append(
                    {
                        "metric_id": mid,
                        "sensor_name": info.get("sensor_name"),
                        "common_name": info.get("common_name"),
                        "type": info.get("type"),
                        "units": info.get("units"),
                        "whole_or_part": info.get("whole_or_part"),
                        "calc_details": info.get("calc_details"),
                    }
                )
    elif isinstance(metrics, list):
        for info in metrics:
            if isinstance(info, dict):
                metric_rows.append(
                    {
                        "metric_id": info.get("metric_id"),
                        "sensor_name": info.get("sensor_name"),
                        "common_name": info.get("common_name"),
                        "type": info.get("type"),
                        "units": info.get("units"),
                    }
                )

    type_counts: dict[str, int] = {}
    unit_counts: dict[str, int] = {}
    for row in metric_rows:
        t = str(row.get("type"))
        u = str(row.get("units"))
        type_counts[t] = type_counts.get(t, 0) + 1
        unit_counts[u] = unit_counts.get(u, 0) + 1

    return {
        "file": str(meta_path),
        "top_keys": top_keys,
        "site": site,
        "system": system,
        "mount": mount,
        "array": arrays,
        "modules": modules,
        "num_inverters": len(inverters) if isinstance(inverters, (dict, list)) else 0,
        "num_meters": len(meters) if isinstance(meters, (dict, list)) else 0,
        "num_metrics": len(metric_rows),
        "metric_type_counts": dict(sorted(type_counts.items(), key=lambda x: -x[1])),
        "metric_unit_counts": dict(sorted(unit_counts.items(), key=lambda x: -x[1])),
        "sample_metrics": metric_rows[:15],
        "all_metrics": metric_rows,
    }


def audit_csv(csv_path: Path) -> dict[str, Any]:
    df = pd.read_csv(csv_path, low_memory=False)
    cols = list(df.columns)
    ts_col = cols[0]
    ts = pd.to_datetime(df[ts_col], errors="coerce")
    invalid_ts = int(ts.isna().sum())
    dup_ts = int(ts.duplicated().sum())
    ts_valid = ts.dropna().sort_values()

    if len(ts_valid) >= 2:
        diffs = ts_valid.diff().dropna()
        mode_diff = diffs.mode()
        expected_step = mode_diff.iloc[0] if not mode_diff.empty else None
        diff_counts = {str(k): int(v) for k, v in diffs.value_counts().head(5).items()}
        t_min = ts_valid.iloc[0]
        t_max = ts_valid.iloc[-1]
        if expected_step and expected_step.total_seconds() > 0:
            expected_intervals = int(((t_max - t_min) / expected_step)) + 1
            unique_valid_ts = int(ts_valid.nunique())
            missing_intervals = max(0, expected_intervals - unique_valid_ts)
            gap_count = int((diffs > expected_step).sum())
        else:
            expected_intervals = None
            missing_intervals = None
            gap_count = None
    else:
        expected_step = None
        diff_counts = {}
        t_min = None
        t_max = None
        expected_intervals = None
        missing_intervals = None
        gap_count = None

    data_cols = cols[1:]
    null_pct_by_col = {
        c: round(float(df[c].isna().mean() * 100.0), 2) for c in data_cols
    }
    avg_null_pct = (
        round(sum(null_pct_by_col.values()) / len(null_pct_by_col), 2)
        if null_pct_by_col
        else 0.0
    )
    fully_null_cols = [c for c, p in null_pct_by_col.items() if p == 100.0]

    # Sample stats for first few numeric columns
    numeric_preview = {}
    for c in data_cols[:8]:
        s = pd.to_numeric(df[c], errors="coerce")
        if s.notna().any():
            numeric_preview[c] = {
                "min": round(float(s.min()), 3),
                "median": round(float(s.median()), 3),
                "max": round(float(s.max()), 3),
                "null_pct": null_pct_by_col[c],
            }

    return {
        "file": csv_path.name,
        "size_mib": round(csv_path.stat().st_size / (1024 * 1024), 2),
        "rows": int(len(df)),
        "columns": int(len(cols)),
        "timestamp_col": ts_col,
        "sample_timestamps": [str(x) for x in df[ts_col].head(3).tolist()],
        "start_time": str(t_min),
        "end_time": str(t_max),
        "invalid_timestamps": invalid_ts,
        "duplicate_timestamps": dup_ts,
        "modal_interval": str(expected_step),
        "top_intervals": diff_counts,
        "expected_intervals": expected_intervals,
        "missing_intervals": missing_intervals,
        "gap_events_gt_modal": gap_count,
        "avg_null_pct": avg_null_pct,
        "fully_null_col_count": len(fully_null_cols),
        "column_names_preview": data_cols[:20],
        "numeric_preview": numeric_preview,
    }


def main() -> None:
    report: dict[str, Any] = {}
    for sys_id in ["2107", "9068"]:
        sys_dir = AUDIT_DIR / sys_id
        if not sys_dir.exists():
            report[sys_id] = {"error": "directory not found"}
            continue
        meta_files = sorted(sys_dir.glob("*_metadata.json"))
        csv_files = sorted(sys_dir.glob("*.csv"))
        sys_report: dict[str, Any] = {
            "metadata": load_metadata_summary(meta_files[0]) if meta_files else None,
            "csv_audits": [audit_csv(p) for p in csv_files],
        }
        report[sys_id] = sys_report

    OUT_JSON.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"Wrote {OUT_JSON}")

    # Compact console summary
    for sys_id, data in report.items():
        print(f"\n=== SYSTEM {sys_id} ===")
        meta = data.get("metadata") or {}
        print("Top metadata keys:", meta.get("top_keys"))
        site = meta.get("site") or {}
        system = meta.get("system") or {}
        print(
            f"Name: {system.get('public_name')} | Power(W): {system.get('power')} | "
            f"Lat/Lon: {site.get('latitude')}, {site.get('longitude')} | "
            f"TZ: {site.get('time_zone')} | Elev: {site.get('elevation')}"
        )
        print(
            f"Metrics: {meta.get('num_metrics')} | Inverters: {meta.get('num_inverters')} | "
            f"Meters: {meta.get('num_meters')}"
        )
        print("Metric types:", meta.get("metric_type_counts"))
        print("Metric units:", meta.get("metric_unit_counts"))
        for c in data.get("csv_audits", []):
            print(
                f"  - {c['file']} ({c['size_mib']} MiB): rows={c['rows']:,}, cols={c['columns']}, "
                f"interval={c['modal_interval']}, range={c['start_time']}..{c['end_time']}, "
                f"dups={c['duplicate_timestamps']}, missing_ts={c['missing_intervals']}, "
                f"avg_null={c['avg_null_pct']}%, full_null_cols={c['fully_null_col_count']}"
            )


if __name__ == "__main__":
    main()

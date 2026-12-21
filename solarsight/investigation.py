"""Phase 8: Deterministic, evidence-based investigation engine.

Generates structured investigation hypotheses strictly from observed data
(no hallucinated root causes, no unverified component fault claims).
"""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from solarsight.config import PROCESSED_DIR


def build_investigation_records(events_df: pd.DataFrame) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if len(events_df) == 0:
        return records

    for _, row in events_df.iterrows():
        hypotheses = []
        if row["zero_gen_intervals"] >= max(2, row["duration_intervals"] * 0.5):
            hypotheses.append(
                {
                    "category": "possible_outage_or_curtailment",
                    "evidence": f"{row['zero_gen_intervals']}/{row['duration_intervals']} intervals showed <=1 kW AC while avg POA was {row['avg_poa_wm2']} W/m2.",
                    "strength": "strong",
                }
            )
        if row["poa_clamped_intervals"] > 0:
            hypotheses.append(
                {
                    "category": "irradiance_sensor_clipping",
                    "evidence": f"{row['poa_clamped_intervals']} intervals hit >=1,399 W/m2 sensor ceiling, inflating expected output.",
                    "strength": "moderate",
                }
            )
        if row["avg_ambient_temp_c"] >= 35.0:
            hypotheses.append(
                {
                    "category": "elevated_thermal_loss_context",
                    "evidence": f"High avg ambient temp ({row['avg_ambient_temp_c']} C) — actual module temp may exceed Faiman estimate (no module temp sensor on 2107).",
                    "strength": "moderate",
                }
            )
        if not hypotheses:
            hypotheses.append(
                {
                    "category": "unexplained_persistent_underperformance",
                    "evidence": (
                        f"Actual {row['actual_energy_kwh']} kWh vs expected {row['expected_energy_kwh']} kWh "
                        f"({row['rel_deviation_pct']}%) over {row['duration_hours']} h with valid sensors. "
                        "Possible causes include soiling, partial shading, inverter trip, or grid curtailment — requires field verification."
                    ),
                    "strength": "indeterminate",
                }
            )

        summary_text = (
            f"During {row['start_time']} to {row['end_time']} ({row['duration_hours']} h), "
            f"System 2107 generated {row['actual_energy_kwh']:,.1f} kWh against a pvlib estimate of "
            f"{row['expected_energy_kwh']:,.1f} kWh (deviation: {row['energy_deviation_kwh']:,.1f} kWh, "
            f"{row['rel_deviation_pct']:.1f}%). Primary evidence status: {row['data_quality_status']}. "
            "Available telemetry is insufficient to claim a confirmed faulty component without maintenance logs."
        )

        records.append(
            {
                "event_id": row["event_id"],
                "asset_id": row["asset_id"],
                "start_time": str(row["start_time"]),
                "end_time": str(row["end_time"]),
                "severity": row["severity"],
                "energy_deviation_kwh": float(row["energy_deviation_kwh"]),
                "rel_deviation_pct": float(row["rel_deviation_pct"]),
                "evidence_confidence": row["evidence_confidence"],
                "summary": summary_text,
                "hypotheses": hypotheses,
            }
        )
    return records


def run_investigation() -> dict[str, Any]:
    events_df = pd.read_parquet(PROCESSED_DIR / "fact_events.parquet")
    records = build_investigation_records(events_df)
    out_path = PROCESSED_DIR / "investigations_2107.json"
    out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return {"investigation_count": len(records), "output_path": str(out_path)}


if __name__ == "__main__":
    print(json.dumps(run_investigation(), indent=2))

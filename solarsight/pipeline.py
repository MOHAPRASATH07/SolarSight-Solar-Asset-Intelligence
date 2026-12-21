"""End-to-end SolarSight pipeline runner (Phases 2-8 + BI/Excel exports)."""

from __future__ import annotations

import json

from solarsight.analytics import run_analytics
from solarsight.canonical import run_canonical
from solarsight.events import run_events
from solarsight.excel_export import build_excel_workbook
from solarsight.ingest import ingest_all
from solarsight.investigation import run_investigation
from solarsight.modeling import run_modeling
from solarsight.quality import run_quality


def run_all(skip_ingest: bool = True) -> dict:
    summary = {}
    if not skip_ingest:
        summary["phase2_ingest"] = ingest_all()
    print("[Phase 3] Canonical data model & unit conversion...")
    summary["phase3_canonical"] = run_canonical()
    print("[Phase 4] Data quality engine...")
    summary["phase4_quality"] = run_quality()
    print("[Phase 6] Expected-generation modelling (chronological holdout)...")
    summary["phase6_modeling"] = run_modeling()
    print("[Phase 7] Anomaly & persistent event detection...")
    summary["phase7_events"] = run_events()
    print("[Phase 8] Evidence-based investigation summaries...")
    summary["phase8_investigation"] = run_investigation()
    print("[Phase 5] DuckDB star schema, SQL views & Power BI exports...")
    summary["phase5_analytics"] = run_analytics()
    print("[BI/Excel] Building Excel audit & reconciliation workbook...")
    summary["excel_workbook"] = build_excel_workbook()
    print("Pipeline complete.")
    return summary


if __name__ == "__main__":
    res = run_all(skip_ingest=True)
    print(json.dumps({k: ("ok" if isinstance(v, dict) else v) for k, v in res.items()}, indent=2))

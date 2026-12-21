"""Generate executive PDF report for SolarSight using fpdf2."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from solarsight.config import DUCKDB_PATH, EXPORTS_DIR, PROCESSED_DIR


def _safe_text(s: Any) -> str:
    return str(s).encode("latin-1", "replace").decode("latin-1")


def generate_pdf_report() -> dict[str, Any]:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORTS_DIR / "SolarSight_Executive_Report.pdf"

    analytics = json.loads((PROCESSED_DIR / "analytics_summary.json").read_text(encoding="utf-8"))
    quality = json.loads((PROCESSED_DIR / "quality_summary.json").read_text(encoding="utf-8"))
    modeling = json.loads((PROCESSED_DIR / "modeling_summary.json").read_text(encoding="utf-8"))
    events = json.loads((PROCESSED_DIR / "events_summary.json").read_text(encoding="utf-8"))
    ext_path = PROCESSED_DIR / "external_validation_summary.json"
    ext = json.loads(ext_path.read_text(encoding="utf-8")) if ext_path.exists() else None

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        top_events = con.execute(
            """
            SELECT event_id, event_date, duration_hours, actual_energy_kwh,
                   expected_energy_kwh, energy_deviation_kwh, severity
            FROM v_events_enriched
            ORDER BY energy_deviation_kwh ASC
            LIMIT 10
            """
        ).fetchall()
    finally:
        con.close()

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title Banner
    pdf.set_fill_color(27, 54, 93)
    pdf.rect(0, 0, 210, 32, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(12, 8)
    pdf.cell(0, 8, "SolarSight Executive Performance Report")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(12, 18)
    gen_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pdf.cell(0, 6, _safe_text(f"Primary Asset: PVDAQ 2107 (Arbuckle, CA - 893 kW DC) | Generated: {gen_ts}"))

    pdf.set_text_color(30, 30, 30)
    pdf.ln(22)

    # Section 1: KPI Summary
    k = analytics["kpi_snapshot_2107"]
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "1. Portfolio & Energy Performance Snapshot (PVDAQ 2107)", ln=True)
    pdf.set_font("Helvetica", "", 10)
    dev_pct = (k["total_deviation_kwh"] / k["total_expected_kwh"] * 100.0) if k["total_expected_kwh"] else 0.0
    lines = [
        f"Operating Days Covered: {k['total_days']:,}",
        f"Total Actual Meter Energy: {k['total_actual_kwh']:,.1f} kWh",
        f"Matched Actual Energy (valid baseline): {k['total_matched_actual_kwh']:,.1f} kWh",
        f"Expected Energy (pvlib PVWatts): {k['total_expected_kwh']:,.1f} kWh",
        f"Energy Deviation (Matched Actual - Expected): {k['total_deviation_kwh']:,.1f} kWh ({dev_pct:.1f}%)",
        f"Valid Intervals Passing Quality Checks: {quality['2107_valid_pct']:.2f}% ({quality['2107_valid_intervals']:,} / {quality['2107_total_intervals']:,})",
    ]
    for line in lines:
        pdf.cell(0, 6, _safe_text(f"- {line}"), ln=True)

    pdf.ln(4)
    # Section 2: Model Evaluation
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "2. Expected-Generation Model Evaluation (Chronological Holdout)", ln=True)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(
        0,
        6,
        _safe_text(
            f"Train: {modeling['train_dates']} ({modeling['train_obs']:,} obs) | "
            f"Test Holdout: {modeling['test_dates']} ({modeling['test_obs']:,} obs)"
        ),
        ln=True,
    )
    pdf.set_font("Helvetica", "B", 9)
    col_w = [40, 20, 26, 26, 26, 26, 22]
    headers = ["Model", "Split", "MAE (kW)", "RMSE (kW)", "NMAE (%)", "Bias (kW)", "R2"]
    for w, h in zip(col_w, headers):
        pdf.cell(w, 7, h, border=1, align="C")
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    for m in modeling["metrics"]:
        if m["split"] != "test":
            continue
        vals = [
            m["model_name"],
            m["split"],
            f"{m['mae_kw']:.2f}",
            f"{m['rmse_kw']:.2f}",
            f"{m['nmae_pct_cap']:.2f}%",
            f"{m['bias_kw']:.2f}",
            f"{m['r2']:.4f}",
        ]
        for w, v in zip(col_w, vals):
            pdf.cell(w, 6, _safe_text(v), border=1, align="C")
        pdf.ln()

    pdf.ln(4)
    # Section 3: Event Detection & Top Shortfall Events
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "3. Underperformance Event Detection & Noise Control", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(
        0,
        5.5,
        _safe_text(
            f"Across {events['operating_days_evaluated']:,} operating days, fixed threshold (-120 kW) flagged "
            f"{events['fixed_flagged_intervals']:,} intervals ({events['fixed_alerts_per_day']:.2f}/day). "
            f"Rolling Median + 3xMAD reduced this to {events['mad_flagged_intervals']:,} intervals "
            f"({events['mad_alerts_per_day']:.2f}/day). Grouping runs >=1 hour yielded "
            f"{events['persistent_events_count']} persistent investigation events "
            f"(total estimated shortfall: {events['total_estimated_shortfall_kwh']:,.1f} kWh)."
        ),
    )
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 8)
    ecols = [30, 26, 18, 28, 28, 30, 24]
    eheaders = ["Event ID", "Date", "Hours", "Actual kWh", "Expected kWh", "Deviation kWh", "Severity"]
    for w, h in zip(ecols, eheaders):
        pdf.cell(w, 6, h, border=1, align="C")
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for row in top_events:
        vals = [row[0], str(row[1]), f"{row[2]:.2f}", f"{row[3]:,.1f}", f"{row[4]:,.1f}", f"{row[5]:,.1f}", row[6]]
        for w, v in zip(ecols, vals):
            pdf.cell(w, 5.5, _safe_text(v), border=1, align="C")
        pdf.ln()

    pdf.ln(4)
    # Section 4: Cross-Sensor Audit (9068) & External Weather Cross-Check
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "4. Independent Data Validation & Cross-Sensor Audit", ln=True)
    pdf.set_font("Helvetica", "", 9.5)
    cs = quality["9068_cross_sensor"]
    pdf.multi_cell(
        0,
        5.5,
        _safe_text(
            f"PVDAQ 9068 Dual-Pyranometer Audit: {cs['daylight_obs_compared']:,} daylight intervals compared. "
            f"MAE = {cs['pyranometer_mae_wm2']} W/m2, Bias = {cs['pyranometer_bias_wm2']} W/m2, "
            f"and {cs['pyranometer_pct_gt_5pct_diff']}% of observations diverged by >5%. "
            f"Revenue meter showed {cs['meter_spike_gt_110pct_cap']:,} spikes >110% DC capacity "
            f"(max {cs['meter_max_kw']:,.0f} kW vs clean inverter sum max {cs['inv_sum_max_kw']:,.1f} kW)."
        ),
    )
    if ext:
        pdf.ln(2)
        pdf.multi_cell(
            0,
            5.5,
            _safe_text(
                f"External Weather Cross-Check ({ext['source']}, {ext['period']}): "
                f"Ambient temp vs ERA5 MAE = {ext['ambient_temp_mae_c']} C, bias = {ext['ambient_temp_bias_c']} C, "
                f"Pearson r = {ext['ambient_temp_pearson_r']}. Daylight POA vs external GHI r = {ext['poa_vs_ext_ghi_pearson_r']}; "
                f"actual AC power vs external GHI r = {ext['actual_ac_vs_ext_ghi_pearson_r']}."
            ),
        )

    pdf.ln(4)
    # Section 5: Honest Limitations
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(pdf.epw, 8, "5. Methodology & Honest Limitations", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9.5)
    lims = [
        "No ground-truth component fault labels exist in PVDAQ; supervised fault precision/recall are NOT fabricated.",
        "Energy shortfall (kWh) is NOT converted to monetary loss without a verified commercial tariff.",
        "PVDAQ 2107 lacks a module-temperature sensor; cell temperature is estimated using pvlib Faiman model.",
        "Missing telemetry is preserved and flagged as invalid rather than silently filled with zero.",
    ]
    for lim in lims:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5.2, _safe_text(f"- {lim}"))

    pdf.output(str(out_path))
    return {"pdf_path": str(out_path), "size_bytes": out_path.stat().st_size}


if __name__ == "__main__":
    print(json.dumps(generate_pdf_report(), indent=2))

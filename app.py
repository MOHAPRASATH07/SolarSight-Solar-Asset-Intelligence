"""SolarSight — Executive Solar Asset Performance Dashboard.

Clean, operator-focused interface modeled after modern commercial renewable APM
platforms (Power Factors Unity / AlsoEnergy PowerTrack / sunalysis):
- Zero developer jargon, formulas, or walls of text
- High-contrast KPI cards, clean charts, and quick date-range controls
- Every control is backed by real processed plant telemetry
"""

from __future__ import annotations

import io
import json
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from solarsight.config import DUCKDB_PATH, EXPORTS_DIR, PROCESSED_DIR
from solarsight.state_store import get_all_event_states, get_event_state, upsert_event_state

st.set_page_config(
    page_title="SolarSight — Solar Asset Monitor",
    page_icon="☀️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Clean commercial APM styling (inspired by Power Factors / AlsoEnergy / sunalysis)
CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2rem;
        max-width: 1400px;
    }
    section[data-testid="stSidebar"] {
        background: #0F172A;
    }
    section[data-testid="stSidebar"] * {
        color: #E2E8F0 !important;
    }
    section[data-testid="stSidebar"] .stRadio label {
        padding: 0.42rem 0.65rem;
        border-radius: 8px;
        margin-bottom: 0.15rem;
        transition: background 0.15s ease;
    }
    section[data-testid="stSidebar"] .stRadio label:hover {
        background: rgba(255, 255, 255, 0.08);
    }
    .ss-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding-bottom: 0.75rem;
        margin-bottom: 1.1rem;
        border-bottom: 1px solid #E2E8F0;
    }
    .ss-title {
        font-size: 1.65rem;
        font-weight: 700;
        color: #0F172A;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .ss-sub {
        font-size: 0.88rem;
        color: #64748B;
        margin-top: 0.15rem;
    }
    .ss-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: #ECFDF5;
        color: #065F46;
        border: 1px solid #A7F3D0;
        border-radius: 999px;
        padding: 0.3rem 0.85rem;
        font-size: 0.78rem;
        font-weight: 600;
    }
    .ss-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: #10B981;
        display: inline-block;
    }
    .ss-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 0.9rem;
        margin-bottom: 1.25rem;
    }
    .ss-kpi {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1rem 1.15rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .ss-kpi-label {
        font-size: 0.78rem;
        font-weight: 600;
        color: #64748B;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
    .ss-kpi-val {
        font-size: 1.55rem;
        font-weight: 700;
        color: #0F172A;
        margin: 0.25rem 0 0.15rem 0;
        letter-spacing: -0.02em;
    }
    .ss-kpi-foot {
        font-size: 0.8rem;
        color: #64748B;
    }
    .ss-pos { color: #059669; font-weight: 600; }
    .ss-neg { color: #DC2626; font-weight: 600; }
    .ss-warn { color: #D97706; font-weight: 600; }
    .ss-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1rem 1.15rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        margin-bottom: 1rem;
    }
    .ss-brand {
        font-size: 1.25rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        margin-bottom: 0.1rem;
    }
    .ss-brand-sub {
        font-size: 0.74rem;
        color: #94A3B8 !important;
        margin-bottom: 1rem;
    }
    .ss-site-pill {
        background: rgba(255,255,255,0.06);
        border: 1px solid rgba(255,255,255,0.12);
        border-radius: 10px;
        padding: 0.7rem 0.85rem;
        font-size: 0.78rem;
        line-height: 1.45;
        margin-top: 1rem;
    }
    #MainMenu, footer { visibility: hidden; }
    header[data-testid="stHeader"] { background: transparent; }
</style>
"""

PALETTE = {
    "actual": "#0EA5E9",
    "expected": "#1E293B",
    "good": "#10B981",
    "warn": "#F59E0B",
    "bad": "#EF4444",
    "muted": "#94A3B8",
}

CHART_LAYOUT = dict(
    template="plotly_white",
    margin=dict(l=16, r=16, t=38, b=16),
    font=dict(family="Inter, Segoe UI, sans-serif", color="#334155", size=12),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    hovermode="x unified",
)


@st.cache_resource
def get_connection():
    return duckdb.connect(str(DUCKDB_PATH), read_only=True)


@st.cache_data(ttl=120)
def load_json(path_str: str) -> dict | list:
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


@st.cache_data(ttl=120)
def query_df(sql: str) -> pd.DataFrame:
    return get_connection().execute(sql).df()


def render_header(title: str, subtitle: str, badge_text: str = "Data Ready") -> None:
    html = (
        f'<div class="ss-header">'
        f'<div><h1 class="ss-title">{title}</h1><div class="ss-sub">{subtitle}</div></div>'
        f'<div class="ss-badge"><span class="ss-dot"></span>{badge_text}</div>'
        f'</div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def render_kpi_row(items: list[tuple[str, str, str, str]]) -> None:
    """items: list of (label, value, foot_text, foot_css_class).

    Rendered as single-line HTML with zero leading indentation so Streamlit's
    Markdown parser never treats indented <div> tags as code blocks.
    """
    cards = [
        (
            f'<div class="ss-kpi">'
            f'<div class="ss-kpi-label">{label}</div>'
            f'<div class="ss-kpi-val">{val}</div>'
            f'<div class="ss-kpi-foot {cls}">{foot}</div>'
            f'</div>'
        )
        for label, val, foot, cls in items
    ]
    st.markdown(f'<div class="ss-kpi-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def _detect_column(cols: list[str], keywords: list[str]) -> str | None:
    for col in cols:
        low = col.lower()
        if any(k in low for k in keywords):
            return col
    return None


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    with st.sidebar:
        st.markdown('<div class="ss-brand">☀️ SolarSight</div>', unsafe_allow_html=True)
        st.markdown('<div class="ss-brand-sub">Asset Performance Monitor</div>', unsafe_allow_html=True)
        page = st.radio(
            "Menu",
            [
                "Overview",
                "Performance",
                "Alerts & Events",
                "Data Quality",
                "Upload Data",
                "Reports",
            ],
            label_visibility="collapsed",
        )
        st.markdown(
            '<div class="ss-site-pill">'
            '<div style="font-weight:700;margin-bottom:4px;">Active Sites</div>'
            '<div>● Farm Solar Array — 893 kW</div>'
            '<div style="color:#94A3B8;">Arbuckle, CA · Fixed Mount</div>'
            '<div style="margin-top:6px;">● SR_CO — 4.74 MW</div>'
            '<div style="color:#94A3B8;">Kersey, CO · Tracker</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        if st.button("↻ Refresh Data", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    if not DUCKDB_PATH.exists():
        st.error("Data not ready yet. Run the pipeline first.")
        return

    sync_label = "Dataset: 2017–2025"
    analytics_summary = load_json(str(PROCESSED_DIR / "analytics_summary.json"))
    quality_summary = load_json(str(PROCESSED_DIR / "quality_summary.json"))
    events_summary = load_json(str(PROCESSED_DIR / "events_summary.json"))
    investigations = load_json(str(PROCESSED_DIR / "investigations_2107.json"))

    # ------------------------------------------------------------------
    # 1. OVERVIEW (Executive Snapshot)
    # ------------------------------------------------------------------
    if page == "Overview":
        render_header(
            "Portfolio Overview",
            "Farm Solar Array (Arbuckle, CA) · 893 kW DC Fixed Ground-Mount",
            sync_label,
        )

        # Quick window selector + real date-range caption
        win_col, info_col = st.columns([2, 5])
        window = win_col.selectbox(
            "Period",
            ["All History", "Last 12 Months", "Last 6 Months", "Last 90 Days"],
            label_visibility="collapsed",
        )
        daily_all = query_df("SELECT * FROM v_daily_performance ORDER BY generation_date")
        daily_all["generation_date"] = pd.to_datetime(daily_all["generation_date"])
        max_dt = daily_all["generation_date"].max()
        if window == "Last 12 Months":
            daily = daily_all[daily_all["generation_date"] >= max_dt - pd.Timedelta(days=365)]
        elif window == "Last 6 Months":
            daily = daily_all[daily_all["generation_date"] >= max_dt - pd.Timedelta(days=180)]
        elif window == "Last 90 Days":
            daily = daily_all[daily_all["generation_date"] >= max_dt - pd.Timedelta(days=90)]
        else:
            daily = daily_all

        d_start_lbl = daily["generation_date"].min().strftime("%b %d, %Y")
        d_end_lbl = daily["generation_date"].max().strftime("%b %d, %Y")
        info_col.markdown(
            f"<div style='padding-top:0.5rem;color:#64748B;font-size:0.86rem;'>"
            f"Showing <strong>{d_start_lbl}</strong> – <strong>{d_end_lbl}</strong> "
            f"({len(daily):,} days) · Source: NREL PVDAQ 2107"
            f"</div>",
            unsafe_allow_html=True,
        )

        act_kwh = float(daily["actual_energy_kwh"].sum())
        exp_kwh = float(daily["expected_energy_kwh"].sum())
        matched_kwh = float(daily["matched_actual_energy_kwh"].sum())
        dev_kwh = matched_kwh - exp_kwh
        dev_pct = (dev_kwh / exp_kwh * 100.0) if exp_kwh > 0 else 0.0
        cov_pct = float(daily["data_coverage_pct"].mean()) if len(daily) else 0.0
        spec_yield = (act_kwh / 893.0) if len(daily) else 0.0

        states = get_all_event_states()
        open_alerts = sum(
            1 for r in investigations if states.get(r["event_id"], {}).get("status", "open") == "open"
        )

        if exp_kwh > 0:
            gap_val = f"{dev_pct:+.1f}%"
            gap_foot = f"{dev_kwh/1000:+,.1f} MWh vs target"
            gap_cls = "ss-pos" if dev_pct >= -3 else ("ss-warn" if dev_pct >= -8 else "ss-neg")
            exp_val = f"{exp_kwh/1000:,.1f} MWh"
            exp_foot = f"Yield: {spec_yield:,.0f} kWh/kWp"
        else:
            gap_val = "N/A"
            gap_foot = "No irradiance baseline in window"
            gap_cls = ""
            exp_val = "N/A"
            exp_foot = "Missing weather sensors in period"

        render_kpi_row(
            [
                ("Actual Generation", f"{act_kwh/1000:,.1f} MWh", f"Specific yield: {spec_yield:,.0f} kWh/kWp", ""),
                ("Expected Output", exp_val, exp_foot, ""),
                ("Performance Gap", gap_val, gap_foot, gap_cls),
                (
                    "Open Alerts",
                    f"{open_alerts}",
                    f"Data availability: {cov_pct:.1f}%",
                    "ss-pos" if open_alerts == 0 else "ss-warn",
                ),
            ]
        )

        # Operational Summary Banner (customer-friendly, zero jargon)
        summary_msg = (
            f"Generation is tracking <strong>{abs(dev_pct):.1f}% {'above' if dev_pct >= 0 else 'below'}</strong> "
            f"expected weather-adjusted output across the matched window, with <strong>{cov_pct:.1f}%</strong> "
            f"valid data availability and <strong>{open_alerts} open alert(s)</strong> requiring review."
            if exp_kwh > 0
            else f"Meter recorded <strong>{act_kwh/1000:,.1f} MWh</strong> in this window, "
            f"but weather sensor data is unavailable to calculate an expected target."
        )
        st.markdown(
            f'<div class="ss-card" style="padding:0.75rem 1rem;border-left:4px solid #0EA5E9;background:#F8FAFC;">'
            f'<span style="font-size:0.86rem;color:#334155;">{summary_msg}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Main visual row: Actual vs Expected (left) + Monthly Variance/Coverage (right)
        c_main, c_side = st.columns([2.2, 1.0])
        with c_main:
            if window == "All History":
                monthly = query_df("SELECT * FROM v_monthly_summary ORDER BY month_start")
                fig = go.Figure()
                fig.add_trace(
                    go.Bar(
                        x=monthly["month_start"],
                        y=monthly["matched_actual_energy_kwh"] / 1000.0,
                        name="Actual (MWh)",
                        marker_color=PALETTE["actual"],
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=monthly["month_start"],
                        y=monthly["expected_energy_kwh"] / 1000.0,
                        name="Expected (MWh)",
                        mode="lines",
                        line=dict(color=PALETTE["expected"], width=2.0),
                    )
                )
                fig.update_layout(title="Monthly Generation vs Expected (MWh)", yaxis_title="MWh", height=360, **CHART_LAYOUT)
            else:
                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=daily["generation_date"],
                        y=daily["actual_energy_kwh"],
                        name="Actual (kWh)",
                        fill="tozeroy",
                        fillcolor="rgba(14,165,233,0.14)",
                        line=dict(color=PALETTE["actual"], width=2),
                    )
                )
                if exp_kwh > 0:
                    fig.add_trace(
                        go.Scatter(
                            x=daily["generation_date"],
                            y=daily["expected_energy_kwh"],
                            name="Expected (kWh)",
                            line=dict(color=PALETTE["expected"], width=1.8, dash="dash"),
                        )
                    )
                fig.update_layout(title="Daily Generation vs Expected (kWh)", yaxis_title="kWh", height=360, **CHART_LAYOUT)
            st.plotly_chart(fig, use_container_width=True)

        with c_side:
            sev_df = query_df(
                """
                SELECT UPPER(severity) AS "Severity", COUNT(*) AS "Count"
                FROM v_events_enriched
                GROUP BY 1
                ORDER BY 2 DESC
                """
            )
            fig_sev = px.pie(
                sev_df,
                names="Severity",
                values="Count",
                hole=0.62,
                color="Severity",
                color_discrete_map={"HIGH": PALETTE["bad"], "MEDIUM": PALETTE["warn"], "LOW": PALETTE["good"]},
                title="Alerts by Severity",
            )
            fig_sev.update_traces(textinfo="value+label", textposition="outside")
            fig_sev.update_layout(
                height=360,
                showlegend=False,
                margin=dict(l=16, r=16, t=42, b=16),
                font=dict(family="Inter, Segoe UI, sans-serif", color="#334155", size=12),
                annotations=[dict(text=f"<b>{int(sev_df['Count'].sum())}</b><br>Events", x=0.5, y=0.5, font_size=15, showarrow=False)],
            )
            st.plotly_chart(fig_sev, use_container_width=True)

        # Bottom split: Priority Alerts (formatted) + Portfolio Sites (live DB)
        left, right = st.columns([3, 2])
        with left:
            st.markdown("#### Priority Alerts")
            ev_df = query_df(
                """
                SELECT event_id AS "Event",
                       STRFTIME(event_date, '%Y-%m-%d') AS "Date",
                       ROUND(duration_hours, 1) AS "Hours",
                       ROUND(energy_deviation_kwh, 0) AS "Shortfall (kWh)",
                       UPPER(severity) AS "Severity"
                FROM v_events_enriched
                ORDER BY energy_deviation_kwh ASC
                LIMIT 6
                """
            )
            ev_df["Status"] = ev_df["Event"].map(
                lambda eid: states.get(eid, {}).get("status", "open").replace("_", " ").title()
            )
            st.dataframe(
                ev_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Shortfall (kWh)": st.column_config.NumberColumn(format="%.0f kWh"),
                    "Hours": st.column_config.NumberColumn(format="%.1f h"),
                },
            )

        with right:
            st.markdown("#### Portfolio Sites")
            sites_df = query_df(
                """
                SELECT public_name AS "Site",
                       location AS "Location",
                       CAST(ROUND(dc_capacity_kw, 0) AS VARCHAR) || ' kW' AS "Capacity",
                       CASE
                           WHEN asset_id = '2107' THEN 'Monitoring'
                           ELSE 'Sensor Check'
                       END AS "Status"
                FROM dim_asset
                ORDER BY asset_id
                """
            )
            st.dataframe(sites_df, use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # 2. PERFORMANCE (Deep-Dive Tabs)
    # ------------------------------------------------------------------
    elif page == "Performance":
        render_header(
            "Plant Performance",
            "Live generation profile, weather context & trends",
            sync_label,
        )
        tab_live, tab_daily, tab_monthly, tab_models = st.tabs(
            ["15-Min Profile", "Daily Trend", "Monthly Summary", "Model Comparison"]
        )

        with tab_live:
            bounds = query_df("SELECT MIN(generation_date) AS dmin, MAX(generation_date) AS dmax FROM v_daily_performance")
            dmin = pd.to_datetime(bounds["dmin"].iloc[0]).date()
            dmax = pd.to_datetime(bounds["dmax"].iloc[0]).date()
            default_start = max(dmin, (pd.Timestamp(dmax) - pd.Timedelta(days=7)).date())
            c1, c2, c3 = st.columns([1.2, 1.2, 3])
            sd = c1.date_input("From", value=default_start, min_value=dmin, max_value=dmax)
            ed = c2.date_input("To", value=dmax, min_value=dmin, max_value=dmax)

            df = query_df(
                f"""
                SELECT timestamp_local, ac_power_kw, expected_ac_kw,
                       poa_irradiance_wm2, ambient_temp_c
                FROM fact_generation_15m
                WHERE CAST(date AS DATE) BETWEEN DATE '{sd}' AND DATE '{ed}'
                ORDER BY timestamp_local
                """
            )
            c3.download_button(
                "Export CSV",
                df.to_csv(index=False).encode("utf-8"),
                file_name=f"performance_{sd}_{ed}.csv",
                mime="text/csv",
            )
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=df["timestamp_local"], y=df["ac_power_kw"], name="Actual Power (kW)", line=dict(color=PALETTE["actual"], width=2)))
            fig.add_trace(go.Scatter(x=df["timestamp_local"], y=df["expected_ac_kw"], name="Expected (kW)", line=dict(color=PALETTE["expected"], width=1.6, dash="dash")))
            fig.update_layout(title="Power Output (kW)", yaxis_title="kW", height=350, **CHART_LAYOUT)
            st.plotly_chart(fig, use_container_width=True)

            fig_irr = go.Figure()
            fig_irr.add_trace(go.Scatter(x=df["timestamp_local"], y=df["poa_irradiance_wm2"], name="Solar Irradiance (W/m²)", fill="tozeroy", fillcolor="rgba(245,158,11,0.18)", line=dict(color=PALETTE["warn"], width=1.6)))
            fig_irr.update_layout(title="Solar Irradiance (W/m²)", yaxis_title="W/m²", height=250, **CHART_LAYOUT)
            st.plotly_chart(fig_irr, use_container_width=True)

        with tab_daily:
            daily = query_df("SELECT * FROM v_daily_performance ORDER BY generation_date")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=daily["generation_date"], y=daily["actual_energy_kwh"], name="Daily Output", line=dict(color="#BAE6FD", width=1)))
            fig.add_trace(go.Scatter(x=daily["generation_date"], y=daily["rolling_7d_actual_energy_kwh"], name="7-Day Average", line=dict(color=PALETTE["actual"], width=2.4)))
            fig.update_layout(title="Daily Output Trend (kWh)", yaxis_title="kWh", height=390, **CHART_LAYOUT)
            st.plotly_chart(fig, use_container_width=True)

        with tab_monthly:
            monthly = query_df(
                """
                SELECT month_start AS "Month",
                       ROUND(actual_energy_kwh/1000, 1) AS "Actual (MWh)",
                       ROUND(expected_energy_kwh/1000, 1) AS "Expected (MWh)",
                       ROUND(energy_deviation_kwh/1000, 1) AS "Gap (MWh)",
                       energy_deviation_pct AS "Gap (%)",
                       avg_data_coverage_pct AS "Coverage (%)"
                FROM v_monthly_summary
                ORDER BY month_start DESC
                """
            )
            fig = px.bar(
                monthly.sort_values("Month"),
                x="Month",
                y="Gap (MWh)",
                color="Gap (MWh)",
                color_continuous_scale=["#EF4444", "#F8FAFC", "#10B981"],
                title="Monthly Gap vs Expected (MWh)",
            )
            fig.update_layout(height=340, **CHART_LAYOUT)
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(monthly, use_container_width=True, hide_index=True)

        with tab_models:
            modeling_summary = load_json(str(PROCESSED_DIR / "modeling_summary.json"))
            st.caption(
                f"Chronological holdout period: **{modeling_summary['test_dates']}** "
                f"({modeling_summary['test_obs']:,} daylight intervals)"
            )
            m_df = pd.DataFrame(modeling_summary["metrics"])
            test_m = m_df[m_df["split"] == "test"][
                ["model_name", "mae_kw", "rmse_kw", "nmae_pct_cap", "bias_kw", "r2"]
            ].rename(
                columns={
                    "model_name": "Model",
                    "mae_kw": "MAE (kW)",
                    "rmse_kw": "RMSE (kW)",
                    "nmae_pct_cap": "NMAE (%)",
                    "bias_kw": "Bias (kW)",
                    "r2": "R²",
                }
            )
            fig_m = px.bar(
                test_m,
                x="Model",
                y=["MAE (kW)", "RMSE (kW)"],
                barmode="group",
                title="Holdout Error by Model (kW)",
                color_discrete_sequence=[PALETTE["actual"], PALETTE["expected"]],
            )
            fig_m.update_layout(height=320, **CHART_LAYOUT)
            st.plotly_chart(fig_m, use_container_width=True)
            st.dataframe(test_m, use_container_width=True, hide_index=True)

            seasonal_df = query_df(
                """
                SELECT model_name AS "Model",
                       CASE
                           WHEN EXTRACT(MONTH FROM date) IN (12, 1, 2) THEN 'Winter (DJF)'
                           WHEN EXTRACT(MONTH FROM date) IN (3, 4, 5) THEN 'Spring (MAM)'
                           WHEN EXTRACT(MONTH FROM date) IN (6, 7, 8) THEN 'Summer (JJA)'
                           ELSE 'Fall (SON)'
                       END AS "Season",
                       ROUND(AVG(absolute_error), 2) AS "MAE (kW)",
                       ROUND(AVG(prediction_error), 2) AS "Bias (kW)"
                FROM fact_model_evaluation
                GROUP BY 1, 2
                ORDER BY 2, 1
                """
            )
            fig_s = px.bar(
                seasonal_df,
                x="Season",
                y="MAE (kW)",
                color="Model",
                barmode="group",
                title="Holdout MAE by Season (kW)",
                color_discrete_sequence=[PALETTE["good"], PALETTE["muted"], PALETTE["expected"]],
            )
            fig_s.update_layout(height=320, **CHART_LAYOUT)
            st.plotly_chart(fig_s, use_container_width=True)

    # ------------------------------------------------------------------
    # 3. ALERTS & EVENTS (Clean Triage + Investigation in one place)
    # ------------------------------------------------------------------
    elif page == "Alerts & Events":
        render_header(
            "Alerts & Investigations",
            "Review sustained underperformance periods & log site findings",
            f"{events_summary['persistent_events_count']} Active Events",
        )
        events = query_df("SELECT * FROM v_events_enriched ORDER BY energy_deviation_kwh ASC")
        states = get_all_event_states()
        events["status"] = events["event_id"].map(lambda e: states.get(e, {}).get("status", "open"))

        sev = st.multiselect("Severity", ["high", "medium", "low"], default=["high", "medium", "low"])
        filt = events[events["severity"].isin(sev)]

        render_kpi_row(
            [
                ("Total Events", f"{len(filt)}", "Selected severity filter", ""),
                ("High Severity", f"{int((filt['severity']=='high').sum())}", "Immediate review", "ss-neg"),
                ("Estimated Shortfall", f"{filt['energy_deviation_kwh'].sum()/1000:,.1f} MWh", "Cumulative gap", "ss-warn"),
                ("Open Items", f"{int((filt['status']=='open').sum())}", "Pending review", ""),
            ]
        )

        view_cols = {
            "event_id": "Event",
            "event_date": "Date",
            "duration_hours": "Hours",
            "actual_energy_kwh": "Actual (kWh)",
            "expected_energy_kwh": "Expected (kWh)",
            "energy_deviation_kwh": "Gap (kWh)",
            "severity": "Severity",
            "status": "Status",
        }
        st.dataframe(filt[list(view_cols.keys())].rename(columns=view_cols), use_container_width=True, hide_index=True)

        st.markdown("#### Investigate Event")
        if len(filt) > 0:
            chosen = st.selectbox("Select Event", filt["event_id"].tolist())
            rec = next(r for r in investigations if r["event_id"] == chosen)
            saved = get_event_state(chosen)

            left, right = st.columns([3, 2])
            with left:
                start_dt = pd.Timestamp(rec["start_time"]) - pd.Timedelta(hours=10)
                end_dt = pd.Timestamp(rec["end_time"]) + pd.Timedelta(hours=10)
                ctx = query_df(
                    f"""
                    SELECT timestamp_local, ac_power_kw, expected_ac_kw
                    FROM fact_generation_15m
                    WHERE timestamp_local BETWEEN TIMESTAMP '{start_dt}' AND TIMESTAMP '{end_dt}'
                    ORDER BY timestamp_local
                    """
                )
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=ctx["timestamp_local"], y=ctx["ac_power_kw"], name="Actual (kW)", line=dict(color=PALETTE["actual"], width=2)))
                fig.add_trace(go.Scatter(x=ctx["timestamp_local"], y=ctx["expected_ac_kw"], name="Expected (kW)", line=dict(color=PALETTE["expected"], dash="dash")))
                fig.add_vrect(x0=rec["start_time"], x1=rec["end_time"], fillcolor="#EF4444", opacity=0.14, line_width=0)
                fig.update_layout(title=f"{chosen} — Output Window", yaxis_title="kW", height=320, **CHART_LAYOUT)
                st.plotly_chart(fig, use_container_width=True)

            with right:
                st.markdown(f"**Period:** `{rec['start_time']}` → `{rec['end_time']}`")
                st.markdown(f"**Estimated Gap:** `{rec['energy_deviation_kwh']:,.0f} kWh` ({rec['rel_deviation_pct']:.1f}%)")
                for h in rec["hypotheses"]:
                    st.markdown(f"• {h['evidence']}")
                status_opts = ["open", "acknowledged", "under_review", "resolved", "dismissed"]
                new_status = st.selectbox("Status", status_opts, index=status_opts.index(saved["status"]) if saved["status"] in status_opts else 0)
                note = st.text_area("Site Note", value=saved["analyst_note"], height=85, placeholder="Record inspection outcome...")
                if st.button("Save Update", type="primary", use_container_width=True):
                    upsert_event_state(chosen, new_status, note)
                    st.success(f"Updated {chosen} → {new_status}")

    # ------------------------------------------------------------------
    # 4. DATA QUALITY (Sensor Health & Availability)
    # ------------------------------------------------------------------
    elif page == "Data Quality":
        render_header(
            "Sensor Health & Data Quality",
            "Data availability, missing readings & cross-sensor checks",
            f"{quality_summary['2107_valid_pct']:.1f}% Valid",
        )
        t1, t2 = st.tabs(["Farm Solar Array (CA)", "SR_CO Sensor Check (CO)"])
        with t1:
            dq = query_df("SELECT CAST(date AS DATE) AS date, data_coverage_pct FROM fact_data_quality ORDER BY date")
            fig = px.area(dq, x="date", y="data_coverage_pct", title="Daily Data Availability (%)")
            fig.update_traces(line_color=PALETTE["good"], fillcolor="rgba(16,185,129,0.16)")
            fig.update_layout(yaxis_title="% Valid", height=320, **CHART_LAYOUT)
            st.plotly_chart(fig, use_container_width=True)

            issues = query_df(
                """
                SELECT description AS "Issue", severity AS "Severity",
                       flagged_intervals AS "Intervals", pct_of_intervals AS "% of Total"
                FROM quality_issues_2107
                WHERE flagged_intervals > 0
                ORDER BY flagged_intervals DESC
                """
            )
            st.dataframe(issues, use_container_width=True, hide_index=True)

        with t2:
            cs = quality_summary["9068_cross_sensor"]
            render_kpi_row(
                [
                    ("Sensor Difference", f"{cs['pyranometer_mae_wm2']} W/m²", "Avg Pad 1 vs Pad 2", "ss-warn"),
                    ("Days >5% Drift", f"{cs['pyranometer_pct_gt_5pct_diff']}%", "Daylight intervals", "ss-neg"),
                    ("Meter Spikes", f"{cs['meter_spike_gt_110pct_cap']:,}", "Above plant capacity", "ss-neg"),
                    ("Peak Inverter Sum", f"{cs['inv_sum_max_kw']:,.0f} kW", "Healthy reference", "ss-pos"),
                ]
            )
            drift_df = query_df("SELECT * FROM sensor_drift_9068_monthly ORDER BY month")
            fig2 = px.line(drift_df, x="month", y="median_rel_diff_pct", markers=True, title="Pyranometer Drift Trend (Pad 1 vs Pad 2 %)")
            fig2.update_traces(line_color=PALETTE["warn"])
            fig2.add_hline(y=0, line_dash="dash", line_color="#94A3B8")
            fig2.update_layout(yaxis_title="% Difference", height=330, **CHART_LAYOUT)
            st.plotly_chart(fig2, use_container_width=True)

    # ------------------------------------------------------------------
    # 5. UPLOAD DATA (Self-Service Onboarding)
    # ------------------------------------------------------------------
    elif page == "Upload Data":
        render_header(
            "Upload Plant Data",
            "Drop a CSV or Parquet file to check data quality & standardize units",
            "Ready for Upload",
        )
        uploaded = st.file_uploader("Choose CSV or Parquet file", type=["csv", "parquet"])
        if uploaded is not None:
            try:
                raw_bytes = uploaded.getvalue()
                df_up = pd.read_parquet(io.BytesIO(raw_bytes)) if uploaded.name.lower().endswith(".parquet") else pd.read_csv(io.BytesIO(raw_bytes), low_memory=False)
            except Exception as exc:
                st.error(f"Could not read file: {exc}")
                return

            cols = list(df_up.columns)
            none_opts = ["(none)"] + cols
            det_ts = _detect_column(cols, ["time", "date", "measured_on", "timestamp"]) or cols[0]
            det_pow = _detect_column(cols, ["power", "meter", "ac_output", "kw"])
            det_poa = _detect_column(cols, ["poa", "irradiance", "ghi", "pyranometer"])
            det_tmp = _detect_column(cols, ["temp"])

            c1, c2, c3, c4 = st.columns(4)
            ts_col = c1.selectbox("Timestamp", cols, index=cols.index(det_ts))
            pow_col = c2.selectbox("Power", none_opts, index=none_opts.index(det_pow) if det_pow else 0)
            pow_unit = c2.selectbox("Unit", ["kW", "W"], index=0)
            poa_col = c3.selectbox("Irradiance", none_opts, index=none_opts.index(det_poa) if det_poa else 0)
            tmp_col = c4.selectbox("Temperature", none_opts, index=none_opts.index(det_tmp) if det_tmp else 0)
            tmp_unit = c4.selectbox("Temp Unit", ["C", "F"], index=0)

            clean = pd.DataFrame({"timestamp": pd.to_datetime(df_up[ts_col], errors="coerce")})
            if pow_col != "(none)":
                vals = pd.to_numeric(df_up[pow_col], errors="coerce")
                clean["ac_power_kw"] = vals / 1000.0 if pow_unit == "W" else vals
            if poa_col != "(none)":
                clean["poa_irradiance_wm2"] = pd.to_numeric(df_up[poa_col], errors="coerce")
            if tmp_col != "(none)":
                tvals = pd.to_numeric(df_up[tmp_col], errors="coerce")
                clean["temperature_c"] = (tvals - 32.0) * (5.0 / 9.0) if tmp_unit == "F" else tvals
            clean = clean.sort_values("timestamp")

            render_kpi_row(
                [
                    ("Rows Loaded", f"{len(clean):,}", uploaded.name, ""),
                    ("Bad Timestamps", f"{int(clean['timestamp'].isna().sum()):,}", "Needs review" if clean["timestamp"].isna().any() else "Clean", "ss-pos" if not clean["timestamp"].isna().any() else "ss-neg"),
                    ("Duplicates", f"{int(clean['timestamp'].duplicated().sum()):,}", "Exact matches", ""),
                    ("Missing %", f"{float(clean.drop(columns=['timestamp']).isna().mean().mean()*100 if len(clean.columns)>1 else 0):.1f}%", "Preserved as blank", ""),
                ]
            )
            plot_cols = [c for c in ["ac_power_kw", "poa_irradiance_wm2", "temperature_c"] if c in clean.columns]
            if plot_cols:
                fig = px.line(clean.dropna(subset=["timestamp"]).head(1500), x="timestamp", y=plot_cols, title="Preview")
                fig.update_layout(height=340, **CHART_LAYOUT)
                st.plotly_chart(fig, use_container_width=True)
            st.download_button(
                "Download Clean CSV",
                clean.to_csv(index=False).encode("utf-8"),
                file_name=f"clean_{Path(uploaded.name).stem}.csv",
                mime="text/csv",
                type="primary",
            )

    # ------------------------------------------------------------------
    # 6. REPORTS (One-click Downloads)
    # ------------------------------------------------------------------
    elif page == "Reports":
        render_header(
            "Reports & Downloads",
            "Export executive summaries, audit workbooks & BI datasets",
            "Up to Date",
        )
        c1, c2, c3 = st.columns(3)
        pdf_path = EXPORTS_DIR / "SolarSight_Executive_Report.pdf"
        xlsx_path = EXPORTS_DIR / "SolarSight_Reconciliation_Workbook.xlsx"
        pbi_dir = EXPORTS_DIR / "powerbi"

        with c1:
            st.markdown('<div class="ss-card"><strong>Executive Report (PDF)</strong><br><span style="color:#64748B;font-size:0.85rem;">Summary KPIs, top events & validation highlights.</span></div>', unsafe_allow_html=True)
            if pdf_path.exists():
                st.download_button("Download PDF", pdf_path.read_bytes(), file_name=pdf_path.name, mime="application/pdf", type="primary", use_container_width=True)

        with c2:
            st.markdown('<div class="ss-card"><strong>Audit Workbook (Excel)</strong><br><span style="color:#64748B;font-size:0.85rem;">9 sheets with live reconciliation formulas.</span></div>', unsafe_allow_html=True)
            if xlsx_path.exists():
                st.download_button("Download Excel", xlsx_path.read_bytes(), file_name=xlsx_path.name, mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)

        with c3:
            st.markdown('<div class="ss-card"><strong>Events Export (CSV)</strong><br><span style="color:#64748B;font-size:0.85rem;">Full event table with severity & shortfalls.</span></div>', unsafe_allow_html=True)
            ev_csv = pbi_dir / "FactEvents.csv"
            if ev_csv.exists():
                st.download_button("Download Events CSV", ev_csv.read_bytes(), file_name=ev_csv.name, mime="text/csv", use_container_width=True)

        st.markdown("#### Power BI Tables")
        if pbi_dir.exists():
            grid = st.columns(3)
            for idx, p in enumerate(sorted(pbi_dir.glob("*.csv"))):
                grid[idx % 3].download_button(
                    f"{p.stem} ({p.stat().st_size/1024:.0f} KB)",
                    p.read_bytes(),
                    file_name=p.name,
                    mime="text/csv",
                    key=f"dl_{p.name}",
                    use_container_width=True,
                )


if __name__ == "__main__":
    main()

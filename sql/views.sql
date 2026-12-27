-- SolarSight Analytical SQL Views (DuckDB)
-- Demonstrates CTEs, window functions, aggregations, CASE WHEN, and star-schema joins.

CREATE OR REPLACE VIEW v_daily_performance AS
WITH daily_gen AS (
    SELECT
        asset_id,
        CAST(date AS DATE) AS generation_date,
        COUNT(*) AS total_intervals,
        SUM(CASE WHEN is_valid_for_modeling THEN 1 ELSE 0 END) AS valid_intervals,
        SUM(CASE WHEN ac_power_kw IS NOT NULL AND NOT flag_power_out_of_range THEN actual_energy_kwh ELSE 0 END) AS actual_energy_kwh,
        SUM(CASE WHEN expected_energy_kwh IS NOT NULL THEN expected_energy_kwh ELSE 0 END) AS expected_energy_kwh,
        SUM(CASE WHEN expected_energy_kwh IS NOT NULL THEN actual_energy_kwh ELSE 0 END) AS matched_actual_energy_kwh,
        AVG(poa_irradiance_wm2) AS avg_poa_wm2,
        MAX(poa_irradiance_wm2) AS max_poa_wm2,
        AVG(ambient_temp_c) AS avg_ambient_temp_c,
        AVG(wind_speed_ms) AS avg_wind_speed_ms
    FROM fact_generation_15m
    GROUP BY asset_id, CAST(date AS DATE)
)
SELECT
    d.asset_id,
    a.public_name,
    a.dc_capacity_kw,
    d.generation_date,
    d.total_intervals,
    d.valid_intervals,
    ROUND(d.valid_intervals * 100.0 / NULLIF(d.total_intervals, 0), 2) AS data_coverage_pct,
    ROUND(d.actual_energy_kwh, 2) AS actual_energy_kwh,
    ROUND(d.matched_actual_energy_kwh, 2) AS matched_actual_energy_kwh,
    ROUND(d.expected_energy_kwh, 2) AS expected_energy_kwh,
    ROUND(d.matched_actual_energy_kwh - d.expected_energy_kwh, 2) AS energy_deviation_kwh,
    ROUND(
        (d.matched_actual_energy_kwh - d.expected_energy_kwh) * 100.0
        / NULLIF(d.expected_energy_kwh, 0),
        2
    ) AS energy_deviation_pct,
    ROUND(d.actual_energy_kwh / NULLIF(a.dc_capacity_kw, 0), 3) AS specific_yield_kwh_per_kwp,
    ROUND(d.avg_poa_wm2, 2) AS avg_poa_wm2,
    ROUND(d.max_poa_wm2, 2) AS max_poa_wm2,
    ROUND(d.avg_ambient_temp_c, 2) AS avg_ambient_temp_c,
    ROUND(d.avg_wind_speed_ms, 2) AS avg_wind_speed_ms,
    ROUND(
        AVG(d.actual_energy_kwh) OVER (
            PARTITION BY d.asset_id
            ORDER BY d.generation_date
            ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        ),
        2
    ) AS rolling_7d_actual_energy_kwh,
    CASE
        WHEN d.valid_intervals * 1.0 / NULLIF(d.total_intervals, 0) < 0.70 THEN 'low_coverage'
        WHEN d.expected_energy_kwh = 0 THEN 'no_baseline'
        WHEN (d.matched_actual_energy_kwh - d.expected_energy_kwh) / NULLIF(d.expected_energy_kwh, 0) < -0.15 THEN 'review_shortfall'
        ELSE 'normal'
    END AS daily_status
FROM daily_gen d
JOIN dim_asset a ON d.asset_id = a.asset_id
ORDER BY d.generation_date;


CREATE OR REPLACE VIEW v_monthly_summary AS
WITH monthly AS (
    SELECT
        asset_id,
        DATE_TRUNC('month', generation_date) AS month_start,
        COUNT(*) AS days_in_period,
        SUM(actual_energy_kwh) AS actual_energy_kwh,
        SUM(matched_actual_energy_kwh) AS matched_actual_energy_kwh,
        SUM(expected_energy_kwh) AS expected_energy_kwh,
        AVG(data_coverage_pct) AS avg_data_coverage_pct,
        AVG(avg_ambient_temp_c) AS avg_ambient_temp_c
    FROM v_daily_performance
    GROUP BY asset_id, DATE_TRUNC('month', generation_date)
)
SELECT
    asset_id,
    CAST(month_start AS DATE) AS month_start,
    days_in_period,
    ROUND(actual_energy_kwh, 1) AS actual_energy_kwh,
    ROUND(matched_actual_energy_kwh, 1) AS matched_actual_energy_kwh,
    ROUND(expected_energy_kwh, 1) AS expected_energy_kwh,
    ROUND(matched_actual_energy_kwh - expected_energy_kwh, 1) AS energy_deviation_kwh,
    ROUND(
        (matched_actual_energy_kwh - expected_energy_kwh) * 100.0
        / NULLIF(expected_energy_kwh, 0),
        2
    ) AS energy_deviation_pct,
    ROUND(avg_data_coverage_pct, 2) AS avg_data_coverage_pct,
    ROUND(avg_ambient_temp_c, 2) AS avg_ambient_temp_c,
    ROUND(
        LAG(actual_energy_kwh) OVER (PARTITION BY asset_id ORDER BY month_start),
        1
    ) AS prev_month_actual_kwh,
    ROUND(
        (actual_energy_kwh - LAG(actual_energy_kwh) OVER (PARTITION BY asset_id ORDER BY month_start)) * 100.0
        / NULLIF(LAG(actual_energy_kwh) OVER (PARTITION BY asset_id ORDER BY month_start), 0),
        2
    ) AS mom_change_pct
FROM monthly
ORDER BY month_start;


CREATE OR REPLACE VIEW v_events_enriched AS
SELECT
    e.event_id,
    e.asset_id,
    a.public_name,
    a.location,
    e.start_time,
    e.end_time,
    CAST(e.date AS DATE) AS event_date,
    e.duration_hours,
    e.actual_energy_kwh,
    e.expected_energy_kwh,
    e.energy_deviation_kwh,
    e.rel_deviation_pct,
    e.avg_poa_wm2,
    e.avg_ambient_temp_c,
    e.severity,
    e.data_quality_status,
    e.evidence_confidence,
    e.investigation_status,
    q.data_coverage_pct AS day_data_coverage_pct
FROM fact_events e
JOIN dim_asset a ON e.asset_id = a.asset_id
LEFT JOIN fact_data_quality q
    ON e.asset_id = q.asset_id AND CAST(e.date AS DATE) = CAST(q.date AS DATE)
ORDER BY e.energy_deviation_kwh ASC;

"""Phase 6: Expected-generation modelling with strict chronological holdout.

Compares three interpretable/justified baselines on PVDAQ 2107 (valid intervals):
1. linear_poa: Simple proportional baseline (AC kW ~ POA W/m2)
2. pvlib_pvwatts: Physics-informed model using pvlib Faiman cell temp + PVWatts DC/AC
3. hgbr_ml: HistGradientBoostingRegressor evaluated strictly out-of-time
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
import pvlib
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression

from solarsight.config import PROCESSED_DIR

DC_CAPACITY_KW = 893.0
AC_INVERTER_LIMIT_KW = 715.0  # Observable plant ceiling (24 inverters, Phase 0 max=705.92 kW)


def _metrics(y_true: np.ndarray, y_pred: np.ndarray, model_name: str, split: str) -> dict[str, Any]:
    err = y_true - y_pred  # negative = actual < expected (shortfall)
    abs_err = np.abs(err)
    mae = float(np.mean(abs_err))
    rmse = float(np.sqrt(np.mean(err**2)))
    bias = float(np.mean(err))
    nmae_pct = mae / DC_CAPACITY_KW * 100.0
    denom = float(np.sum((y_true - np.mean(y_true)) ** 2))
    r2 = float(1.0 - np.sum(err**2) / denom) if denom > 0 else float("nan")
    return {
        "model_name": model_name,
        "split": split,
        "n_obs": int(len(y_true)),
        "mae_kw": round(mae, 2),
        "rmse_kw": round(rmse, 2),
        "nmae_pct_cap": round(nmae_pct, 2),
        "bias_kw": round(bias, 2),
        "r2": round(r2, 4),
    }


def _pvlib_expected_ac(df: pd.DataFrame) -> np.ndarray:
    poa = df["poa_irradiance_wm2"].clip(lower=0.0).to_numpy(dtype=float)
    temp_air = df["ambient_temp_c"].to_numpy(dtype=float)
    wind = df["wind_speed_ms"].fillna(1.5).clip(lower=0.0).to_numpy(dtype=float)

    temp_cell = pvlib.temperature.faiman(poa_global=poa, temp_air=temp_air, wind_speed=wind)
    # Typical system losses (~14% soiling + wiring + mismatch + availability = 0.86 derate)
    p_dc = pvlib.pvsystem.pvwatts_dc(
        effective_irradiance=poa,
        temp_cell=temp_cell,
        pdc0=DC_CAPACITY_KW * 1000.0,
        gamma_pdc=-0.0038,
    )
    p_ac_w = pvlib.inverter.pvwatts(pdc=p_dc, pdc0=AC_INVERTER_LIMIT_KW * 1000.0 / 0.96, eta_inv_nom=0.96)
    p_ac_kw = np.clip(p_ac_w / 1000.0 * 0.88, 0.0, AC_INVERTER_LIMIT_KW)
    return p_ac_kw


def run_modeling() -> dict[str, Any]:
    q = pd.read_parquet(PROCESSED_DIR / "quality_2107_15m.parquet").sort_values("timestamp_local")

    # Eligible daylight rows where required sensors passed QC
    valid_mask = q["is_valid_for_modeling"] & (q["poa_irradiance_wm2"] > 20.0)
    valid = q.loc[valid_mask].copy().reset_index(drop=True)

    # Strict chronological 70/30 split by timestamp
    unique_dates = np.sort(valid["date"].unique())
    split_idx = int(len(unique_dates) * 0.70)
    cutoff_date = pd.Timestamp(unique_dates[split_idx])

    train = valid[valid["date"] < cutoff_date].copy()
    test = valid[valid["date"] >= cutoff_date].copy()

    # 1. Linear POA baseline (no intercept, fit on train only)
    lr = LinearRegression(fit_intercept=False)
    lr.fit(train[["poa_irradiance_wm2"]], train["ac_power_kw"])

    # 2. Physics-informed pvlib PVWatts baseline (no target fitting!)
    # 3. ML HistGradientBoostingRegressor (fit on train only)
    features = ["poa_irradiance_wm2", "ambient_temp_c", "wind_speed_ms", "hour", "month"]
    hgbr = HistGradientBoostingRegressor(
        max_iter=200,
        max_depth=6,
        learning_rate=0.06,
        random_state=42,
    )
    hgbr.fit(train[features], train["ac_power_kw"])

    # Predict on all valid rows (for downstream event detection & Power BI)
    valid["pred_linear_poa_kw"] = np.clip(
        lr.predict(valid[["poa_irradiance_wm2"]]), 0.0, AC_INVERTER_LIMIT_KW
    )
    valid["pred_pvlib_pvwatts_kw"] = _pvlib_expected_ac(valid)
    valid["pred_hgbr_ml_kw"] = np.clip(hgbr.predict(valid[features]), 0.0, AC_INVERTER_LIMIT_KW)
    valid["split"] = np.where(valid["date"] < cutoff_date, "train", "test")

    # Select best chronological holdout model by lowest MAE
    eval_rows = []
    for name, col in [
        ("linear_poa", "pred_linear_poa_kw"),
        ("pvlib_pvwatts", "pred_pvlib_pvwatts_kw"),
        ("hgbr_ml", "pred_hgbr_ml_kw"),
    ]:
        for sp in ["train", "test"]:
            sub = valid[valid["split"] == sp]
            eval_rows.append(_metrics(sub["ac_power_kw"].to_numpy(), sub[col].to_numpy(), name, sp))

    eval_df = pd.DataFrame(eval_rows)
    test_eval = eval_df[eval_df["split"] == "test"].sort_values("mae_kw")
    best_model = str(test_eval.iloc[0]["model_name"])
    # For expected-output baseline used in operational reporting, store both physics & best model
    valid["expected_ac_kw"] = valid["pred_pvlib_pvwatts_kw"]
    valid["expected_energy_kwh"] = valid["expected_ac_kw"] * 0.25
    valid["energy_deviation_kwh"] = valid["actual_energy_kwh"] - valid["expected_energy_kwh"]
    valid["residual_kw"] = valid["ac_power_kw"] - valid["expected_ac_kw"]

    # Build fact_model_evaluation (row-level test-period errors for Power BI + condition slices)
    test_sub = valid[valid["split"] == "test"].copy()
    test_sub["poa_bin"] = pd.cut(
        test_sub["poa_irradiance_wm2"],
        bins=[0, 300, 700, 2000],
        labels=["Low (<300 W/m2)", "Mid (300-700 W/m2)", "High (>700 W/m2)"],
    ).astype(str)

    fact_eval_rows = []
    for name, col in [
        ("linear_poa", "pred_linear_poa_kw"),
        ("pvlib_pvwatts", "pred_pvlib_pvwatts_kw"),
        ("hgbr_ml", "pred_hgbr_ml_kw"),
    ]:
        tmp = test_sub[["asset_id", "timestamp_local", "date", "poa_bin", "poa_irradiance_wm2", "ac_power_kw"]].copy()
        tmp["model_name"] = name
        tmp["predicted_kw"] = test_sub[col].to_numpy()
        tmp["prediction_error"] = tmp["ac_power_kw"] - tmp["predicted_kw"]
        tmp["absolute_error"] = tmp["prediction_error"].abs()
        fact_eval_rows.append(tmp)
    fact_model_eval = pd.concat(fact_eval_rows, ignore_index=True)

    # Error by irradiance bin summary
    err_by_bin = (
        fact_model_eval.groupby(["model_name", "poa_bin"], as_index=False)
        .agg(
            n_obs=("absolute_error", "count"),
            mae_kw=("absolute_error", "mean"),
            bias_kw=("prediction_error", "mean"),
        )
        .round(2)
    )

    # dim_model
    dim_model = pd.DataFrame(
        [
            {
                "model_name": "linear_poa",
                "model_family": "Simple Reference",
                "description": f"Origin-constrained linear regression AC_kW = {lr.coef_[0]:.4f} * POA_Wm2",
                "uses_target_fitting": True,
                "train_cutoff_date": str(cutoff_date.date()),
            },
            {
                "model_name": "pvlib_pvwatts",
                "model_family": "Physics-Informed",
                "description": "pvlib Faiman cell temp + PVWatts DC (893 kW, gamma=-0.0038/C) + inverter (715 kW, eta=0.96, derate=0.88)",
                "uses_target_fitting": False,
                "train_cutoff_date": "N/A (physics)",
            },
            {
                "model_name": "hgbr_ml",
                "model_family": "Machine Learning",
                "description": "HistGradientBoostingRegressor on POA, ambient temp, wind speed, hour, month",
                "uses_target_fitting": True,
                "train_cutoff_date": str(cutoff_date.date()),
            },
        ]
    )

    # Merge expected outputs back onto full 15-min spine so missing/invalid intervals stay visible!
    pred_cols = [
        "timestamp_local",
        "pred_linear_poa_kw",
        "pred_pvlib_pvwatts_kw",
        "pred_hgbr_ml_kw",
        "expected_ac_kw",
        "expected_energy_kwh",
        "energy_deviation_kwh",
        "residual_kw",
        "split",
    ]
    full_perf = q.merge(valid[pred_cols], on="timestamp_local", how="left")

    full_perf.to_parquet(PROCESSED_DIR / "fact_generation_15m.parquet", index=False)
    fact_model_eval.to_parquet(PROCESSED_DIR / "fact_model_evaluation.parquet", index=False)
    eval_df.to_parquet(PROCESSED_DIR / "model_metrics_summary.parquet", index=False)
    err_by_bin.to_parquet(PROCESSED_DIR / "model_error_by_poa_bin.parquet", index=False)
    dim_model.to_parquet(PROCESSED_DIR / "dim_model.parquet", index=False)

    summary = {
        "train_dates": f"{valid['date'].min().date()} to {(cutoff_date - pd.Timedelta(days=1)).date()}",
        "test_dates": f"{cutoff_date.date()} to {valid['date'].max().date()}",
        "train_obs": int(len(train)),
        "test_obs": int(len(test)),
        "linear_poa_coef": round(float(lr.coef_[0]), 5),
        "best_test_model_by_mae": best_model,
        "metrics": eval_rows,
        "error_by_poa_bin": err_by_bin.to_dict(orient="records"),
    }
    (PROCESSED_DIR / "modeling_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_modeling(), indent=2))

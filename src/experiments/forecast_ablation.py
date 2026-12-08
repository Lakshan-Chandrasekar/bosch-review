# src/experiments/forecast_ablation.py
# Ablation experiment for the Forecaster: retrain in memory without hour_of_day,
# without precursor features, and across 30 vs 60 minute horizons.
# Evaluates on the TEST range at 1, 3 and 5 alerts per day against existing baselines
# and random alarms. Writes data/processed/forecast_ablation.json (never committed).

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from src.common.config import load_config
from src.common.storage import read_json, write_json
from src.common.timesplit import time_split, describe
from src.day1.doctor_agent import warmup_windows
from src.day2.forecaster_agent import (
    budget_results,
    calibrate,
    days_between,
    incident_masks,
    make_target,
    steps,
    train_model,
)

KEEP_BUDGET_KEYS = (
    "incidents",
    "warned",
    "recall",
    "median_lead_minutes",
    "lead_q1",
    "lead_q3",
    "alerts",
    "alerts_per_day",
    "false_alarms",
    "false_alarms_per_day",
    "alert_precision",
    "threshold",
    "validation_recall",
)


def compact_budgets(budgets: dict) -> dict:
    """Keep summary budget metrics without per-incident lead dictionaries."""
    return {
        b: {k: res[k] for k in KEEP_BUDGET_KEYS if k in res}
        for b, res in budgets.items()
    }


def evaluate_variant(
    X: pd.DataFrame,
    drop_cols: list,
    onset_flag: np.ndarray,
    in_incident: np.ndarray,
    after_warmup: np.ndarray,
    windows: pd.DatetimeIndex,
    bounds: dict,
    ranges: dict,
    onsets_val: pd.Series,
    onsets_test: pd.Series,
    horizon: int,
    cfg: dict,
) -> dict:
    """Train on TRAIN, calibrate on VALIDATION, and score on TEST for one feature subset."""
    minutes = cfg["features"]["window_minutes"]
    fc = cfg["forecaster"]
    X_sub = X.drop(columns=[c for c in drop_cols if c in X.columns])

    is_train = windows < bounds["train_end"]
    is_val = ranges["val"]
    is_test = ranges["test"]

    y = make_target(onset_flag, horizon, minutes)
    label_known = (windows + pd.Timedelta(minutes=minutes + horizon)) <= (
        bounds["end"] + pd.Timedelta(minutes=minutes)
    )
    eligible = ~in_incident & after_warmup & label_known
    fits_train = (windows + pd.Timedelta(minutes=minutes + horizon)) <= bounds["train_end"]
    fits_val = (windows + pd.Timedelta(minutes=minutes + horizon)) <= bounds["val_end"]

    train_rows = eligible & is_train & fits_train
    val_rows = eligible & is_val & fits_val
    test_rows = eligible & is_test

    trees = train_model(X_sub[train_rows], y[train_rows], fc)
    model = calibrate(trees, X_sub[val_rows], y[val_rows])
    probs = model.predict_proba(X_sub)[:, 1]

    pr_auc = (
        round(float(average_precision_score(y[test_rows], probs[test_rows])), 4)
        if y[test_rows].any()
        else None
    )
    budgets = budget_results(
        probs, eligible, windows, ranges, onsets_val, onsets_test, horizon, cfg
    )
    return {
        "n_features": int(X_sub.shape[1]),
        "dropped_features": [c for c in drop_cols if c in X.columns],
        "positives_share_test": round(float(y[test_rows].mean()), 4),
        "pr_auc": pr_auc,
        "budgets": compact_budgets(budgets),
    }


def run_ablation(cfg=None) -> dict:
    cfg = cfg or load_config()
    minutes = cfg["features"]["window_minutes"]
    fc = cfg["forecaster"]

    X = pd.read_parquet(cfg["paths"]["forecast_features"]).set_index("window").sort_index()
    windows = X.index
    incidents = pd.read_parquet(cfg["paths"]["incidents"])
    bounds = time_split(cfg)
    forecast_eval = read_json(cfg["paths"]["forecast_eval"])

    in_incident, onset_flag = incident_masks(windows, incidents, minutes)
    after_warmup = np.arange(len(windows)) >= warmup_windows(cfg)

    is_val = (windows >= bounds["train_end"]) & (windows < bounds["val_end"])
    is_test = windows >= bounds["val_end"]
    onsets = incidents.set_index("incident_id")["start"]
    onsets_val = onsets[(onsets >= bounds["train_end"]) & (onsets < bounds["val_end"])]
    onsets_test = onsets[onsets >= bounds["val_end"]]
    ranges = {
        "val": is_val,
        "test": is_test,
        "val_days": days_between(bounds["train_end"], bounds["val_end"]),
        "test_days": days_between(bounds["val_end"], bounds["end"]),
    }

    precursor_cols = [c for c in X.columns if c.startswith("precursor_")]
    variants = {
        "full": [],
        "no_hour_of_day": ["hour_of_day"],
        "no_precursors": precursor_cols,
    }

    out = {
        "split_text": describe(bounds),
        "test_days": round(ranges["test_days"], 1),
        "test_incidents": int(len(onsets_test)),
        "horizons": {},
    }

    for horizon in fc["horizons_minutes"]:
        h_key = str(horizon)
        h_eval = forecast_eval["horizons"][h_key]
        h_out = {"variants": {}, "baselines": {}}

        for name, drop_cols in variants.items():
            res = evaluate_variant(
                X, drop_cols, onset_flag, in_incident, after_warmup,
                windows, bounds, ranges, onsets_val, onsets_test, horizon, cfg,
            )
            h_out["variants"][name] = res
            b3 = res["budgets"]["3"]
            print(
                f"H={horizon}m | {name:14s} | feats={res['n_features']:2d} | "
                f"PR-AUC={res['pr_auc']:.4f} | 3/day recall={b3['recall']:.3f} "
                f"({b3['warned']}/{b3['incidents']}, lead={b3['median_lead_minutes']}m)"
            )

        for b_name in ("severe_count", "recent_incident"):
            h_out["baselines"][b_name] = compact_budgets(h_eval["baselines"][b_name])
        h_out["baselines"]["random"] = h_eval["baselines"]["random"]
        out["horizons"][h_key] = h_out

    out_path = Path(cfg["paths"]["processed_dir"]) / "forecast_ablation.json"
    write_json(out, out_path)
    print(f"Saved ablation results to {out_path}")
    return out


if __name__ == "__main__":
    run_ablation()

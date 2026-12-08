# tests/test_forecast_budget.py
# Tests two core guarantees of the Forecaster:
# 1. The alert budget (1, 3, 5 alerts/day) picks a threshold on validation that fires
#    the right number of alerts per day and respects cooldown and eligibility.
# 2. No feature at time T uses future data: deleting all windows, lines, and episodes
#    after T leaves every feature row up to T unchanged.

import numpy as np
import pandas as pd
import pytest

from src.common.config import load_config
from src.day2.forecaster_agent import BASE_COLS, build_feature_table
from src.evaluation.forecast_metrics import (
    alerts_per_day,
    choose_threshold,
    evaluate_budget,
    fire_alerts,
)


@pytest.mark.parametrize("budget", [1, 3, 5])
def test_choose_threshold_picks_right_alerts_per_day(budget):
    """On smooth scores over 10 days, choose_threshold hits the requested daily budget."""
    n_days = 10.0
    n_windows = int(n_days * 24 * 12)  # 2880 five-minute windows
    scores = np.linspace(0.0, 1.0, n_windows)
    eligible = np.ones(n_windows, dtype=bool)

    thr = choose_threshold(scores, eligible, budget, cooldown_windows=12, n_days=n_days)
    fired = fire_alerts(scores, eligible, thr, cooldown_windows=12)
    rate = alerts_per_day(fired, n_days)

    assert rate <= budget
    assert rate == pytest.approx(float(budget), abs=0.2)


def test_cooldown_and_ineligible_windows_respected():
    """fire_alerts skips ineligible windows and spaces alerts by at least cooldown_windows."""
    scores = np.array([0.9, 0.95, 0.99, 0.92, 0.85, 0.91, 0.93, 0.94])
    eligible = np.array([False, True, True, True, True, True, True, True])

    fired = fire_alerts(scores, eligible, threshold=0.8, cooldown_windows=3)
    idx = np.where(fired)[0]

    assert not fired[0]  # ineligible window must never fire
    assert list(idx) == [1, 4, 7]
    assert np.all(np.diff(idx) >= 3)


def test_evaluate_budget_on_synthetic_predictions():
    """evaluate_budget tunes on validation and grades test with consistent alert counts."""
    val_start = pd.Timestamp("2005-07-01 00:00")
    val_end = pd.Timestamp("2005-07-11 00:00")
    end = pd.Timestamp("2005-07-21 00:00")
    windows = pd.date_range(val_start, end, freq="5min", inclusive="left")

    rng = np.random.default_rng(7)
    probs = rng.random(len(windows))
    preds = pd.DataFrame(
        {
            "window": windows,
            "split": np.where(windows < val_end, "validation", "test"),
            "prob_60": probs,
            "gt_in_incident": False,
        }
    )
    onsets = pd.Series(
        [pd.Timestamp("2005-07-13 12:00"), pd.Timestamp("2005-07-18 06:00")],
        index=["INC-0001", "INC-0002"],
    )
    split = {"train_end": str(val_start), "val_end": str(val_end), "end": str(end)}

    rates = []
    for budget in (1, 3, 5):
        res = evaluate_budget(preds, onsets, split, budget, horizon_minutes=60, window_minutes=5)
        assert res["incidents"] == 2
        assert 0 <= res["warned"] <= res["incidents"]
        assert res["false_alarms"] <= res["alerts"]
        assert 0 < res["alerts_per_day"] <= budget + 1.0
        rates.append(res["alerts_per_day"])
    assert rates[0] <= rates[1] <= rates[2]


def test_no_lookahead_when_future_deleted():
    """Deleting all windows, lines, and episodes after T leaves features up to T identical."""
    cfg = load_config()
    rng = np.random.default_rng(42)
    n_windows = 300
    windows = pd.date_range("2005-06-01 00:00", periods=n_windows, freq="5min")

    win = pd.DataFrame(index=windows)
    win.index.name = "window"
    for col in BASE_COLS:
        win[col] = rng.poisson(2, n_windows).astype(float)
    win["top_midplane"] = "R00-M0"

    # Include a FATAL line before T and a large FATAL spike right after T=150.
    rows = []
    for idx, w in enumerate(windows):
        if idx == 50:
            level, count = "FATAL", 1
        elif idx > 150:
            level, count = "FATAL", 20
        else:
            level, count = rng.choice(["INFO", "WARNING", "ERROR"]), 2
        for _ in range(count):
            rows.append(
                (
                    w + pd.Timedelta(seconds=int(rng.integers(0, 300))),
                    int(rng.integers(1, 5)),
                    "R00-M0",
                    level,
                )
            )
    lines = pd.DataFrame(
        rows, columns=["timestamp", "event_id", "midplane", "level"]
    ).sort_values("timestamp", kind="stable").reset_index(drop=True)

    episodes = [(windows[80], 2), (windows[151], 2), (windows[220], 1)]
    full = build_feature_table(win, lines, [1, 2], episodes, cfg)

    T = windows[150]
    end_of_T = T + pd.Timedelta(minutes=cfg["features"]["window_minutes"])
    cut = build_feature_table(
        win.loc[:T],
        lines[lines["timestamp"] < end_of_T].reset_index(drop=True),
        [1, 2],
        [e for e in episodes if e[0] <= T],
        cfg,
    )

    pd.testing.assert_frame_equal(full.loc[:T], cut, check_dtype=False)


@pytest.mark.xfail(
    strict=True,
    raises=IndexError,
    reason="forecaster_agent.py:183 indexes fatal[np.maximum(pos, 0)] before np.where when fatal is empty",
)
def test_build_feature_table_with_no_fatal_lines():
    """build_feature_table crashes with IndexError if lines contain no FATAL or FAILURE rows."""
    cfg = load_config()
    windows = pd.date_range("2005-06-01 00:00", periods=30, freq="5min")
    win = pd.DataFrame(index=windows)
    win.index.name = "window"
    for col in BASE_COLS:
        win[col] = 1.0
    win["top_midplane"] = "R00-M0"
    lines = pd.DataFrame(
        [(windows[0] + pd.Timedelta(seconds=10), 1, "R00-M0", "INFO")],
        columns=["timestamp", "event_id", "midplane", "level"],
    )
    build_feature_table(win, lines, [], [], cfg)

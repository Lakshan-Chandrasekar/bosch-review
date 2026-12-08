# Forecaster results and ablation study

All numbers below come from `data/processed/forecast_eval.json` and `data/processed/forecast_ablation.json` on the **Test** range (`2005-11-22 17:20` to `2006-01-04 16:00`, `42.9` days, `89` incidents). Every threshold was chosen on Validation (`42.9` days, `99` incidents) and applied once to Test.

## 1. Main forecast table (Test range)

At the main `60`-minute horizon, the Test positive rate is `0.0876` (`8.8%`) and the Forecaster PR AUC is `0.0918` (vs `0.0870` for `severe_count` and `0.0941` for `recent_incident`). At the `30`-minute horizon, the Test positive rate is `0.0438` (`4.4%`) and the Forecaster PR AUC is `0.0467` (vs `0.0432` for `severe_count` and `0.0446` for `recent_incident`).

| Horizon | Budget (set on val) | Warned (of 89) | Recall | Median lead (min) | Actual alerts/day | False alarms/day |
|---|---|---|---|---|---|---|
| 60 min | 1 / day | 4 | 0.045 (4.5%) | 26.0 | 1.14 | 1.05 |
| 60 min | **3 / day (default)** | **18** | **0.202 (20.2%)** | **28.4** | **3.49** | **3.07** |
| 60 min | 5 / day | 25 | 0.281 (28.1%) | 32.7 | 5.47 | 4.89 |
| 30 min | 1 / day | 4 | 0.045 (4.5%) | 3.0 | 1.47 | 1.37 |
| 30 min | 3 / day | 9 | 0.101 (10.1%) | 4.8 | 3.63 | 3.42 |
| 30 min | 5 / day | 15 | 0.169 (16.9%) | 16.9 | 5.50 | 5.15 |

Notice that actual alerts per day on Test (`3.49` at the `3`/day budget) are slightly higher than the Validation target (`3.0`) because Test has a different score distribution than Validation.

## 2. Comparison against baselines (60 min and 30 min)

We compare against `severe_count` (30-minute severe line sum), `recent_incident` (recency of a labelled alert within 6 hours), and `random` (30-seed average at the same budget and cooldown).

### 60-minute horizon

| Model / Baseline | Budget | Warned (of 89) | Recall | Median lead (min) | Actual alerts/day | False alarms/day |
|---|---|---|---|---|---|---|
| Forecaster | 1 / day | 4 | 0.045 | 26.0 | 1.14 | 1.05 |
| `severe_count` | 1 / day | 1 | 0.011 | 31.2 | 1.05 | 1.02 |
| `recent_incident` | 1 / day | 0 | 0.000 | — | 0.72 | 0.72 |
| `random` (30 runs) | 1 / day | 2.8 | 0.032 | 30.0 | 0.71 | 0.64 |
| **Forecaster** | **3 / day** | **18** | **0.202** | **28.4** | **3.49** | **3.07** |
| `severe_count` | 3 / day | 1 | 0.011 | 36.2 | 1.26 | 1.23 |
| `recent_incident` | 3 / day | 3 | 0.034 | 49.8 | 2.63 | 2.56 |
| `random` (30 runs) | 3 / day | 10.6 | 0.119 | 30.5 | 2.80 | 2.55 |
| Forecaster | 5 / day | 25 | 0.281 | 32.7 | 5.47 | 4.89 |
| `severe_count` | 5 / day | 1 | 0.011 | 36.2 | 1.26 | 1.23 |
| `recent_incident` | 5 / day | 21 | 0.236 | 34.0 | 4.52 | 4.03 |
| `random` (30 runs) | 5 / day | 17.5 | 0.197 | 30.9 | 4.78 | 4.38 |
| `recent_incident_rule_no_budget` | unbudgeted | 39 | 0.438 | 31.8 | 9.64 | 8.73 |

### 30-minute horizon

| Model / Baseline | Budget | Warned (of 89) | Recall | Median lead (min) | Actual alerts/day | False alarms/day |
|---|---|---|---|---|---|---|
| Forecaster | 1 / day | 4 | 0.045 | 3.0 | 1.47 | 1.37 |
| `severe_count` | 1 / day | 0 | 0.000 | — | 0.88 | 0.88 |
| `recent_incident` | 1 / day | 0 | 0.000 | — | 0.72 | 0.72 |
| `random` (30 runs) | 1 / day | 1.5 | 0.017 | 15.7 | 0.70 | 0.66 |
| Forecaster | 3 / day | 9 | 0.101 | 4.8 | 3.63 | 3.42 |
| `severe_count` | 3 / day | 0 | 0.000 | — | 1.37 | 1.37 |
| `recent_incident` | 3 / day | 0 | 0.000 | — | 2.58 | 2.58 |
| `random` (30 runs) | 3 / day | 5.4 | 0.061 | 16.2 | 2.75 | 2.62 |
| Forecaster | 5 / day | 15 | 0.169 | 16.9 | 5.50 | 5.15 |
| `severe_count` | 5 / day | 0 | 0.000 | — | 1.37 | 1.37 |
| `recent_incident` | 5 / day | 1 | 0.011 | 29.0 | 4.40 | 4.38 |
| `random` (30 runs) | 5 / day | 9.0 | 0.101 | 16.6 | 4.83 | 4.62 |
| `recent_incident_rule_no_budget` | unbudgeted | 39 | 0.438 | 16.2 | 19.07 | 18.16 |

## 3. Recall per alert category (default 3 / day budget)

On the `89` Test incidents, recall at the default `3` alerts/day budget breaks down as follows:

| Category | Test incidents | 60m warned | 60m recall | 30m warned | 30m recall |
|---|---|---|---|---|---|
| `application / job` | 65 | 13 | 0.200 | 5 | 0.077 |
| `kernel / compute node` | 22 | 3 | 0.136 | 2 | 0.091 |
| `machine service (bglmaster)` | 1 | 1 | 1.000 | 1 | 1.000 |
| `torus link card` | 1 | 1 | 1.000 | 1 | 1.000 |

For `KERNDTLB` specifically, `2` Test incidents contained `KERNDTLB` alerts and `1` was warned at `60` minutes (`0` at `30` minutes).

## 4. Ablation study (`src/experiments/forecast_ablation.py`)

We retrained the Forecaster in memory on Train, calibrated and thresholded on Validation, and evaluated on Test after dropping either `hour_of_day` (`53` features) or all `10` precursor count features (`44` features).

### 60-minute horizon ablation

| Variant | Features | PR AUC | 1/day recall (warned) | 3/day recall (warned) | 5/day recall (warned) | 3/day lead (min) |
|---|---|---|---|---|---|---|
| `full` | 54 | 0.0918 | 0.045 (4) | **0.202 (18)** | 0.281 (25) | 28.4 |
| `no_hour_of_day` | 53 | 0.0924 | 0.011 (1) | **0.090 (8)** | 0.191 (17) | 40.4 |
| `no_precursors` | 44 | 0.0937 | 0.045 (4) | **0.157 (14)** | 0.213 (19) | 25.6 |

### 30-minute horizon ablation

| Variant | Features | PR AUC | 1/day recall (warned) | 3/day recall (warned) | 5/day recall (warned) | 3/day lead (min) |
|---|---|---|---|---|---|---|
| `full` | 54 | 0.0467 | 0.045 (4) | **0.101 (9)** | 0.169 (15) | 4.8 |
| `no_hour_of_day` | 53 | 0.0441 | 0.022 (2) | **0.022 (2)** | 0.079 (7) | 20.6 |
| `no_precursors` | 44 | 0.0455 | 0.022 (2) | **0.090 (8)** | 0.135 (12) | 18.4 |

## 5. Honest reading of what works and what is weak

1. **Over half of the warnings came from `hour_of_day` (daily schedule, not failure physics)**:
   `hour_of_day` is the single highest-importance feature in `forecast_eval.json` (`0.005`). When we drop `hour_of_day` at `H=60` and `3` alerts/day, warned incidents fall from `18/89` (`20.2%`) to `8/89` (`9.0%`)—worse than the `random` baseline (`10.6/89`, `11.9%`). At `H=30` and `3` alerts/day, warned incidents collapse from `9/89` (`10.1%`) to `2/89` (`2.2%`), also well below `random` (`5.4/89`, `6.1%`). That means the full model's edge over random at `3`/day relies heavily on learning *when* jobs/failures tend to be scheduled during the day rather than spotting an impending crash from log content alone.
2. **Precursor features help recall at `3` and `5` alerts/day, even though PR AUC barely moves**:
   Dropping the `10` precursor features reduces `3`/day warned incidents from `18` to `14` (`20.2%` to `15.7%`) at `H=60` and from `9` to `8` (`10.1%` to `9.0%`) at `H=30`, and reduces `5`/day warned incidents from `25` to `19` at `H=60`.
3. **Overall ranking skill is weak**:
   Test PR AUC (`0.0918` at `H=60`) is only slightly above the `0.0876` base rate and slightly below `recent_incident` (`0.0941`). At `5` alerts/day, `recent_incident` catches `21/89` (`23.6%`) vs the Forecaster's `25/89` (`28.1%`). The `76.3%` kernel (Train) -> `73.0%` application/job (Test) category shift is a major reason why patterns learned on Train generalize weakly to Test.
4. **Why `recent_incident` and `severe_count` struggle at `1` and `3` alerts/day**:
   `severe_count` ties on many zero-severe windows and hits `1.26` alerts/day at most, so it only warns `1/89` incidents at `H=60`. `recent_incident` requires an alert in the last `6` hours; under a `3`/day budget its threshold only catches `3/89` at `H=60`.

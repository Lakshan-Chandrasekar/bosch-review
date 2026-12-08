# How our prediction pipeline works

In Day 2, our Prediction slice (the Detective and the Forecaster) turns raw log lines and Day 1 anomalies into structured incidents, precursor signals, and early-warning forecasts. We built everything around a strict time order so the model only ever sees the past when predicting the future.

## 1. Grouping alert lines into incidents

The BGL dataset labels individual log lines as alerts (`348,460` alert lines out of `4,747,963` total lines). A single hardware or software failure often writes hundreds of alert lines in a burst, so counting each line separately would overcount one problem.

In `src/day2/incidents.py`, we group 5-minute windows that contain at least one alert line into incidents using `group_incidents()` with a `60`-minute gap (`incidents.gap_minutes = 60` in `config/config.yaml`). If two alert windows are less than or equal to `60` minutes apart, they belong to the same incident; a quiet gap longer than `60` minutes starts a new incident. Each incident gets an ID (`INC-0001` onward), a start timestamp (`start`, which is the **onset**), an end timestamp (`end`), duration, alert types, category, and affected hardware locations.

Across the full `214`-day log (`2005-06-03` to `2006-01-04`), this produces **525 incidents** with a median duration of `0.7` minutes.

## 2. Strict time split (no random shuffling)

Because logs happen over time, random train/test splitting would leak future system behavior into training. In `src/common/timesplit.py`, we split the `61,841` five-minute windows strictly by time (`60%` train, `20%` validation, `20%` test), snapping boundaries to 5-minute window starts:

* **Train** (`2005-06-03` to `2005-10-10 18:40`): **337** incidents
* **Validation** (`2005-10-10 18:40` to `2005-11-22 17:20`, `42.9` days): **99** incidents
* **Test** (`2005-11-22 17:20` to `2006-01-04 16:00`, `42.9` days): **89** incidents

We train models and mine precursors only on **Train**, calibrate probabilities and choose alert thresholds only on **Validation**, and evaluate once on **Test**.

## 3. Precursor events (Detective)

In `src/day2/detective_agent.py`, we look for events that appear more often in the `60` minutes before an incident onset (`pre_onset` windows) than during `normal` windows, using **only the Train range** (`337` incidents, `4,044` pre-onset windows, `31,500` normal windows).

For each event with at least `5` Train incidents of support, we compute add-one smoothed lift:

$$\text{lift} = \frac{(\text{pre\_hits} + 1) / (n_{\text{pre}} + 2)}{(\text{normal\_hits} + 1) / (n_{\text{normal}} + 2)}$$

We found `37` events meeting the minimum support and kept the top `20` as `precursors.json` (the top `10` become count features in the Forecaster). We also run an honesty check: `26.0%` of pre-onset windows have log lines versus `20.6%` of normal windows (an `activity_lift` of `1.263`), which means part of the lift comes from the log simply being busier before failures. After removing quiet windows (`lift_active_windows_only`), `12` of the top `20` precursors still have lift `>= 2.0`, `4` are mostly severe, and `0` are mostly alert lines.

## 4. Spread path and blast radius (Detective)

For each of the `1,392` items (`525` incidents and `867` confirmed or downgraded Day 1 anomalies), the Detective traces what happened from `120` minutes before onset to the end:

* **Spread path**: We take located severe lines (falling back to all located lines if there are no severe lines) between onset and end, find the earliest timestamp per midplane, and sort them by time. Each entry records the midplane and its `lag_minutes` from the first affected midplane. Across the `525` incidents, `260` spread across more than one midplane.
* **Blast radius**: Counts distinct racks, midplanes, node cards, and nodes hit between onset and end (`based_on` notes whether severe lines or all lines were used). Across all `525` incidents, the median blast radius is `1.0` midplane and `2.0` nodes.
* **Root cause candidate**: At the first affected midplane, we pick the earliest unusual event (either severe or Train lift `>= 2.0`) in the `[start - 120 min, end]` window. This finds a candidate for `511` of `525` incidents (`97.3%`), with a median timing of `0.0` minutes before onset (meaning most candidates appear right at onset rather than well ahead of it).

## 5. Onset target and past-only features (Forecaster)

In `src/day2/forecaster_agent.py`, the Forecaster asks at every 5-minute window: *"Will a NEW incident start within the next $H$ minutes?"* for horizons $H = 30$ and $H = 60$ minutes (`main_horizon = 60`).

* **Target**: `y[i] = 1` if an incident onset falls in windows `i+1` through `i+H/5`. Windows already inside an ongoing incident (`gt_in_incident`) are excluded from training and scoring, because warning about an incident that is already happening is not useful. We also purge windows at the end of Train and Validation whose horizon reaches past the split boundary.
* **Past-only features** (`54` features total): Day 1 window stats, rolling sums and peaks (`30m`, `60m`, `180m`, `360m`), `60m` severe-line slope, counts of the top `10` Train precursors in the last `60` minutes, busiest midplane severe counts, Doctor's rolling robust z-score, Skeptic's last verdict (only for anomalies that already ended by window start), minutes since last `FATAL`/`FAILURE` line, `hour_of_day`, and `day_of_week`.
* **Model**: `HistGradientBoostingClassifier` (`class_weight="balanced"`, `max_iter=300`, `learning_rate=0.05`, `max_leaf_nodes=31`, `l2_regularization=1.0`), calibrated with a sigmoid (Platt) curve fitted on Validation.

## 6. Alert budget and evaluation

In `src/evaluation/forecast_metrics.py`, we grade models the way an on-call engineer experiences alerts:

* **Alert budgets**: Instead of picking an arbitrary probability cutoff, we test fixed budgets of **1, 3, and 5 alerts per day** (default `3`). For each budget, we search Validation scores to find the lowest threshold that stays within the daily budget, then apply that threshold once on Test.
* **Cooldown**: After an alert fires, the next `H / 5` windows (`12` windows = `60` minutes for $H = 60$) are silenced so one buildup does not page repeatedly.
* **Scoring**: An incident is **warned** if an alert fires in `[onset - H, onset]`. Lead time is measured from the **first** alert in that window to `onset`. Any alert without an onset in the next $H$ minutes is a **false alarm**.

## 7. Baselines

We compare the Forecaster on the exact same Test windows, budgets, and cooldown rules against three baselines:

1. **Severe count (`severe_count`)**: Rolling sum of severe lines over the last `30` minutes (`n_severe_sum_30m`).
2. **Recent incident (`recent_incident`)**: Recency score `clip(1 - minutes_since_last_alert / 360, 0, None)` over the last `6` hours (plus an unbudgeted rule baseline `recent_incident_rule_no_budget` that fires whenever an alert happened in the last `6` hours).
3. **Random alarms (`random`)**: Uniform random scores averaged over `30` seeds at the same daily budgets and cooldown. This checks how many incidents get warned purely by chance when firing `1`, `3`, or `5` times per day.

## 8. The category shift (why Test is hard)

A major finding in our data is a sharp **category shift** between Train/Validation and Test:

* **Train** (`337` incidents): `76.3%` (`257`) are `kernel / compute node`, while only `15.7%` (`53`) are `application / job`.
* **Validation** (`99` incidents): `81.8%` (`81`) are `kernel / compute node`, and `12.1%` (`12`) are `application / job`.
* **Test** (`89` incidents): `73.0%` (`65`) are `application / job`, and only `24.7%` (`22`) are `kernel / compute node`.

Because the model and precursors were learned mostly on kernel failures, and Test is dominated by application/job failures, generalization to Test is genuinely difficult (Test PR AUC is `0.0918` against a `0.088` positive rate at $H=60$). We analyze the numbers and ablation results honestly in `docs/forecast_results.md`.

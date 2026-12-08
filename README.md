# LogPulse

Our project for the Bosch AI Innovation Hackathon. LogPulse reads the log of the Blue Gene/L supercomputer (the BGL dataset from Loghub). It finds unusual periods, double checks them before raising an alert, explains what happened, tries to warn before a new incident starts, and suggests what to do.

The work is split between seven small agents. Each one is a plain Python module, and a LangGraph flow runs them in order. Everything runs on one laptop.

## Team

| Who | Part |
|---|---|
| Lakshan | Data and the Sentinel (reading, cleaning, grouping log lines), EDA, Milestone 1 |
| Runjan | Doctor and Skeptic (finding and checking anomalies), Day 1 runner, Milestone 2 |
| Shresth | Detective and Forecaster (incidents, root cause candidates, early warning), Milestone 3 |
| Tahir | Recommender, Advisor, LangGraph flow, dashboard, Docker, final demo |

Each of us worked on our own branch and opened a pull request. Runjan reviewed and merged.

## The problem

On call engineers get far too many alerts. BGL alone has 4,747,963 log lines over 214 days (June 2005 to January 2006), and 348,460 of them are alert lines. Nobody can read that. Most tools only fire once something is already broken, and a lot of what they send is noise, so people stop paying attention.

What we wanted to give the engineer:

- Less noise: millions of lines become a short list, and the Skeptic removes what looks like noise.
- A warning before the incident, with an alert budget (for example 3 warnings a day) that the engineer picks.
- A next step: where to look (rack and midplane), why, and what to do.
- Proof: every answer points to IDs like `INC-0042` or `ANOM-0137` that you can open and check.
- Data that stays on site: the Advisor uses a local LLM (Ollama) by default, and cloud LLMs are only used if you add a key.

## The agents

| Agent | What it does | How |
|---|---|---|
| Reader (Sentinel) | Splits each line into columns, masks numbers and IDs, groups lines into 1,125 templates, then merges similar ones into 336 events | regex, Drain3, MiniLM embeddings + DBSCAN |
| Doctor | Flags unusual 5 minute windows | robust z score + Isolation Forest |
| Skeptic | Marks each flag confirmed, downgraded or rejected | 4 rule checks: persistence, detector agreement, daily rhythm, noise |
| Detective | Explains an incident: timeline, how it spread, how many nodes were hit, a root cause candidate | precursor statistics learned on the TRAIN range, networkx graph |
| Forecaster | Gives High / Medium / Low risk that a new incident starts in the next 30 or 60 minutes | gradient boosted trees on past only features, strict 60/20/20 time split |
| Recommender | Suggests up to 3 actions with urgency and expected recovery time | hand written playbook (`config/playbook.yaml`) + past incident stats |
| Advisor | Answers questions in plain English and cites the evidence IDs it used | local Ollama model (`llama3.2:3b`), optional cloud LLM, rule based fallback |

The LangGraph flow (`src/orchestrator/graph.py`) runs them in order and also prepares the data the Time Machine page replays.

We call it a root cause *candidate* on purpose. It is a statistical link, not proof.

```mermaid
flowchart LR
    raw[("BGL.log<br/>4.7M lines")] --> reader["Reader"]
    reader --> doctor["Doctor"] --> skeptic["Skeptic"]
    skeptic --> detective["Detective"]
    reader --> forecaster["Forecaster"]
    detective --> forecaster
    detective --> recommender["Recommender"]
    forecaster --> recommender
    recommender --> advisor["Advisor"]
    detective --> advisor
    forecaster --> advisor
    advisor --> ui["Dashboard"]
    skeptic --> ui
```

## Headline numbers

| | Result |
|---|---|
| Less noise | 4.7 million lines become 680 confirmed anomalies (one per 6,982 lines) |
| Incidents caught | 94% by the Doctor alone, 87% after the Skeptic (TEST range, 89 incidents) |
| False alarms | 1.49 a day down to 0.65 a day when we keep only confirmed anomalies (56% fewer) |
| Early warning | 18 of 89 test incidents warned at 3 alerts a day (about 1 in 5). Random alarms warn about 11 (1 in 8) |
| Evidence | every Advisor answer cites IDs, and an LLM answer that mentions an ID it was not given is thrown away |

The TEST range is the last 20% of the time (2005-11-22 to 2006-01-04). Detection works well. Warning before an incident is hard on this data: the gain over random is real but small, and we show exactly how small further down.

## Quick start: just the dashboard

You only need the results the pipeline already saved in `data/processed/`. These are not in the repo because they are large. Ask Lakshan for them, or run the full pipeline below.

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements-app.txt
streamlit run app/Home.py
```

Open http://localhost:8501. Press Ctrl+C in the terminal to stop it. Do not change the numpy, scikit-learn or joblib versions in `requirements-app.txt`, because the saved Forecaster model needs them.

## Full setup (Python 3.12, Windows PowerShell)

### 1. Get the data

```powershell
mkdir data\raw
curl.exe -L -o data\raw\BGL.zip "https://zenodo.org/records/8196385/files/BGL.zip?download=1"
tar -xf data\raw\BGL.zip -C data\raw
```

This gives `data/raw/BGL.log` (about 743 MB). It is gitignored. Never commit it.

### 2. Install

```powershell
python -m venv .venv
.venv\Scripts\activate
$env:PIP_CONSTRAINT = "$PWD\build-constraints.txt"
python -m pip install -r requirements.txt
$env:PIP_CONSTRAINT = $null
```

`build-constraints.txt` is there because drain3 builds as an empty package with a new setuptools. If `import drain3` still fails, run `python -m pip cache remove drain3` and install again. The first run downloads the MiniLM model (about 90 MB). After that everything works offline.

### 3. Run

```powershell
python -m src.day1.run_day1     # Reader, Doctor, Skeptic (about 73 seconds)
python -m src.day2.run_day2     # incidents, Detective, Forecaster, Recommender
streamlit run app/Home.py       # dashboard at http://localhost:8501
```

Everything is written to `data/processed/`.

### 4. Tests

```powershell
python -m pytest
```

### Quick test run

To check that everything runs in a few seconds, read only the first 100,000 lines:

```powershell
$env:LOGPULSE_TEST_LINES = "100000"
python -m src.day1.run_day1
python -m src.day2.run_day2
streamlit run app/Home.py
Remove-Item Env:LOGPULSE_TEST_LINES
```

This writes to `data/processed_test/`, so your full results are safe. The numbers from a test run mean nothing.

### Optional: local LLM for the Advisor

Install Ollama from https://ollama.com, then run `ollama pull llama3.2:3b`. The Advisor tries Ollama first, then a cloud key if you set one in `.env`, then plain rule based answers. So the Ask Advisor page works even with no LLM. Never commit `.env`.

### Docker

The image only holds the dashboard. Run the pipeline first, then:

```powershell
docker compose up --build                            # dashboard at http://localhost:8501
docker compose --profile llm up -d --build           # dashboard + Ollama
docker compose exec ollama ollama pull llama3.2:3b   # once
docker compose --profile llm down                    # stop
```

We wrote the Docker files without Docker on our laptops, so they have not been tested yet.

## The dashboard

| Page | What you see |
|---|---|
| Home | the summary, headline numbers and what each agent did |
| 1 Explore | the dataset, how a raw line becomes an event, daily volume |
| 2 Anomalies | every flagged window, the Skeptic's verdict and the log lines behind it |
| 3 Incidents | the Detective's timeline, spread and root cause candidate, plus recommended actions |
| 4 Risk | the forecast against simple rules and random alarms, with an alert budget slider |
| 5 Ask Advisor | questions in plain English, answers with evidence IDs, and the made up ID check |
| 6 Time Machine | rewind a past incident and step forward to see what we would have known at each moment |

## Results

### Detection (TEST range, 89 incidents)

| Stage | Anomalies | False alarms | Flags that were real | Incidents caught |
|---|---|---|---|---|
| Doctor, everything flagged | 166 | 64 | 61% | 94% |
| Skeptic: confirmed + downgraded | 134 | 45 | 66% | 87% |
| Skeptic: confirmed only | 104 | 28 | 73% | 75% |

Over the whole log the Doctor flags 3.4% of windows and catches 95% of incidents. The numbers come from `data/processed/validation.json`.

### Incidents

The labels give 525 incidents: 337 in TRAIN, 99 in validation and 89 in TEST. (The Day 1 tables count 523, because the first 24 hours are a warm up and are not scored.)

### Early warning (TEST range, 60 minutes ahead)

A warning counts if an alert fires in the hour before an incident starts. Every method gets the same alert budget, and thresholds are picked on the validation range.

| Alerts a day | Method | Incidents warned (of 89) | False alarms a day |
|---|---|---|---|
| 1 | Our forecast | 4 | 1.05 |
| 1 | Random alarm (30 runs) | 2.8 | 0.64 |
| 3 | **Our forecast** | **18** | 3.07 |
| 3 | An incident in the last 6 hours | 3 | 2.56 |
| 3 | Random alarm (30 runs) | 10.6 | 2.55 |
| 5 | Our forecast | 25 | 4.89 |
| 5 | An incident in the last 6 hours | 21 | 4.03 |
| 5 | Random alarm (30 runs) | 17.5 | 4.38 |

What this means:

- At 3 alerts a day we warn 1 in 5 incidents, against about 1 in 8 for random alarms. That is better than all 30 random runs, but only a little.
- At 5 alerts a day the simple rule "an incident happened in the last 6 hours" is about as good as our model.
- The median lead time is 28 minutes, but random alarms also get about 30, so it does not prove anything by itself.
- 30 minutes ahead is worse: 9 of 89 at 3 alerts a day (random about 5).
- By type at 3 alerts a day: application / job 13 of 65, kernel 3 of 22.

**What happens if we remove features** (`src/experiments/forecast_ablation.py`, full write up in `docs/forecast_results.md`):

- Without the time of day, the forecast warns only 8 of 89 at 3 alerts a day, which is worse than random. So most of the gain comes from learning *when* in the day failures tend to happen, not from warning signs in the log.
- Without the 10 precursor features it drops from 18 to 14. The precursors do help a bit.

### Time Machine examples (TEST range)

- **INC-0440** (2005-11-23 03:31): the alert fires at 03:15 on midplane R62-M0, where the incident starts. That is 16.5 minutes of warning. One of the reasons is "debugger died" lines, a precursor the Detective learned.
- **INC-0478** (2005-12-04 18:31): a big kernel incident with 1,036 alert lines. Risk stays Low the whole hour before it, so no warning. Most test incidents look like this one.

### Detective and Recommender

The Detective finds a root cause candidate for 97% of incidents, but for 83% it is just the first alert line, so on BGL it mostly re-describes the incident. The Recommender wrote actions for the 278 alerts that fired, and 68% of them came from the generic playbook rule, because most warnings have no event text that matches a specific rule.

## Limitations

- Every BGL alert line is FATAL or FAILURE, so severity overlaps the labels. Catching an incident while it happens is the easy part here. The early warning is the real test.
- Failure types change over time: TRAIN incidents are 76% kernel, TEST incidents are 73% application / job.
- BGL has no CPU, memory or response time data. We use error rate, new event types and severity as stand ins.
- Day 1 settings were chosen while looking at the whole log, so the Day 1 TEST numbers are not fully blind. Day 2 thresholds were set on the validation range only.
- Labels are only used for grading, except for the Forecaster and the Detective's precursor search, and those use the TRAIN range only.
- We wrote the playbook ourselves. We are not BGL operators, so the actions are sensible first steps, not proven fixes.
- With 89 test incidents, every test number has a wide margin of error.
- The default Advisor model is small (3B). It only sees the evidence we give it and has to cite IDs, but it can still misread things.
- The Time Machine replays saved predictions. It is not a live stream.

## Using another dataset

Only the adapter knows what a raw line looks like. We added `src/adapters/hdfs_adapter.py` as a second example, and `docs/new_dataset_guide.md` walks through the steps:

1. Write an adapter with `parse_lines(lines)` that returns the same 9 columns as the BGL adapter (see `src/common/schemas.py`).
2. Point the Reader at it and set `paths.raw_log` in `config/config.yaml`.
3. Map your own "where" onto `rack` and `midplane` (for example host and service).
4. Map your severity words onto ERROR, FATAL, SEVERE or FAILURE.
5. No labels? Put `-` in `label`. Detection still works, but grading and the Forecaster need labelled incidents.

Known bug: the BGL adapter crashes on a batch where no node name has a dash. There is a test for it marked as expected to fail.

## Project structure

```
bosch-review/
├── app/                   Streamlit dashboard (only reads data/processed)
├── config/                config.yaml (all settings) and playbook.yaml (actions)
├── src/
│   ├── adapters/          BGL and HDFS line parsers
│   ├── common/            config, schemas, IDs, time split, storage, logger
│   ├── day1/              Reader, templates, features, Doctor, Skeptic, findings
│   ├── day2/              incidents, Detective, Forecaster, Recommender, Advisor
│   ├── evaluation/        grading against the labels
│   ├── experiments/       forecast ablation
│   └── orchestrator/      LangGraph flow
├── data/raw/              put BGL.log here (never committed)
├── data/processed/        pipeline outputs (never committed)
├── docs/                  explainers, data contracts, demo script, milestone reports
├── notebooks/             first look at the data
├── tests/
├── requirements.txt       full pipeline
└── requirements-app.txt   dashboard only
```

`app.py`, `run_day1.py`, `src/sentinel.py`, `src/pathologist.py`, `src/graph.py` and `outputs/` are our first Day 1 prototype. We kept them for reference. The current code does not use them.

## Docs

- `docs/sentinel_explained.md`: how the Reader cleans and groups the logs
- `docs/prediction_explained.md`: how incidents and the forecast work
- `docs/forecast_results.md`: full forecast results and the ablation
- `docs/new_dataset_guide.md`: how to plug in a new dataset
- `docs/DATA_CONTRACTS.md`: the columns and ID formats every agent reads and writes
- `docs/demo_script.md`: the 5 minute demo
- Milestone reports: `docs/Milestone1_...pdf` to `docs/End_to_End_Demonstration.pdf`

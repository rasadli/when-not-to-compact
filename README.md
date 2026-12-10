# When Not to Compact — budget-aware Parquet compaction in Spark

INFT 4836 Intro to Big Data Analytics · Team "Distributed Disappointment" · due 15 Dec 2026.
The task breakdown is in `INFT4836_Compaction_Implementation_Plan.html`, and the approved proposal is in `INFT_4836_project_proposal.pdf`.

## Setup (Windows, native)

Requirements: Java 17 with `JAVA_HOME` set, and Python 3.11 (PySpark 3.5 does not support 3.13).

```powershell
python -m pip install uv
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -r requirements.lock.txt
```

Spark on Windows needs Hadoop's `winutils.exe` and `hadoop.dll`. They go in `tools/hadoop/bin/` (gitignored), and
`src/spark_session.py` sets `HADOOP_HOME` to that folder when it isn't already set. The files are community builds for Hadoop 3.3.5 from
`github.com/cdarlint/winutils` (PySpark 3.5.10 bundles the Hadoop 3.3.4 client):

| File | SHA-256 |
|---|---|
| winutils.exe | `a0ca6e358357c41ef56ebdb02c38e4a4d55da7ca7a13001678bb2ef7d644adea` |
| hadoop.dll | `d3dd64afdc85f2a7eb5345abf2ecaa744b0a157de40859313337d47f81ee1c7b` |

On macOS or Linux, skip the winutils step.

## Data

```powershell
.\scripts\download_data.ps1
.venv\Scripts\python.exe -m src.prepare_data configs/base.yaml
```

`prepare_data` writes `data/staging/{clean,base,holdout}` **once**. It refuses to overwrite them unless you pass `--force`.
See `docs/data.md` for row counts.

## Rules

- Every parameter comes from `configs/*.yaml` (loaded with `src.config.load_config`) or a run's `meta.json`, never from numbers typed into code.
- Every Spark session is created with `src.spark_session.get_spark()`.
- Seeds: pilot 1, 2; evaluation 101–105. **No parameter changes after looking at evaluation runs.**
- Never compare timings across machines. The benchmark machine is listed below.
- Work on branches, run `pytest` before merging into `main`, and put the task ID in each commit message (e.g. "2.3 compact_partition").
- During benchmark runs: keep the laptop on power, disable sleep, close other apps, and pause OneDrive sync of this folder.

## Status (10 Dec 2026)

| Task | State |
|---|---|
| 0.1 Deliverables | `docs/deliverables.md` drafted. Still needs checking against the rubric on Blackboard. |
| 0.2 Inventory | Nothing existed before this repo. |
| 0.3 Frozen config | `configs/base.yaml`, `stable.yaml`, `shift.yaml`, `src/config.py`, `docs/metrics.md` |
| 0.4 Repository | Local git repo and skeleton done. Not yet pushed to a shared GitHub repo. |
| 0.5 Benchmark machine | `results/machine_Rashad.json` (i7, 12 logical cores, 15.7 GB, NVMe). Confirm as the official machine. |
| 1.1 Toolchain | Python 3.11.18, PySpark 3.5.10, Java 17.0.10. Smoke test passes. `requirements.lock.txt` written. |
| 1.2 Spark session | `src/spark_session.py` |
| 1.3 Download | Jan and Feb 2024 in `data/raw/` |
| 1.4 Clean | `data/staging/clean`: 5,972,117 rows, 60 dates |
| 1.5 Split | base 4,180,670 (70.00%), holdout 1,791,447 in 16 chunks. Rows add up. |

Benchmark machine: **Rashad** (`results/machine_Rashad.json`).

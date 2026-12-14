# When Not to Compact — budget-aware Parquet compaction in Spark

INFT 4836 Intro to Big Data Analytics · Team "Distributed Disappointment" (Lala Huseynova, Khavar Jabbarli,
Khizri Sakhrayev, Rashad Asadli) · due 15 Dec 2026.
The approved proposal is `INFT_4836_project_proposal.pdf`; the final report is `report/INFT4836_Final_Report.docx`.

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

On macOS or Linux, skip the winutils step and use `.venv/bin/python` instead of `.venv\Scripts\python.exe`
(and `scripts/download_data.sh` instead of the `.ps1` script).

If Hadoop is installed and `HADOOP_CONF_DIR` points to an HDFS configuration, nothing changes: `get_spark()` sets
`spark.hadoop.fs.defaultFS=file:///`, so all table paths stay on the local disk (the table code uses `os.*`).

## Data

```powershell
.\scripts\download_data.ps1
.venv\Scripts\python.exe -m src.prepare_data configs/base.yaml
```

`prepare_data` writes `data/staging/{clean,base,holdout}` **once**. It refuses to overwrite them unless you pass `--force`.
See `docs/data.md` for row counts.

## Reproduce

Run everything from the repo root in this order. Steps 5–8 need the benchmark machine; nothing else does.

```powershell
.\scripts\download_data.ps1                                     # 1. raw TLC data (Jan + Feb 2024)
.venv\Scripts\python.exe -m src.prepare_data configs/base.yaml   # 2. clean + 70/30 split (written once)
.venv\Scripts\python.exe -m scripts.build_snapshot               # 3. fragmented initial snapshot
.venv\Scripts\python.exe -m pytest -q                            # 4. tests
.venv\Scripts\python.exe -m experiments.microbench_compaction    # 5. RQ1 microbenchmarks
.venv\Scripts\python.exe -m experiments.microbench_queries
.venv\Scripts\python.exe -m src.cost_model                       # 6. fit results/cost_model.json
.venv\Scripts\python.exe scripts/run_batch.py --config configs/stable.yaml --scenario stable --methods all --seeds 1 --out results/pilot
#                                                                  # 7. pilot: C_all -> configs/base.yaml budget.c_all_per_cycle
.venv\Scripts\python.exe scripts/run_batch.py --config configs/stable.yaml --scenario stable --methods none all filecount ours --seeds 101 102 103 104 105
.venv\Scripts\python.exe scripts/run_batch.py --config configs/shift.yaml  --scenario shift  --methods none all filecount ours --seeds 101 102 103 104 105
#                                                                  # 8. the 40 core runs (resumable)
.venv\Scripts\python.exe -m analysis.make_all                    # 9. all tables, figures and the report
```

`analysis.make_all` regenerates everything in step 9 from the committed `results/` files, so it works on a fresh clone
without the data. The report is built from `report/template.docx` into `report/INFT4836_Final_Report.docx`.

## Rules

- Every parameter comes from `configs/*.yaml` (loaded with `src.config.load_config`) or a run's `meta.json`, never from numbers typed into code.
- Every Spark session is created with `src.spark_session.get_spark()`.
- Seeds: pilot 1, 2; evaluation 101–105. **No parameter changes after looking at evaluation runs.**
- Never compare timings across machines. The benchmark machine is listed below.
- Run `pytest` before each commit, and put the task ID in the commit message (e.g. "2.3 compact_partition").
- During benchmark runs: keep the laptop on power, disable sleep, close other apps, and pause OneDrive sync of this folder.

## Status (14 Dec 2026)

All phases are complete; the final report is built from the committed results by `analysis.make_all`.
Run the tests with `python -m pytest -q` (45 tests).

| Phase | State |
|---|---|
| Data, snapshot (1.x, 2.4) | `docs/data.md`: 4,180,670 base rows, 60 partitions, 2,118 files, 122 MB |
| Table ops, workload, harness (2–3) | `src/table_ops.py`, `src/workload.py`, `src/queries.py`, `src/eventlog.py` |
| RQ1 microbenchmarks and cost model (4) | `results/microbench/`, `results/cost_model.json`, `results/rq1_summary.json` |
| Policies (5) | `src/policies/`: `none`, `all`, `filecount`, `ours` (features `# (a)`, `# (b)`, `# (c)` in `budget_aware.py`) |
| Pilot and tuning (6) | C_all = 3.701 s, B = 0.25 × C_all; λ = 0.5, H = 4 frozen before evaluation (`docs/results_notes.md`) |
| Evaluation (6–7) | 40 core runs in `results/raw/` (4 methods × 2 scenarios × seeds 101–105); summaries in `results/summary_*` |
| Report (8) | `report/build_report.py` → `report/INFT4836_Final_Report.docx` |

**Not run** (implemented, but no results): the budget sweep (`--sweep`, 0.10 / 0.50 × C_all) and the ablations
`ours_nodecay`, `ours_notype`, `ours_noskip`. The report lists this as a limitation.

**Added after the evaluation runs** (14 Dec): `analysis/qtype.py`, a secondary split of query time into
filter + count vs full scans, computed from the existing event logs. No run or parameter was changed.
The same day `get_spark()` gained `fs.defaultFS=file:///` (see Setup); it does not affect the Windows benchmark runs.

Benchmark machine: **Rashad** (`results/machine_Rashad.json`, Intel Core i5-12450H, Windows 11). All reported timings come from it.

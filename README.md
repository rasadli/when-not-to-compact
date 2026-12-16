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

### Supplementary experiments (exploratory, 14 Dec 2026)

Added after the main evaluation, with the same code, configs, seeds and machine; results go only to `results/supp/`
and do not change the main results. `bash scripts/run_supplementary.sh` runs them one after another (~5.5 h):

- **Budget sweep:** file-count rule and ours at B = 0.10 and 0.50 × C_all, both scenarios, seeds 101–105
  (`results/supp/sweep/`; B = 0.25, no compaction and compact-all come from `results/raw/`).
- **Single-machine scalability:** reduced RQ1 microbenchmarks with Spark local[1], [2], [4], [8]
  (`experiments/scalability.py` → `results/supp/scalability/`). local[N] is threads on one machine, not a cluster.
- **Larger data:** January–June 2024 (needs `yellow_tripdata_2024-03..06.parquet` in `data/raw/`;
  `scripts/build_large_snapshot.py`), one microbenchmark at local[4].
- **Ablations (optional):** `ours_nodecay`, `ours_notype`, `ours_noskip`, shifting workload (`results/supp/ablation/`).

`python -m analysis.supplementary` writes `results/supp/summary_*.csv` and `results/supp/figures/`.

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
| 0.1 Deliverables | `docs/deliverables.md` drafted. Still needs checking against the rubric on Blackboard. |
| 0.2 Inventory | Nothing existed before this repo. |
| 0.3 Frozen config | `configs/base.yaml`, `stable.yaml`, `shift.yaml`, `src/config.py`, `docs/metrics.md` |
| 0.4 Repository | Private repo github.com/rasadli/when-not-to-compact (solo work, so no collaborators needed). |
| 0.5 Benchmark machine | `results/machine_Rashad.json` (Intel Core i5-12450H, 12 logical cores, 15.7 GB, NVMe). Confirm as the official machine. |
| 1.1 Toolchain | Python 3.11.18, PySpark 3.5.10, Java 17.0.10. Smoke test passes. `requirements.lock.txt` written. |
| 1.2 Spark session | `src/spark_session.py` |
| 1.3 Download | Jan and Feb 2024 in `data/raw/` |
| 1.4 Clean | `data/staging/clean`: 5,972,117 rows, 60 dates |
| 1.5 Split | base 4,180,670 (70.00%), holdout 1,791,447 in 16 chunks. Rows add up. |
| 2.1–2.5 Table ops | `src/table_ops.py`: stats, fragmented writer, safe compaction + recovery, snapshot, ingestion |
| 2.4 Snapshot | `data/snapshots/initial`: 60 partitions, 2,118 files (median 36 per partition), 122 MB. Built with `python -m scripts.build_snapshot` |
| 2.6 Tests | `tests/test_table_ops.py` (6 tests) |
| 3.1–3.3 Workload & harness | `src/queries.py`, `src/workload.py`, `src/timing.py`, `src/eventlog.py` (schema frozen, see `docs/metrics.md`) |
| 3.4 Tests | `tests/test_workload.py`, `tests/test_queries.py`. |
| 4.1–4.2 Microbenchmarks | `experiments/microbench_queries.py`, `experiments/microbench_compaction.py` → `results/microbench/` |
| 4.3 Cost model | `src/cost_model.py` (`python -m src.cost_model` writes `results/cost_model.json`) |
| 4.4–4.5 RQ1 | `analysis/rq1.py` → `results/figures/rq1_*.png`, `results/rq1_summary.json` |
| 5.1–5.4 Policies | `src/policies/`: `none`, `all`, `filecount`, `ours` (features marked `# (a)`, `# (b)`, `# (c)` in `budget_aware.py`) |
| 5.5 Executor | `src/simulator.py`: shared admission rule and debt carry-over |
| 5.6–5.7 Tests, ablations | `tests/test_policies.py`; ablations `ours_nodecay`, `ours_notype`, `ours_noskip` |
| 6.1–6.5 Simulator & runners | `src/simulator.py`, `scripts/run_experiment.py`, `scripts/run_batch.py`, `scripts/check_complete.py` |
| 6.2 Smoke | 8 runs (4 methods × 2 scenarios) pass `scripts/check_smoke.py` |
| 6.3 Pilot | C_all = 3.701 s (compact-all, stable, seed 1, 161 s per run); B = 0.25 × C_all = 0.93 s |
| 7.1–7.5 Analysis | `analysis/aggregate.py`, `rq2.py`, `rq3.py`, `plots.py`; tested in `tests/test_analysis.py` |
| 8.1–8.2 Report | `report/build_report.py` fills the course template; methods and RQ1 written, RQ2/RQ3 placeholders |

Benchmark machine: **Rashad** (`results/machine_Rashad.json`, Intel Core i5-12450H, Windows 11). All reported timings come from it.

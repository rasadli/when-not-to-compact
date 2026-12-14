# Results notes

All timings come from the benchmark machine **Rashad** (`results/machine_Rashad.json`), Spark local[4], 4 GB driver.

## RQ1: cost of small files and of compaction (Phase 4, 10 Dec 2026)

Microbenchmarks: `experiments/microbench_queries.py` (≈13 min) and `experiments/microbench_compaction.py` (≈3.5 min).
Regenerate the figures and tables with `python -m src.cost_model` and then `python -m analysis.rq1`.
Figures: `results/figures/rq1_query_time.*`, `rq1_compaction_time.*`, `rq1_pred_vs_measured.*`.

### Slowdown from fragmentation (median over 5 reps; filter/count also over 6 median-size partitions)

| query type | T(f=1) s | T(f=200) s | slowdown |
|---|---|---|---|
| filter | 0.127 | 0.377 | 2.96× |
| count | 0.101 | 0.316 | 3.13× |
| full_scan | 0.370 | 12.696 | 34.35× |

f = files per partition. Full scans read 60 × f files in total (12,000 at f = 200), so full scans suffer much more
from fragmentation than single-partition queries. Below about 10 files per partition, filter and count queries are
flat (~0.1 s): Spark's fixed per-query overhead dominates there.

### Compaction cost
Compacting one partition takes ≈0.29 s at 10 files, ≈0.40 s at 50, ≈0.58 s at 100, ≈0.88 s at 200 and ≈1.47 s at 400 files.
It grows roughly linearly with the number of input files and hardly depends on partition size (2.0–3.2 MB of data),
because a partition this small fits in one task.

### Cost model (`results/cost_model.json`): T = a + b·n_files + c·MB

| model | a | b (per file) | c (per MB) | R² | MAPE in-sample | MAPE leave-one-f-out |
|---|---|---|---|---|---|---|
| filter | 0.1289 | 0.001183 | 0 (dropped) | 0.968 | 10.5% | 11.1% |
| count | 0.1018 | 0.000998 | 0 (dropped) | 0.966 | 12.2% | 13.3% |
| full_scan | 0.3066 | 0.001021 | 0 (dropped) | 0.998 | 4.6% | 5.6% |
| compact | 0.2640 | 0.002950 | 0.0106 | 0.982 | 6.7% | 7.3% |

MB was dropped for the query models because it doesn't vary independently of n_files in those benchmarks (rule in
`src/cost_model.py`: within-group coefficient of variation < 10%). All per-file coefficients are positive, so
compaction is predicted to help every query type, full scans included. Feature (b) still matters, because the
savings per query type differ, and full scans are counted once per scan while filter/count are counted per partition.

**Transfer to multi-partition queries (4.4, not in the fitting data):** count over 2 partitions MAPE 11.8%,
over 3 partitions 7.3%. Example at f = 200: predicted 0.70 s vs measured 0.70 s (3 partitions).
**Acceptance:** compaction-cost MAPE is 7.3% (leave-one-f-out), well below the 30% limit.

### Noise
Coefficient of variation across the 5 repetitions: queries median 8% (16% of settings above 15%, max 42%; the noisy
ones are the ~0.1 s queries, where a few ms of jitter is a large share); compaction median 7% (7% of settings above 15%).
Windows file locks forced 6 short retries over both benchmarks (0.35 s of waiting in total).

### Go / no-go
**GO.** The smallest filter/count slowdown (2.96× at f = 200) is far above the 1.5× threshold, so fragmentation in
the main experiment is large enough to measure. No change to `rows_per_file` is needed.

### RQ1 answer (draft)
Small files slow Spark queries substantially, and the effect grows with the number of files a query has to open.
A single-partition filter or count query becomes about 3× slower when its partition is split into 200 files instead
of 1, and a full scan over all 60 partitions becomes about 34× slower (0.37 s → 12.7 s). Compaction itself is cheap
by comparison but not free: about 0.3 s for a partition with 10 files, rising linearly to about 1.5 s for 400 files.
A linear model in the number of files predicts query time within 6–13% and compaction time within 7%
(leave-one-out MAPE), which is accurate enough to drive the budget-aware policy.

## Pilot tuning and config freeze (6.3–6.4)

Ours, decay λ ∈ {0.5, 0.7, 0.9} × horizon H ∈ {2, 3, 4}, pilot seeds 1–2, both scenarios; chosen by mean J (`results/pilot_tune/summary.csv`):

```
         shift  stable  mean_J  n_runs
setting                               
l0.5_h4  202.3   200.1   201.2       4
l0.7_h3  201.2   204.1   202.7       4
l0.7_h4  205.9   204.0   204.9       4
l0.9_h4  209.8   209.4   209.6       4
l0.5_h3  208.8   212.3   210.5       4
l0.7_h2  212.6   211.0   211.8       4
l0.9_h3  216.0   217.1   216.5       4
l0.5_h2  220.1   224.2   222.1       4
l0.9_h2  238.0   230.9   234.4       4
```

**Frozen:** λ = 0.5, H = 4, θ = 1.0, B = 0.25 × C_all = 0.25 × 3.701 s. Frozen at 2026-12-11 02:00; no changes after this.

## RQ2 / RQ3: core evaluation (40 runs, seeds 101–105, B = 0.25 × C_all)

Mean J in seconds (± 95% CI), from `results/summary_methods.csv`:

| method | stable J | shift J |
|---|---|---|
| none | 279.0 ± 53.9 | 248.5 ± 19.8 |
| all | 123.5 ± 9.5 | 121.6 ± 6.0 |
| filecount | 215.5 ± 18.9 | 213.5 ± 16.8 |
| ours | 213.7 ± 19.9 | 207.8 ± 16.1 |

- **RQ2:** ours vs file-count is a tie in J (paired −1.7 ± 15.0 s, p = 0.76). Compact-all is best overall.
- **RQ3:** after the shift ours puts 46% of its compaction time on the new hot set, against 10% for file-count
  (p = 0.003). Post-shift J is not significantly different (p = 0.43). No budgeted run reaches the time-to-target.
- **Budget use:** both budgeted methods used about 77% of the 13.9 s allocated (granularity: one compaction costs 0.3–0.8 s).
- **Outlier:** stable/none seed 102 (J = 350 s, ingestion also slower, 22.4 s against ~19 s): background load on the
  machine. Kept; comparisons are paired.

### Secondary: query time by type (`analysis/qtype.py`, added after the runs)
Full scans are 15% of the queries but 74–79% of the budgeted methods' query time. Ours minus file-count:

| scenario | filter + count | full scans |
|---|---|---|
| stable | −8.4 ± 4.4 s (−16%, p = 0.006) | +6.9 ± 10.9 s (p = 0.15) |
| shift | −6.7 ± 2.3 s (−14%, p = 0.001) | +2.3 ± 5.6 s (p = 0.32) |

Ours is faster on targeted queries in all 10 seed pairs. The full-scan difference cancels this in J.

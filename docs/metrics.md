# Metrics and definitions (task 0.3)

## One cycle
`ingest → run the cycle's queries → policy.observe → policy.select → compaction`.
Compaction in cycle *c* benefits cycle *c+1*. No method compacts after the final cycle's queries.
16 cycles; in the shift scenario the hot set changes at cycle 8.

## Cost
J = Σ_q T_q + Σ_p T_compact,p — total query wall time plus total compaction wall time over the run,
measured on the same machine (see `results/machine_*.json`). Ingestion time is logged but **not** part of J.

- **Total query time**: sum of wall-clock seconds of all queries in all cycles.
- **Total compaction time**: sum of wall-clock seconds of all compactions in all cycles.

## Budget
Per-cycle budget B = fraction × C_all, where C_all = compact-all's mean compaction seconds per compacting cycle
(cycles 0–14), measured in the pilot (6.3). Main fraction 0.25; sweep 0.10 / 0.50.
**Budget definition (soft budget on actual time, task 5.5).** Each cycle a budgeted method may *start* a
compaction only if its actual seconds spent so far plus the predicted cost fit in the available budget.
A running compaction cannot be cut off halfway, so a misprediction can overshoot; the overshoot is carried
as debt and reduces the following cycles' budget until repaid: `debt = max(0, debt + spent − B)`,
`available = max(0, B − debt)`. Unused budget is not saved for later cycles. Both budgeted methods
(file-count rule and ours) use this same executor (`src/simulator.py`), so they are treated identically.
Compact-all runs with an unlimited budget.

Worked example (B = 10 s): cycle 0 spends 25 s → debt 15; cycle 1 has 0 s available, spends 0 → debt 5;
cycle 2 has 5 s available.

For both budgeted methods the report gives: allocated B, total actual compaction seconds, number of cycles
that overshot, the largest overshoot, and the final unpaid debt.

## Adaptation (RQ3, shift scenario)
- **Post-shift cost (primary)**: query time, compaction time and J summed over cycles ≥ shift.
- **Time to target**: target = 1.1 × compact-all's mean per-cycle query time over the last 3 cycles (same seed).
  Cycles after the shift until a method's per-cycle query time is ≤ target for 3 consecutive observed cycles;
  otherwise "not reached" (no number assigned).
- **Budget share on new hot set**: share of post-shift compaction seconds spent on `hot_after` partitions.
- **Compaction without subsequent targeted access** ("wasted compaction", an upper bound): compaction seconds on
  partitions that no filter/count query touches in the next 3 cycles (only compactions with all 3 future cycles observed).
  Full scans also read these partitions.

## Secondary metric (added after the evaluation runs, 14 Dec)
- **Query time by type**: total query seconds split into targeted queries (filter + count) and full scans, with a paired
  t-test ours vs file-count per scenario (`analysis/qtype.py` → `results/summary_qtype.json`). Not planned before the
  runs; reported as an explanation of RQ2/RQ3, not as a primary result.

## Reporting
Every metric: mean ± 95% CI over the 5 evaluation seeds (101–105). Pilot seeds: 1, 2.
**No parameter changes after looking at evaluation runs.**

## Event log schema (task 3.3, FROZEN)
One CSV row per event (`src/eventlog.py`), flushed after every write:

`run_id, scenario, method, budget_frac, seed, cycle, event, qid, qtype, partitions, seconds, predicted_seconds,
files_read, bytes_read, n_files_before, n_files_after, bytes, rows, budget_available, debt, decision, reason, benefit_s`

| event | Fields filled |
|---|---|
| `ingest` | partitions, rows, seconds (logged, **not** in J) |
| `query` | qid, qtype, partitions, seconds, files_read, bytes_read, predicted_seconds |
| `decision` | one per partition considered: partition, decision (selected/skipped), reason, benefit_s, predicted_seconds (= predicted compaction cost) |
| `compact` | seconds, predicted_seconds, n_files_before/after, bytes |
| `cycle_end` | seconds (actual compaction spend), budget_available, debt |
| `run_complete` | — |

Decision reasons: `fits_budget`, `over_budget`, `not_worth_it` (ours, feature c), `actual_budget_exhausted` (executor),
`unbudgeted` (compact-all). The `not_worth_it` rows are the direct evidence for "when not to compact".
Multi-partition values in `partitions` are joined with `;`.

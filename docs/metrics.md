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
Soft budget on actual time with debt carry-over: overspending in one cycle reduces the next cycle's budget.
File-count rule and our policy get the same B and the same executor.

## Adaptation (RQ3, shift scenario)
- **Post-shift cost (primary)**: query time, compaction time and J summed over cycles ≥ shift.
- **Time to target**: target = 1.1 × compact-all's mean per-cycle query time over the last 3 cycles (same seed).
  Cycles after the shift until a method's per-cycle query time is ≤ target for 3 consecutive observed cycles;
  otherwise "not reached" (no number assigned).
- **Budget share on new hot set**: share of post-shift compaction seconds spent on `hot_after` partitions.
- **Compaction without subsequent targeted access** ("wasted compaction", an upper bound): compaction seconds on
  partitions that no filter/count query touches in the next 3 cycles (only compactions with all 3 future cycles observed).
  Full scans also read these partitions.

## Reporting
Every metric: mean ± 95% CI over the 5 evaluation seeds (101–105). Pilot seeds: 1, 2.
**No parameter changes after looking at evaluation runs.**

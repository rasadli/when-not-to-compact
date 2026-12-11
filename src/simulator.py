"""Phase 5.5 (executor + budget carry-over) and Phase 6.1 (cycle simulator, added later).

Budget definition (soft budget on actual time): each cycle a budgeted method may START a compaction
only if its actual seconds spent so far plus the predicted cost fit in the available budget. A running
compaction cannot be cut off, so a misprediction can overshoot; the overshoot is carried as debt and
reduces the following cycles' budget until repaid. Unused budget is not saved. Both budgeted methods
use this same code.
"""
from src.table_ops import compact_partition


def available_budget(budget_s, debt):
    """Budget a method may use this cycle."""
    return max(0.0, budget_s - debt)


def next_debt(debt, spent, budget_s):
    """Carry any overspend forward until repaid; unused budget is not saved."""
    return max(0.0, debt + spent - budget_s)


def execute_compactions(spark, table, chosen, stats, budget_s, cm, log, cycle, compact_fn=compact_partition):
    """Run the chosen compactions in order under the actual-time admission rule; return actual seconds spent."""
    by_part = stats.set_index("partition")
    spent = 0.0
    for p in chosen:
        row = by_part.loc[p]
        pred = cm.compact_cost(row.n_files, row.bytes)
        if spent + pred > budget_s:                     # actual spend so far + prediction
            log.write(cycle=cycle, event="decision", partitions=p, decision="skipped",
                      reason="actual_budget_exhausted", predicted_seconds=pred)
            continue
        res = compact_fn(spark, table, p)
        spent += res["seconds"]
        log.write(cycle=cycle, event="compact", partitions=p, seconds=res["seconds"],
                  predicted_seconds=pred, n_files_before=res["n_before"],
                  n_files_after=res["n_after"], bytes=res["bytes"])
    return spent


# ---------------------------------------------------------------- 6.1 cycle simulator
import json, os, platform, shutil, subprocess, time
from pathlib import Path


def files_and_bytes(idx, q):
    """What a query reads, from the stats taken before the cycle's queries (file listing, not physical I/O)."""
    parts = list(idx.index) if q["qtype"] == "full_scan" else q["partitions"]
    sub = idx.loc[parts]
    return int(sub.n_files.sum()), int(sub.bytes.sum())


def run_id_for(cfg, scenario, method, seed, budget_frac):
    from src.config import config_hash
    return f"{scenario}_{method}_b{budget_frac}_s{seed}_c{config_hash(cfg)}"


def run(cfg, scenario, method, seed, budget_frac, out_dir, keep_table=False):
    """One experiment run: <purpose root>/<scenario>/<run folder>. Cycle order:
    ingest -> queries -> policy.observe -> policy.select -> compaction (none after the final cycle)."""
    from src.spark_session import get_spark, dump_conf
    from src.table_ops import partition_stats, prepare_workdir, ingest, RETRIES, _rmtree
    from src.workload import load_or_make_schedule, ingestion_targets
    from src.queries import run_query
    from src.timing import timed, warm_up
    from src.eventlog import EventLog
    from src.cost_model import CostModel
    from src.policies import make_policy

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if (out_dir / "events.csv").exists():
        raise FileExistsError(f"{out_dir} already has events.csv; delete it or use a new folder")
    shift_cycle = cfg["workload"]["shift_cycle"]
    if (scenario == "shift") != (shift_cycle is not None):
        raise ValueError(f"scenario {scenario!r} does not match workload.shift_cycle={shift_cycle} (wrong config file?)")
    cm = CostModel.load(cfg["cost_model"])
    policy = make_policy(method, cfg, cm)
    if policy.budgeted:
        c_all = cfg["budget"]["c_all_per_cycle"]
        if c_all is None:
            raise ValueError("budget.c_all_per_cycle is not set: run the compact-all pilot first (6.3)")
        budget_s = budget_frac * c_all
    else:
        budget_s = float("inf")

    spark = get_spark(cores=cfg["spark"]["cores"], driver_mem=cfg["spark"]["driver_mem"])
    dump_conf(spark, out_dir / "spark_conf.json")
    run_id = run_id_for(cfg, scenario, method, seed, budget_frac)     # unique per scenario and config
    meta = {"run_id": run_id, "scenario": scenario, "method": method, "seed": seed, "budget_frac": budget_frac,
            "budget_s": budget_s if policy.budgeted else None, "machine": platform.node(),
            "git": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "git_dirty": bool(subprocess.run(["git", "status", "--porcelain", "--", "src", "configs"],
                                             capture_output=True, text=True).stdout.strip()),
            "start": time.strftime("%Y-%m-%d %H:%M:%S"), "config": cfg}

    t_run = time.perf_counter()
    table = prepare_workdir(cfg["data"]["snapshot"], str(out_dir))
    all_dates = sorted(partition_stats(table)["partition"])
    sched = load_or_make_schedule(all_dates, cfg, scenario, seed, folder=out_dir.parents[1] / "schedules")
    log = EventLog(out_dir / "events.csv", {"run_id": run_id, "scenario": scenario,
                                           "method": method, "budget_frac": budget_frac, "seed": seed})
    warm_up(spark, table, all_dates)                      # not logged
    n_cycles = cfg["workload"]["n_cycles"]
    debt, ingested = 0.0, 0
    for c in range(n_cycles):
        targets = ingestion_targets(all_dates, c, cfg, seed)
        t0 = time.perf_counter()
        rows = ingest(spark, table, cfg["data"]["holdout"], c, targets, cfg["table"]["ingest_rows_per_file"])
        ingested += rows
        log.write(cycle=c, event="ingest", partitions=";".join(targets), rows=rows,
                  seconds=time.perf_counter() - t0)       # logged, not part of J
        spark.catalog.clearCache()
        stats = partition_stats(table)                    # unchanged until compaction
        idx = stats.set_index("partition")
        qs = [q for q in sched if q["cycle"] == c]
        for q in qs:
            files, nbytes = files_and_bytes(idx, q)
            pred = cm.query_time(q["qtype"], files, nbytes)
            sec = timed(run_query, spark, table, q)
            log.write(cycle=c, event="query", qid=q["qid"], qtype=q["qtype"],
                      partitions=";".join(q["partitions"]), seconds=sec,
                      files_read=files, bytes_read=nbytes, predicted_seconds=pred)
        policy.observe(qs)
        spent, avail = 0.0, None
        if c < n_cycles - 1:                              # no queries follow the last cycle
            avail = available_budget(budget_s, debt)
            chosen = policy.select(stats, avail)
            for d in policy.decisions:
                log.write(cycle=c, event="decision", partitions=d["partition"],
                          decision=d["decision"], reason=d["reason"],
                          benefit_s=d["benefit"], predicted_seconds=d["cost"])
            spent = execute_compactions(spark, table, chosen, stats, avail, cm, log, c)
            if policy.budgeted:
                debt = next_debt(debt, spent, budget_s)   # carry overspend until repaid
        log.write(cycle=c, event="cycle_end", seconds=spent, debt=debt if policy.budgeted else None,
                  budget_available=avail if (policy.budgeted and avail is not None) else None)
    log.write(event="run_complete")
    log.close()
    meta.update(final_debt=debt if policy.budgeted else None, ingested_rows=ingested,
                wall_seconds=time.perf_counter() - t_run, file_lock_retries=dict(RETRIES),
                end=time.strftime("%Y-%m-%d %H:%M:%S"))
    if keep_table:
        meta["final_table_rows"] = spark.read.parquet(table).count()
    with open(out_dir / "meta.json", "w") as f:
        json.dump(meta, f, indent=2, default=str)
    spark.stop()
    if not keep_table:
        _rmtree(table)
    return meta

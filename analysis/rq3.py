"""Task 7.3: adaptation after the workload shift. Every parameter comes from the runs' meta.json.

Usage: python -m analysis.rq3 [results_root] [--seeds ...]
"""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from analysis.aggregate import ci95, load_events, out_dir_for
from analysis.rq2 import per_cycle_query, cycle_figure
from src.workload import date_range

K = HOLD = TAIL = 3
TOL = 0.10


def analyse(root, seeds=None, fig_dir="results/figures"):
    root = Path(root)
    metas = [json.load(open(p)) for p in (root / "shift").rglob("meta.json")]
    assert metas, f"no shift runs under {root}"
    assert len({json.dumps(m["config"], sort_keys=True) for m in metas}) == 1, "shift runs used different configs"
    cfg = metas[0]["config"]
    w = cfg["workload"]
    SHIFT, N_CYCLES = w["shift_cycle"], w["n_cycles"]
    NEW_HOT = set(date_range(*w["hot_after"]))
    assert SHIFT + HOLD <= N_CYCLES and N_CYCLES - TAIL >= SHIFT, "too few cycles after the shift"
    seeds = seeds or cfg["seeds"]["eval"]

    ev = load_events(root / "shift", seeds)
    ev = ev[ev.budget_frac.isin([0.0] + list(cfg["budget"]["fractions_main"]))]
    meta = ev.groupby("run_id")[["method", "seed"]].first()
    ev = ev[ev.cycle.notna()].assign(cycle=lambda d: d.cycle.astype(int))
    post = ev[ev.cycle >= SHIFT]

    # 1) post-shift cost (primary)
    pq_ = post[post.event == "query"].groupby("run_id").seconds.sum().rename("post_query_s")
    pc_ = post[post.event == "compact"].groupby("run_id").seconds.sum().rename("post_compact_s")
    out = meta.join(pq_).join(pc_).fillna({"post_compact_s": 0.0})
    out["post_J"] = out.post_query_s + out.post_compact_s

    # 2) time to a fixed target (compact-all's final level, same seed); NaN = not reached
    per_cycle = ev[ev.event == "query"].groupby(["run_id", "cycle"]).seconds.sum()
    all_runs = meta[meta.method == "all"]
    target = {seed: (1 + TOL) * per_cycle.loc[rid].loc[N_CYCLES - TAIL:].mean()
              for rid, seed in zip(all_runs.index, all_runs.seed)}

    def time_to_target(rid):
        t = target.get(meta.loc[rid, "seed"])
        if t is None:
            return np.nan
        s = per_cycle.loc[rid].sort_index().loc[SHIFT:]
        for i in range(len(s) - HOLD + 1):                  # complete windows only
            if (s.iloc[i:i + HOLD] <= t).all():
                return i
        return np.nan

    out["time_to_target"] = [time_to_target(r) for r in out.index]

    # 3) share of post-shift compaction seconds spent on the new hot set
    pcomp = post[post.event == "compact"]
    on_hot = pcomp[pcomp.partitions.isin(NEW_HOT)].groupby("run_id").seconds.sum()
    out["new_hot_share"] = (on_hot.reindex(out.index).fillna(0.0) / out.post_compact_s).where(out.post_compact_s > 0)

    # 4) compaction without subsequent targeted access (complete K-cycle windows only; upper bound on waste)
    qs = ev[(ev.event == "query") & (ev.qtype != "full_scan")].copy()
    qs["part"] = qs.partitions.astype(str).str.split(";")
    qs = qs.explode("part")
    touched = set(zip(qs.run_id, qs.cycle, qs.part))
    comp = ev[(ev.event == "compact") & (ev.cycle <= N_CYCLES - 1 - K)].copy()
    comp["untouched"] = [not any((r, c + k, p) in touched for k in range(1, K + 1))
                         for r, c, p in zip(comp.run_id, comp.cycle, comp.partitions.astype(str))]
    out["untargeted_compact_s"] = comp[comp.untouched].groupby("run_id").seconds.sum().reindex(out.index).fillna(0.0)
    out["compact_s_windowed"] = comp.groupby("run_id").seconds.sum().reindex(out.index).fillna(0.0)

    metrics = ["post_J", "post_query_s", "post_compact_s", "time_to_target",
               "new_hot_share", "untargeted_compact_s"]
    rows = []
    for m, g in out.groupby("method"):
        row = {"method": m, "n": len(g), "reached": f"{g.time_to_target.notna().sum()}/{len(g)}"}
        for k in metrics:
            row[k + "_mean"], row[k + "_ci95"] = g[k].mean(), ci95(g[k])
        rows.append(row)
    summary = pd.DataFrame(rows).set_index("method")
    od = out_dir_for(root)
    out.to_csv(od / "summary_rq3_runs.csv")
    summary.to_csv(od / "summary_rq3.csv")
    cycle_figure(per_cycle_query(ev), f"Per-cycle query time, shifting workload "
                 f"(mean ± 95% CI, n={meta.seed.nunique()})", "rq3_shift_per_cycle", fig_dir, shift=SHIFT)
    return out, summary


def main(argv):
    seeds = None
    if "--seeds" in argv:
        i = argv.index("--seeds"); seeds, argv = [int(x) for x in argv[i + 1:]], argv[:i]
    _, summary = analyse(Path(argv[0]) if argv else Path("results/raw"), seeds)
    print(summary.round(3).T.to_string())


if __name__ == "__main__":
    main(sys.argv[1:])

"""Task 7.1: per-run and per-method summaries.

Usage, from the repo root: python -m analysis.aggregate [results_root] [config] [--seeds 1 2]
Default: results/raw with the evaluation seeds from the config. Outputs go to results/ for results/raw,
and into the root folder itself for any other root (smoke, pilot), so they never mix.
"""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
from src.config import load_config


def ci95(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return np.nan
    return stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))


def out_dir_for(root):
    root = Path(root)
    return root.parent if root.name == "raw" else root


def load_metas(root):
    rows = []
    for p in Path(root).rglob("meta.json"):
        m = json.load(open(p))
        rows.append({"run_id": m["run_id"], "budget_s": m.get("budget_s"), "machine": m.get("machine"),
                     "git": m.get("git"), "wall_seconds": m.get("wall_seconds"),
                     "ingested_rows": m.get("ingested_rows"), "folder": str(p.parent)})
    return pd.DataFrame(rows).set_index("run_id") if rows else pd.DataFrame()


def load_events(root, seeds):
    files = list(Path(root).rglob("events.csv"))
    assert files, f"no events.csv under {root}"
    ev = pd.concat([pd.read_csv(p) for p in files], ignore_index=True)
    complete = ev.loc[ev.event == "run_complete", "run_id"].unique()
    ev = ev[ev.run_id.isin(complete) & ev.seed.isin(seeds)]          # evaluation runs only
    assert len(ev), f"no complete runs with seeds {seeds} under {root}"
    assert ev.groupby("run_id").scenario.nunique().max() == 1, "run_id shared across scenarios"
    cfg_per_scen = ev.assign(cfg=ev.run_id.str.rsplit("_c", n=1).str[1]).groupby("scenario").cfg.nunique()
    assert (cfg_per_scen == 1).all(), "runs of one scenario used different configs"
    return ev


def run_table(ev, metas=None):
    meta = ev.groupby("run_id")[["scenario", "method", "budget_frac", "seed"]].first()
    q = ev[ev.event == "query"].groupby("run_id").seconds.sum().rename("query_s")
    c = ev[ev.event == "compact"].groupby("run_id").seconds.agg(["sum", "size"])
    c.columns = ["compact_s", "n_compactions"]
    ing = ev[ev.event == "ingest"].groupby("run_id").agg(ingest_s=("seconds", "sum"), ingested_rows=("rows", "sum"))
    runs = meta.join(q).join(c).join(ing).fillna({"compact_s": 0.0, "n_compactions": 0})
    runs["J"] = runs.query_s + runs.compact_s
    # soft-budget accounting (NaN for unbudgeted methods)
    ce = ev[ev.event == "cycle_end"].copy()
    ce["overshoot"] = (ce.seconds - ce.budget_available).clip(lower=0)
    bud = ce.groupby("run_id").agg(n_overshoot=("overshoot", lambda s: int((s > 1e-9).sum())),
                                   max_overshoot_s=("overshoot", "max"),
                                   final_debt_s=("debt", "last"))
    runs = runs.join(bud)
    budgeted = ce.groupby("run_id").budget_available.apply(lambda s: s.notna().any())
    for col in ("n_overshoot", "max_overshoot_s"):
        runs.loc[~budgeted.reindex(runs.index).fillna(False).astype(bool), col] = np.nan
    if metas is not None and len(metas):
        runs = runs.join(metas[["budget_s", "wall_seconds"]].rename(columns={"budget_s": "budget_per_cycle_s"}))
    return runs


def method_table(runs):
    return (runs.groupby(["scenario", "method", "budget_frac"])
                .agg(n=("J", "size"),
                     J_mean=("J", "mean"), J_sd=("J", "std"), J_ci95=("J", ci95),
                     Q_mean=("query_s", "mean"), Q_ci95=("query_s", ci95),
                     C_mean=("compact_s", "mean"), C_ci95=("compact_s", ci95),
                     n_compactions=("n_compactions", "mean"),
                     budget_per_cycle_s=("budget_per_cycle_s", "first"),
                     overshoot_cycles=("n_overshoot", "mean"),
                     max_overshoot_s=("max_overshoot_s", "max"),
                     final_debt_mean_s=("final_debt_s", "mean"),
                     final_debt_max_s=("final_debt_s", "max")))


def main(argv):
    seeds = None
    if "--seeds" in argv:
        i = argv.index("--seeds")
        seeds, argv = [int(s) for s in argv[i + 1:]], argv[:i]
    root = Path(argv[0]) if argv else Path("results/raw")
    cfg = load_config(argv[1] if len(argv) > 1 else "configs/base.yaml")
    seeds = seeds or cfg["seeds"]["eval"]
    runs = run_table(load_events(root, seeds), load_metas(root))
    out = out_dir_for(root)
    runs.to_csv(out / "summary_runs.csv")
    summary = method_table(runs)
    summary.to_csv(out / "summary_methods.csv")
    print(summary.round(2).to_string())
    return runs, summary


if __name__ == "__main__":
    main(sys.argv[1:])

"""Task 7.2 (+ 7.7 if the sweep ran): partition choice at equal budget.

Usage: python -m analysis.rq2 [results_root] [config] [--seeds ...]   (after analysis.aggregate)
"""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib.pyplot as plt
from src.config import load_config
from analysis.aggregate import ci95, load_events, out_dir_for
from analysis.plots import METHOD_COLORS, METHOD_LABELS, ordered, save


def paired(piv, a, b):
    d = (piv[a] - piv[b]).dropna()
    t = stats.ttest_rel(piv[a], piv[b], nan_policy="omit") if len(d) >= 2 else None
    return {"n": int(len(d)), "mean_diff": float(d.mean()), "ci95": float(ci95(d)),
            "t": float(t.statistic) if t else None, "p": float(t.pvalue) if t else None}


def per_cycle_query(ev):
    q = ev[ev.event == "query"].groupby(["run_id", "cycle"]).seconds.sum().rename("q").reset_index()
    return q.merge(ev.groupby("run_id")[["method", "budget_frac", "seed"]].first(), left_on="run_id", right_index=True)


def cycle_figure(pc, title, name, fig_dir, shift=None):
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    for m in ordered(pc.method.unique()):
        g = pc[pc.method == m].groupby("cycle").q
        mean, ci = g.mean(), g.agg(ci95).fillna(0)
        ax.plot(mean.index, mean.values, marker="o", ms=3, color=METHOD_COLORS.get(m), label=METHOD_LABELS.get(m, m))
        ax.fill_between(mean.index, mean - ci, mean + ci, color=METHOD_COLORS.get(m), alpha=0.15, lw=0)
    if shift is not None:
        ax.axvline(shift, color="#dc2626", ls="--", lw=1)
        ax.text(shift + 0.1, ax.get_ylim()[1] * 0.97, "workload shift", color="#dc2626", fontsize=8, va="top")
    ax.set_xlabel("cycle"); ax.set_ylabel("query time per cycle, s"); ax.set_title(title)
    ax.legend(frameon=False, fontsize=8); ax.grid(alpha=0.25)
    save(fig, name, fig_dir)


def analyse(root, cfg, seeds, scenario="stable", fig_dir="results/figures"):
    out = out_dir_for(root)
    runs = pd.read_csv(out / "summary_runs.csv")
    B = cfg["budget"]["fractions_main"][0]
    s = runs[(runs.scenario == scenario) & (runs.seed.isin(seeds))]
    main = s[s.budget_frac.isin([0.0, B])]
    res = {"scenario": scenario, "budget_frac": B, "n_seeds": int(main.seed.nunique())}

    # table: J, Q, C mean +- CI per method
    res["table"] = {m: {k: {"mean": float(g[k].mean()), "ci95": float(ci95(g[k]))} for k in ("J", "query_s", "compact_s")}
                    for m, g in main.groupby("method")}

    piv = {v: main.pivot_table(index="seed", columns="method", values=v) for v in ("J", "query_s", "compact_s")}
    if {"ours", "filecount"} <= set(main.method):
        res["ours_minus_filecount"] = {v: paired(piv[v], "ours", "filecount") for v in ("J", "query_s")}
    if {"ours", "all"} <= set(main.method):
        res["ours_vs_all_pct"] = {
            "query_time": float(100 * piv["query_s"]["ours"].mean() / piv["query_s"]["all"].mean()),
            "compaction_time": float(100 * piv["compact_s"]["ours"].mean() / piv["compact_s"]["all"].mean())}
        res["ours_minus_all_J"] = paired(piv["J"], "ours", "all")
    if {"filecount", "all"} <= set(main.method):
        res["filecount_vs_all_pct"] = {
            "query_time": float(100 * piv["query_s"]["filecount"].mean() / piv["query_s"]["all"].mean()),
            "compaction_time": float(100 * piv["compact_s"]["filecount"].mean() / piv["compact_s"]["all"].mean())}

    bcols = ["budget_per_cycle_s", "compact_s", "n_overshoot", "max_overshoot_s", "final_debt_s"]
    bud = main[main.budget_frac == B].groupby("method")[bcols].agg(["mean", "max"])
    res["budget_accounting"] = {m: {f"{c}_{a}": (None if pd.isna(v) else float(v)) for (c, a), v in row.items()}
                                for m, row in bud.iterrows()}

    ev = load_events(Path(root) / scenario, seeds)
    pc = per_cycle_query(ev)
    cycle_figure(pc[pc.budget_frac.isin([0.0, B])], f"Per-cycle query time, {scenario} workload "
                 f"(mean ± 95% CI, n={res['n_seeds']})", f"rq2_{scenario}_per_cycle", fig_dir)

    # 7.7 budget sweep (only if more than one budget fraction exists)
    fracs = sorted(f for f in s.budget_frac.unique() if f > 0)
    if len(fracs) > 1:
        fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
        for ax, v, lab in zip(axes, ("J", "query_s"), ("J = query + compaction, s", "total query time, s")):
            for m in ("filecount", "ours"):
                g = s[s.method == m].groupby("budget_frac")[v]
                ax.errorbar(g.mean().index, g.mean(), yerr=g.agg(ci95), marker="o", capsize=3,
                            color=METHOD_COLORS[m], label=METHOD_LABELS[m])
            for m in ("none", "all"):
                if m in set(s.method):
                    ax.axhline(s[s.method == m][v].mean(), color=METHOD_COLORS[m], ls=":", label=METHOD_LABELS[m])
            ax.set_xlabel("budget fraction of C_all"); ax.set_ylabel(lab); ax.grid(alpha=0.25)
        axes[0].legend(frameon=False, fontsize=8)
        save(fig, f"rq2_{scenario}_budget_sweep", fig_dir)
        res["sweep"] = {m: {str(f): {"J": float(g.J.mean()), "J_ci95": float(ci95(g.J)), "n": int(len(g))}
                            for f, g in s[s.method == m].groupby("budget_frac")} for m in ("filecount", "ours")}

    with open(out / f"summary_rq2_{scenario}.json", "w") as f:
        json.dump(res, f, indent=2)
    return res


def main(argv):
    seeds = None
    if "--seeds" in argv:
        i = argv.index("--seeds"); seeds, argv = [int(x) for x in argv[i + 1:]], argv[:i]
    root = Path(argv[0]) if argv else Path("results/raw")
    cfg = load_config(argv[1] if len(argv) > 1 else "configs/stable.yaml")
    res = analyse(root, cfg, seeds or cfg["seeds"]["eval"])
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])

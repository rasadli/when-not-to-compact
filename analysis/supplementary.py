"""Supplementary (exploratory) analyses: budget sweep, single-machine scalability, ablations.

Usage, from the repo root: python -m analysis.supplementary
Reads results/raw (main runs, B = 0.25) and results/supp/{sweep,scalability,ablation}; skips parts whose inputs are
missing. Writes results/supp/summary_*.csv and results/supp/figures/supp_*.{pdf,png}. The main results are not touched.
"""
import glob, json, os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy import stats
from src.config import load_config
from src.workload import date_range
from analysis.aggregate import ci95, load_events, run_table
from analysis.plots import save, METHOD_COLORS, METHOD_LABELS

SUPP = "results/supp"
FIG = f"{SUPP}/figures"
cfg = load_config("configs/base.yaml")
SEEDS = cfg["seeds"]["eval"]
C_ALL = cfg["budget"]["c_all_per_cycle"]
N_COMPACTING = cfg["workload"]["n_cycles"] - 1          # no compaction in the last cycle


def mci(x, nd=1):
    return f"{np.mean(x):.{nd}f} ± {ci95(x):.{nd}f}"


def post_shift(ev):
    """Post-shift J and the share of post-shift compaction seconds on the new hot set, per run."""
    w = load_config("configs/shift.yaml")["workload"]
    new_hot = set(date_range(*w["hot_after"]))
    post = ev[ev.cycle.notna() & (ev.cycle >= w["shift_cycle"])]
    q = post[post.event == "query"].groupby("run_id").seconds.sum()
    c = post[post.event == "compact"]
    cs = c.groupby("run_id").seconds.sum().reindex(q.index).fillna(0.0)
    hot = c[c.partitions.isin(new_hot)].groupby("run_id").seconds.sum().reindex(q.index).fillna(0.0)
    return pd.DataFrame({"post_J": q + cs, "new_hot_share": (hot / cs).where(cs > 0)})


def paired(a, b):
    """Per-seed paired difference a - b (Series indexed by seed)."""
    a, b = a.sort_index(), b.sort_index()
    assert list(a.index) == list(b.index), "seeds do not match"
    d = a - b
    return {"mean_diff": d.mean(), "ci95": ci95(d), "p": stats.ttest_rel(a, b).pvalue, "n": len(d)}


# ---------------------------------------------------------------- 1. budget sweep
def sweep():
    if not glob.glob(f"{SUPP}/sweep/*/*/events.csv"):
        print("sweep: no runs yet"); return
    runs, ps = [], []
    for root in ("results/raw", f"{SUPP}/sweep"):
        for scen in ("stable", "shift"):
            ev = load_events(f"{root}/{scen}", SEEDS)
            r = run_table(ev)
            if scen == "shift":
                r = r.join(post_shift(ev))
            runs.append(r)
    runs = pd.concat(runs)
    runs = runs[~runs.index.duplicated()]
    runs["budget_total_s"] = runs.budget_frac * C_ALL * N_COMPACTING
    runs["utilization"] = (runs.compact_s / runs.budget_total_s).where(runs.budget_frac > 0)
    runs.to_csv(f"{SUPP}/summary_sweep_runs.csv")

    rows = []
    for (scen, m, b), g in runs.groupby(["scenario", "method", "budget_frac"]):
        row = {"scenario": scen, "method": m, "budget_frac": b, "n": len(g),
               "B_per_cycle_s": b * C_ALL if b else np.nan}
        for k in ("J", "query_s", "compact_s", "n_compactions", "utilization", "n_overshoot", "final_debt_s",
                  "post_J", "new_hot_share"):
            if k in g and g[k].notna().any():
                row[k + "_mean"], row[k + "_ci95"] = g[k].mean(), ci95(g[k])
        rows.append(row)
    summ = pd.DataFrame(rows)
    summ.to_csv(f"{SUPP}/summary_sweep.csv", index=False)

    pr = []
    for scen in ("stable", "shift"):
        for b in sorted(runs[runs.budget_frac > 0].budget_frac.unique()):
            s = runs[(runs.scenario == scen) & (runs.budget_frac == b)]
            o, f = s[s.method == "ours"].set_index("seed"), s[s.method == "filecount"].set_index("seed")
            for k in ["J", "query_s"] + (["post_J", "new_hot_share"] if scen == "shift" else []):
                pr.append({"scenario": scen, "budget_frac": b, "metric": k, **paired(o[k], f[k])})
    pr = pd.DataFrame(pr)
    pr.to_csv(f"{SUPP}/summary_sweep_paired.csv", index=False)
    pd.set_option("display.width", 220)
    print("== budget sweep (mean ± 95% CI, n = 5)")
    cols = ["scenario", "method", "budget_frac", "J_mean", "J_ci95", "query_s_mean", "compact_s_mean",
            "n_compactions_mean", "utilization_mean", "n_overshoot_mean", "final_debt_s_mean"]
    print(summ[[c for c in cols if c in summ]].round(2).to_string(index=False))
    print("== paired ours - filecount")
    print(pr.round(3).to_string(index=False))

    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, scen in zip(axes, ("stable", "shift")):
        s = summ[summ.scenario == scen]
        for m in ("filecount", "ours"):
            g = s[s.method == m].sort_values("budget_frac")
            ax.errorbar(g.compact_s_mean, g.J_mean, yerr=g.J_ci95, xerr=g.compact_s_ci95, marker="o", capsize=3,
                        color=METHOD_COLORS[m], label=METHOD_LABELS[m])
            for _, r in g.iterrows():
                ax.annotate(f"B={r.budget_frac:.2f}", (r.compact_s_mean, r.J_mean), textcoords="offset points",
                            xytext=(6, 4), fontsize=7, color=METHOD_COLORS[m])
        for m in ("none", "all"):
            r = s[s.method == m].iloc[0]
            ax.errorbar(r.compact_s_mean, r.J_mean, yerr=r.J_ci95, marker="s", capsize=3, linestyle="none",
                        color=METHOD_COLORS[m], label=METHOD_LABELS[m])
        ax.set_title(f"{scen} workload"); ax.set_xlabel("total compaction time, s")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("total cost J, s (mean ± 95% CI, n=5)")
    axes[0].legend(fontsize=8)
    save(fig, "supp_budget_sweep", FIG)


# ---------------------------------------------------------------- 2. scalability
def scalability():
    qf = sorted(glob.glob(f"{SUPP}/scalability/main_c*_queries.csv"))
    if not qf:
        print("scalability: no runs yet"); return
    q = pd.concat(pd.read_csv(p) for p in qf)
    c = pd.concat(pd.read_csv(p) for p in sorted(glob.glob(f"{SUPP}/scalability/main_c*_compaction.csv")))
    c = c.assign(qtype="compaction", files_per_partition=c.n_files)
    allm = pd.concat([q[["cores", "qtype", "files_per_partition", "seconds"]],
                      c[["cores", "qtype", "files_per_partition", "seconds"]]])
    med = allm.groupby(["qtype", "files_per_partition", "cores"]).seconds.agg(["median", "size"]).reset_index()
    base = med[med.cores == 1].set_index(["qtype", "files_per_partition"])["median"]
    med["speedup_vs_1"] = [base.get((t, f), np.nan) / m for t, f, m in
                           zip(med.qtype, med.files_per_partition, med["median"])]
    med.to_csv(f"{SUPP}/summary_scalability.csv", index=False)

    lo = med.groupby(["qtype", "cores"]).apply(lambda g: g.loc[g.files_per_partition.idxmax(), "median"] /
                                               g.loc[g.files_per_partition.idxmin(), "median"])
    over = lo.rename("small_file_overhead").reset_index()
    over = over[over.qtype != "compaction"]
    over.to_csv(f"{SUPP}/summary_scalability_overhead.csv", index=False)
    print("== scalability: median seconds by cores (speedup vs local[1])")
    print(med.pivot_table(index=["qtype", "files_per_partition"], columns="cores",
                          values=["median", "speedup_vs_1"]).round(3).to_string())
    print("== small-file overhead T(f max)/T(f = 1) by cores")
    print(over.pivot(index="qtype", columns="cores", values="small_file_overhead").round(2).to_string())

    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    styles = {"filter": "#2563eb", "count": "#16a34a", "full_scan": "#dc2626", "compaction": "#7c3aed"}
    for t, col in styles.items():
        for f, ls in zip(sorted(med[med.qtype == t].files_per_partition.unique()), (":", "--", "-")):
            g = med[(med.qtype == t) & (med.files_per_partition == f)].sort_values("cores")
            axes[0].plot(g.cores, g["median"], ls, marker="o", color=col, label=f"{t}, f={f}")
            axes[1].plot(g.cores, g.speedup_vs_1, ls, marker="o", color=col, label=f"{t}, f={f}")
    cores = sorted(med.cores.unique())
    axes[1].plot(cores, cores, color="grey", lw=0.8, label="ideal (linear)")
    for ax in axes:
        ax.set_xscale("log", base=2); ax.set_xticks(cores); ax.set_xticklabels([f"local[{x}]" for x in cores])
        ax.grid(alpha=0.3)
    axes[0].set_yscale("log"); axes[0].set_ylabel("median time, s (log)")
    axes[0].set_title("Time vs Spark local threads (one machine)")
    axes[1].set_ylabel("speedup vs local[1]"); axes[1].set_title("Speedup vs local[1]")
    axes[1].legend(fontsize=6, ncol=2)
    save(fig, "supp_scalability", FIG)

    lq = f"{SUPP}/scalability/large_c4_queries.csv"
    if os.path.exists(lq):
        L = pd.concat([pd.read_csv(lq), pd.read_csv(f"{SUPP}/scalability/large_c4_compaction.csv")
                       .assign(qtype="compaction", files_per_partition=lambda d: d.n_files)])
        lm = L.groupby(["qtype", "files_per_partition"]).seconds.median().rename("large_median").reset_index()
        mm = med[med.cores == 4][["qtype", "files_per_partition", "median"]].rename(columns={"median": "main_median"})
        cmp_ = lm.merge(mm, on=["qtype", "files_per_partition"], how="left")
        cmp_.to_csv(f"{SUPP}/summary_large.csv", index=False)
        st = json.load(open(f"{SUPP}/scalability/large_snapshot_stats.json"))
        print("== larger data (Jan-Jun 2024) at local[4]:", st)
        print(cmp_.round(3).to_string(index=False))


# ---------------------------------------------------------------- drift check
def drift():
    """Cycle-0 queries run before any compaction on identical tables, so their total time per run should not depend on
    the method or budget; differences between run sets measure machine drift between sessions."""
    rows = []
    for root, label in (("results/raw", "main"), (f"{SUPP}/sweep", "sweep"), (f"{SUPP}/ablation", "ablation")):
        for p in glob.glob(f"{root}/*/*/events.csv"):
            ev = pd.read_csv(p, usecols=["scenario", "method", "seed", "cycle", "event", "seconds"])
            if "run_complete" not in set(ev.event):
                continue
            q = ev[(ev.event == "query") & (ev.cycle == 0)]
            rows.append({"set": label, "scenario": ev.scenario.iloc[0], "method": ev.method.iloc[0],
                         "seed": ev.seed.iloc[0], "cycle0_query_s": q.seconds.sum()})
    if not rows:
        return
    d = pd.DataFrame(rows)
    piv = d.groupby(["scenario", "seed", "set"]).cycle0_query_s.mean().unstack("set")
    out = []
    for scen, g in piv.groupby(level="scenario"):
        for s in ("sweep", "ablation"):
            if s in g and g[s].notna().any():
                r = (g[s] / g["main"]).dropna()
                out.append({"scenario": scen, "set": s, "ratio_vs_main_mean": r.mean(), "ratio_ci95": ci95(r), "n_seeds": len(r)})
    out = pd.DataFrame(out)
    out.to_csv(f"{SUPP}/summary_drift.csv", index=False)
    print("== drift: cycle-0 query time relative to the main runs (same seed; 1.0 = no drift)")
    print(out.round(3).to_string(index=False))


# ---------------------------------------------------------------- 3. ablations
def ablation():
    if not glob.glob(f"{SUPP}/ablation/*/*/events.csv"):
        print("ablation: no runs yet"); return
    # same-day control: full ours was rerun into the ablation folder right after the ablations (machine drift,
    # see drift()), so ablations are compared only with runs from the same session
    ev = load_events(f"{SUPP}/ablation/shift", SEEDS)
    runs = run_table(ev).join(post_shift(ev))
    assert "ours" in set(runs.method), "same-day control (ours) missing in results/supp/ablation"
    runs = runs[runs.method.str.startswith("ours") & (runs.budget_frac == cfg["budget"]["fractions_main"][0])]
    runs.to_csv(f"{SUPP}/summary_ablation_runs.csv")
    full = runs[runs.method == "ours"].set_index("seed")
    rows = []
    for m, g in runs.groupby("method"):
        g = g.set_index("seed")
        row = {"method": m, "n": len(g), "J": mci(g.J), "query_s": mci(g.query_s), "compact_s": mci(g.compact_s),
               "post_J": mci(g.post_J), "new_hot_share_%": mci(g.new_hot_share * 100, 0)}
        if m != "ours":
            for k in ("J", "post_J"):
                p = paired(g[k], full[k])
                row[f"{k}_minus_ours"] = f"{p['mean_diff']:+.1f} ± {p['ci95']:.1f} (p={p['p']:.2f})"
        rows.append(row)
    t = pd.DataFrame(rows)
    t.to_csv(f"{SUPP}/summary_ablation.csv", index=False)
    print("== ablations, shifting workload, B = 0.25 (mean ± 95% CI, n = 5; paired vs full ours)")
    print(t.to_string(index=False))


if __name__ == "__main__":
    os.makedirs(FIG, exist_ok=True)
    drift(); sweep(); scalability(); ablation()

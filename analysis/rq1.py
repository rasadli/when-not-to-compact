"""Tasks 4.4 + 4.5: cost-model validation and RQ1 results.

Usage: python -m analysis.rq1
Reads results/microbench/*.csv and results/cost_model.json.
Writes results/figures/rq1_*.png and results/rq1_summary.json, and prints Markdown tables.
"""
import json, os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from analysis.plots import save
from src.cost_model import fit_linear, query_frame, mb_varies, CostModel, QTYPES, MB

MBDIR, FIG = "results/microbench", "results/figures"
COLORS = {"filter": "#2563eb", "count": "#ea580c", "full_scan": "#16a34a", "compact": "#7c3aed"}


def mape(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    return float(np.mean(np.abs(p - y) / y) * 100)


def predict(coef, d):
    a, b, c = coef
    return a + b * d["n_files"].to_numpy(float) + c * d["bytes"].to_numpy(float) / MB


def lofo(d, fcol, use_mb):
    """Leave-one-f-out: refit without each f value and predict it."""
    ys, ps = [], []
    for f in sorted(d[fcol].unique()):
        train, test = d[d[fcol] != f], d[d[fcol] == f]
        coef, _ = fit_linear(train, use_mb=use_mb)
        ys += list(test.seconds)
        ps += list(predict(coef, test))
    return mape(ys, ps)


def main():
    os.makedirs(FIG, exist_ok=True)
    q = pd.read_csv(f"{MBDIR}/query_costs.csv")
    c = pd.read_csv(f"{MBDIR}/compaction_costs.csv")
    multi = pd.read_csv(f"{MBDIR}/count_multi.csv")
    cm_json = json.load(open("results/cost_model.json"))
    cm = CostModel(cm_json)
    out = {}

    # ---- noise check (validate of 4.1): CV across the 5 reps of one setting
    cv_q = q.groupby(["qtype", "partition", "files_per_partition"]).seconds.agg(lambda s: s.std() / s.mean())
    cv_c = c.groupby(["partition", "n_files"]).seconds.agg(lambda s: s.std() / s.mean())
    out["noise"] = {
        "query_cv_median": float(cv_q.median()), "query_cv_max": float(cv_q.max()),
        "query_share_cv_over_15pct": float((cv_q > 0.15).mean()),
        "compact_cv_median": float(cv_c.median()), "compact_cv_max": float(cv_c.max()),
        "compact_share_cv_over_15pct": float((cv_c > 0.15).mean()),
    }

    # ---- Figure 1: query time vs files per partition
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    med = {}
    for qt in QTYPES:
        g = q[q.qtype == qt].groupby("files_per_partition").seconds
        m, lo, hi = g.median(), g.quantile(0.25), g.quantile(0.75)
        med[qt] = m
        ax.errorbar(m.index, m.values, yerr=[m - lo, hi - m], marker="o", capsize=3, color=COLORS[qt],
                    label=qt.replace("_", " "))
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("files per partition (log)"); ax.set_ylabel("query time, s (log)")
    ax.set_title("Query time vs fragmentation (median, IQR)")
    ax.legend(frameon=False); ax.grid(alpha=0.25, which="both")
    fig.text(0.01, 0.005, "Full scans read 60 × f files in total; filter/count read one partition (f files).",
             fontsize=7.5, color="#555")
    save(fig, "rq1_query_time")

    # ---- slowdown ratio T(200)/T(1)
    out["slowdown_200_vs_1"] = {qt: float(med[qt][200] / med[qt][1]) for qt in QTYPES}
    out["median_seconds"] = {qt: {int(k): float(v) for k, v in med[qt].items()} for qt in QTYPES}

    # ---- Figure 2: compaction time vs files and vs MB
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for sc, g in c.groupby("size_class"):
        m = g.groupby("n_files").seconds.median()
        mb = g.bytes.mean() / MB
        axes[0].plot(m.index, m.values, marker="o", label=f"{sc} ({mb:.1f} MB at f=10)")
        axes[1].scatter(g.bytes / MB, g.seconds, s=12, label=sc)
    axes[0].set_xlabel("files before compaction"); axes[0].set_ylabel("compaction time, s")
    axes[0].set_title("Compaction time vs files (median)"); axes[0].legend(frameon=False, fontsize=8)
    axes[1].set_xlabel("partition size before compaction, MB"); axes[1].set_ylabel("compaction time, s")
    axes[1].set_title("Compaction time vs MB (all reps)"); axes[1].legend(frameon=False, fontsize=8)
    for a in axes: a.grid(alpha=0.25)
    save(fig, "rq1_compaction_time")
    out["compact_median_seconds"] = {f"{sc}@{int(n)}": float(v) for (sc, n), v in
                                     c.groupby(["size_class", "n_files"]).seconds.median().items()}

    # ---- 4.4 validation: in-sample and leave-one-f-out MAPE, predicted vs measured
    val, frames = {}, {}
    for qt in QTYPES:
        d = query_frame(q, qt).assign(f=q[q.qtype == qt].files_per_partition.values)
        frames[qt] = d
    frames["compact"] = c[["n_files", "bytes", "seconds"]].assign(f=c.n_files.values)
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.8))
    for ax, (name, d) in zip(axes, frames.items()):
        coef = cm_json[name]
        p = predict(coef, d)
        val[name] = {"r2": cm_json["r2"][name], "used_mb": cm_json["used_mb"][name],
                     "mape_in_sample": mape(d.seconds, p),
                     "mape_lofo": lofo(d, "f", use_mb=cm_json["used_mb"][name]),
                     "coef": coef}
        ax.scatter(d.seconds, p, s=10, color=COLORS[name])
        lim = [0, max(d.seconds.max(), p.max()) * 1.05]
        ax.plot(lim, lim, "k--", lw=1); ax.set_xlim(lim); ax.set_ylim(lim)
        ax.set_title(f"{name}  R²={cm_json['r2'][name]:.2f}  LOFO MAPE={val[name]['mape_lofo']:.0f}%", fontsize=9)
        ax.set_xlabel("measured, s"); ax.set_ylabel("predicted, s"); ax.grid(alpha=0.25)
    save(fig, "rq1_pred_vs_measured")
    out["validation"] = val

    # ---- 4.4: multi-partition counts (not in the fitting data)
    mm = {}
    for k, g in multi.groupby("qtype"):
        p = [cm.query_time("count", r.total_files_read, r.bytes_read) for r in g.itertuples()]
        mm[k] = {"mape": mape(g.seconds, p),
                 "by_f": {int(f): {"measured_median": float(gg.seconds.median()),
                                   "predicted": float(cm.query_time("count", gg.total_files_read.iloc[0],
                                                                    gg.bytes_read.mean()))}
                          for f, gg in g.groupby("files_per_partition")}}
    out["count_multi"] = mm

    # ---- go / no-go
    ratio = min(out["slowdown_200_vs_1"]["filter"], out["slowdown_200_vs_1"]["count"])
    out["go_no_go"] = {"min_filter_count_slowdown": ratio, "threshold": 1.5, "go": bool(ratio >= 1.5)}

    with open("results/rq1_summary.json", "w") as f:
        json.dump(out, f, indent=2)

    # ---- Markdown for docs/results_notes.md
    print("| query type | T(f=1) s | T(f=200) s | slowdown |\n|---|---|---|---|")
    for qt in QTYPES:
        print(f"| {qt} | {med[qt][1]:.3f} | {med[qt][200]:.3f} | {out['slowdown_200_vs_1'][qt]:.2f}× |")
    print("\n| model | a | b (per file) | c (per MB) | R² | MAPE in-sample | MAPE leave-one-f-out |\n|---|---|---|---|---|---|---|")
    for k, v in val.items():
        a, b, cc = v["coef"]
        print(f"| {k} | {a:.4f} | {b:.6f} | {cc:.4f} | {v['r2']:.3f} | {v['mape_in_sample']:.1f}% | {v['mape_lofo']:.1f}% |")
    print("\nmulti-partition count check:", {k: round(v["mape"], 1) for k, v in mm.items()})
    print("noise:", {k: round(v, 3) for k, v in out["noise"].items()})
    print("go/no-go:", out["go_no_go"])


if __name__ == "__main__":
    main()

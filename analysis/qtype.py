"""Secondary (post-hoc) analysis: query time split by query type.

Added after the evaluation runs, from the same event logs; no run or parameter was changed.
It separates the targeted queries (filter + count), which the policy's features (a)-(c) are designed
for, from full scans, which read every partition.

Usage, from the repo root: python -m analysis.qtype [results_root] [config]
Output: results/summary_qtype.json
"""
import json, sys
from pathlib import Path
from scipy import stats
from src.config import load_config
from analysis.aggregate import ci95, load_events, out_dir_for

TARGETED = ("filter", "count")


def analyse(ev):
    q = ev[ev.event == "query"]
    per_run = (q.assign(kind=q.qtype.where(q.qtype == "full_scan", "targeted"))
                .groupby(["scenario", "method", "seed", "kind"]).seconds.sum().unstack("kind").fillna(0.0))
    res = {}
    for scen, g in per_run.groupby(level="scenario"):
        g = g.droplevel("scenario")
        r = {"methods": {}}
        for m, gm in g.groupby(level="method"):
            total = gm.targeted + gm.full_scan
            r["methods"][m] = {"targeted_s": float(gm.targeted.mean()), "targeted_ci95": float(ci95(gm.targeted)),
                               "full_scan_s": float(gm.full_scan.mean()), "full_scan_ci95": float(ci95(gm.full_scan)),
                               "full_scan_share": float((gm.full_scan / total).mean())}
        methods = set(g.index.get_level_values("method"))
        if {"ours", "filecount"} <= methods:
            for kind in ("targeted", "full_scan"):
                a = g.xs("ours", level="method")[kind]
                b = g.xs("filecount", level="method")[kind].reindex(a.index)
                d = a - b
                t = stats.ttest_rel(a, b) if len(d) >= 2 else None
                r[f"ours_minus_filecount_{kind}"] = {
                    "n": int(len(d)), "mean_diff": float(d.mean()), "ci95": float(ci95(d)),
                    "pct": float(100 * d.mean() / b.mean()), "p": float(t.pvalue) if t else None}
        res[scen] = r
    return res


def main(argv):
    root = Path(argv[0]) if argv else Path("results/raw")
    cfg = load_config(argv[1] if len(argv) > 1 else "configs/base.yaml")
    ev = load_events(root, cfg["seeds"]["eval"])
    ev = ev[ev.budget_frac.isin([0.0] + list(cfg["budget"]["fractions_main"]))]
    res = analyse(ev)
    with open(out_dir_for(root) / "summary_qtype.json", "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    main(sys.argv[1:])

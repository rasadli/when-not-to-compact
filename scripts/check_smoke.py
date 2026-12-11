"""Task 6.2: check the smoke runs under results/smoke. Prints PASS/FAIL per check; exit 1 on any failure."""
import json, os, sys
from pathlib import Path
import pandas as pd
import pyarrow.dataset as ds

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results/smoke")
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not ok:
        fails.append(name)


runs = {}
for meta_p in sorted(ROOT.rglob("meta.json")):
    meta = json.load(open(meta_p))
    runs[(meta["scenario"], meta["method"])] = (meta, pd.read_csv(meta_p.parent / "events.csv"))
check("runs found", len(runs) > 0, f"{len(runs)} runs")

for (scen, method), (meta, ev) in runs.items():
    w = meta["config"]["workload"]
    n, qpc = w["n_cycles"], w["queries_per_cycle"]
    tag = f"{scen}/{method}"
    cnt = ev.event.value_counts().to_dict()
    check(f"{tag}: event counts", cnt.get("ingest") == n and cnt.get("query") == n * qpc
          and cnt.get("cycle_end") == n and cnt.get("run_complete") == 1, str(cnt))
    comp = ev[ev.event == "compact"]
    check(f"{tag}: no compaction in final cycle", (comp.cycle != n - 1).all())
    if method == "none":
        check(f"{tag}: none compacts nothing", len(comp) == 0)
    if method == "all":
        n_parts = 60
        check(f"{tag}: all compacts every partition in cycle 0", (comp.cycle == 0).sum() == n_parts,
              f"{(comp.cycle == 0).sum()} compactions")
        check(f"{tag}: every compaction ends in 1 file", (comp.n_files_after == 1).all())
    if meta["budget_s"] is not None:
        B, debt = meta["budget_s"], 0.0
        ends = ev[ev.event == "cycle_end"].set_index("cycle")
        for c in range(n):
            avail = max(0.0, B - debt) if c < n - 1 else None
            spent = ends.seconds[c]
            if avail is not None:
                check(f"{tag}: cycle {c} budget_available logged correctly",
                      abs(ends.budget_available[c] - avail) < 1e-9, f"{ends.budget_available[c]} vs {avail}")
                biggest = comp[comp.cycle == c].seconds.max() if (comp.cycle == c).any() else 0.0
                check(f"{tag}: cycle {c} spent <= available + one compaction",
                      spent <= avail + biggest + 1e-9, f"spent {spent:.2f}, avail {avail:.2f}")
                debt = max(0.0, debt + spent - B)
            check(f"{tag}: cycle {c} debt recomputed matches", abs(ends.debt[c] - debt) < 1e-9)
    if "final_table_rows" in meta:
        base_rows = ds.dataset(meta["config"]["data"]["base"]).count_rows()
        check(f"{tag}: final table rows = base + ingested", meta["final_table_rows"] == base_rows + meta["ingested_rows"],
              f"{meta['final_table_rows']} = {base_rows} + {meta['ingested_rows']}")
    q = ev[ev.event == "query"]
    check(f"{tag}: queries logged files and predictions", q.files_read.notna().all() and q.predicted_seconds.notna().all())

for method in {m for _, m in runs}:
    if ("stable", method) in runs and ("shift", method) in runs:
        a, b = runs[("stable", method)][0]["run_id"], runs[("shift", method)][0]["run_id"]
        check(f"{method}: stable and shift run ids differ", a != b, f"{a} / {b}")

print(f"\n{len(fails)} failed" if fails else "\nALL CHECKS PASSED")
sys.exit(1 if fails else 0)

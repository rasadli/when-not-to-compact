"""Phase 7 analysis on hand-built event logs with known answers (no Spark)."""
import json
import numpy as np
import pandas as pd
import pytest
from src.eventlog import FIELDS
from analysis.aggregate import load_events, load_metas, run_table, method_table, ci95
from analysis import qtype, rq2, rq3

N, SHIFT, SEEDS = 10, 4, [101, 102, 103]
OLD_HOT, NEW_HOT_P, COLD = "2024-02-20", "2024-01-10", "2024-01-30"
CFG = {"workload": {"n_cycles": N, "shift_cycle": SHIFT, "hot_after": ["2024-01-08", "2024-01-21"]},
       "seeds": {"eval": SEEDS}, "budget": {"fractions_main": [0.25], "c_all_per_cycle": 4.0}}


def q_seconds(method, c, seed):
    base = {"none": 2.0, "all": 1.0, "filecount": 1.5}.get(method)
    if method == "ours":
        base = 1.5 if SHIFT <= c < SHIFT + 2 else 1.0
    return base + 0.01 * (seed - 101)                    # tiny per-seed variation


def compactions(method, c):
    if c == N - 1:
        return []
    hot = OLD_HOT if c < SHIFT else NEW_HOT_P
    return {"none": [], "all": [(OLD_HOT, 1.0), (NEW_HOT_P, 1.0)],
            "filecount": [(COLD, 0.5)], "ours": [(hot, 0.5)]}[method]


def write_run(root, scenario, method, seed):
    bf = 0.25 if method in ("filecount", "ours") else 0.0
    rid = f"{scenario}_{method}_b{bf}_s{seed}_cabc123"
    d = root / scenario / rid
    d.mkdir(parents=True)
    rows = []
    base = {"run_id": rid, "scenario": scenario, "method": method, "budget_frac": bf, "seed": seed}
    for c in range(N):
        hot = NEW_HOT_P if (scenario == "shift" and c >= SHIFT) else OLD_HOT
        rows.append({**base, "cycle": c, "event": "ingest", "rows": 100, "seconds": 0.3})
        rows.append({**base, "cycle": c, "event": "query", "qid": 0, "qtype": "filter", "partitions": hot,
                     "seconds": q_seconds(method, c, seed)})
        rows.append({**base, "cycle": c, "event": "query", "qid": 1, "qtype": "full_scan", "partitions": "",
                     "seconds": q_seconds(method, c, seed)})
        spent = 0.0
        for p, s in compactions(method, c):
            rows.append({**base, "cycle": c, "event": "compact", "partitions": p, "seconds": s,
                         "n_files_before": 30, "n_files_after": 1})
            spent += s
        budgeted = bf > 0
        rows.append({**base, "cycle": c, "event": "cycle_end", "seconds": spent,
                     "budget_available": (1.0 if c < N - 1 else None) if budgeted else None,
                     "debt": 0.0 if budgeted else None})
    rows.append({**base, "event": "run_complete"})
    pd.DataFrame(rows, columns=FIELDS).to_csv(d / "events.csv", index=False)
    with open(d / "meta.json", "w") as f:
        json.dump({"run_id": rid, "budget_s": 1.0 if bf else None, "config": CFG, "wall_seconds": 60}, f)


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    r = tmp_path_factory.mktemp("res") / "raw"
    for scen in ("stable", "shift"):
        for m in ("none", "all", "filecount", "ours"):
            for s in SEEDS:
                write_run(r, scen, m, s)
    # an incomplete run and a pilot-seed run must both be ignored
    write_run(r, "stable", "ours", 1)
    ev = pd.read_csv(r / "stable" / "stable_ours_b0.25_s101_cabc123" / "events.csv")
    return r


def test_ci95():
    assert np.isnan(ci95([1.0]))
    assert ci95([1, 2, 3]) == pytest.approx(4.302653 * 1 / np.sqrt(3), rel=1e-5)


def test_aggregate(root):
    ev = load_events(root, SEEDS)
    assert set(ev.seed) == set(SEEDS)
    runs = run_table(ev, load_metas(root))
    assert len(runs) == 24 and (runs.J == runs.query_s + runs.compact_s).all()
    r = runs.loc["stable_all_b0.0_s101_cabc123"]
    assert r.query_s == pytest.approx(20 * 1.0) and r.compact_s == pytest.approx(9 * 2.0) and r.n_compactions == 18
    assert np.isnan(r.n_overshoot) and np.isnan(r.budget_per_cycle_s)
    f = runs.loc["stable_filecount_b0.25_s101_cabc123"]
    assert f.n_overshoot == 0 and f.final_debt_s == 0 and f.budget_per_cycle_s == 1.0
    summ = method_table(runs)
    assert (summ.n == 3).all()


def test_rq2(root, tmp_path):
    runs = run_table(load_events(root, SEEDS), load_metas(root))
    runs.to_csv(root.parent / "summary_runs.csv")
    res = rq2.analyse(root, CFG, SEEDS, "stable", fig_dir=str(tmp_path))
    assert res["n_seeds"] == 3
    # stable: ours 1.0 s/query (except cycles 4-5 where q_seconds gives 1.5), filecount 1.5
    d = res["ours_minus_filecount"]["query_s"]
    assert d["mean_diff"] == pytest.approx(20 * 1.0 + 4 * 0.5 - 20 * 1.5) and d["n"] == 3
    assert res["ours_vs_all_pct"]["compaction_time"] == pytest.approx(100 * 9 * 0.5 / 18)
    assert (tmp_path / "rq2_stable_per_cycle.pdf").exists()


def test_rq3(root, tmp_path):
    out, summ = rq3.analyse(root, SEEDS, fig_dir=str(tmp_path))
    by = out.set_index("method", append=True).groupby(level="method").first()
    # post-shift cost: ours cycles 4..9 -> queries 2*(1.5+1.5+1+1+1+1)=14, compactions cycles 4..8 -> 2.5
    o = out[(out.method == "ours") & (out.seed == 101)].iloc[0]
    assert o.post_query_s == pytest.approx(14.0) and o.post_compact_s == pytest.approx(2.5)
    # time to target: target = 1.1 * compact-all level (2.0 per cycle) = 2.2
    assert o.time_to_target == 2                         # cycles 4,5 at 3.0 s, then <= 2.2
    assert (out[out.method == "all"].time_to_target == 0).all()
    assert out[out.method.isin(["none", "filecount"])].time_to_target.isna().all()
    assert summ.loc["ours", "reached"] == "3/3" and summ.loc["none", "reached"] == "0/3"
    # budget on the new hot set
    assert o.new_hot_share == pytest.approx(1.0)
    assert (out[out.method == "all"].new_hot_share == 0.5).all()
    assert (out[out.method == "filecount"].new_hot_share == 0.0).all()
    # untargeted compaction: filecount only ever compacts a never-queried partition
    fc = out[out.method == "filecount"]
    assert (fc.untargeted_compact_s == fc.compact_s_windowed).all() and (fc.untargeted_compact_s > 0).all()
    assert o.untargeted_compact_s < fc.untargeted_compact_s.iloc[0]
    assert (tmp_path / "rq3_shift_per_cycle.png").exists()


def test_qtype(root):
    res = qtype.analyse(load_events(root, SEEDS))
    # each cycle has one filter (targeted) and one full scan, both taking q_seconds
    o = res["stable"]["methods"]["ours"]
    assert o["targeted_s"] == pytest.approx(10 * 1.0 + 2 * 0.5 + 0.1) and o["full_scan_share"] == pytest.approx(0.5)
    d = res["stable"]["ours_minus_filecount_targeted"]
    assert d["mean_diff"] == pytest.approx(11.0 - 15.0) and d["n"] == 3

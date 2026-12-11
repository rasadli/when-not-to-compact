"""Task 6.3 light tuning: ours with decay in {0.5, 0.7, 0.9} x horizon in {2, 3, 4} on pilot seeds only, choose by J.

Usage: python scripts/tune.py [--summarize]
Each setting gets its own config (configs/tune/) and its own results root (results/pilot_tune/<setting>/).
"""
import itertools, os, subprocess, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from src.config import load_config

DECAYS, HORIZONS = [0.5, 0.7, 0.9], [2, 3, 4]
SCENARIOS = {"stable": "configs/stable.yaml", "shift": "configs/shift.yaml"}


def setting(lam, h):
    return f"l{lam}_h{h}"


def write_configs():
    os.makedirs("configs/tune", exist_ok=True)
    paths = {}
    for lam, h in itertools.product(DECAYS, HORIZONS):
        for scen, parent in SCENARIOS.items():
            p = f"configs/tune/{setting(lam, h)}_{scen}.yaml"
            with open(p, "w") as f:
                f.write(f"extends: {parent}\npolicies:\n  ours: {{decay: {lam}, horizon: {h}, threshold: 1.0}}\n")
            paths[(lam, h, scen)] = p
    return paths


def run_all(paths):
    seeds = [str(s) for s in load_config("configs/base.yaml")["seeds"]["pilot"]]
    for (lam, h, scen), cfg in paths.items():
        print(f"== {setting(lam, h)} {scen}", flush=True)
        subprocess.run([sys.executable, "scripts/run_batch.py", "--config", cfg, "--scenario", scen,
                        "--methods", "ours", "--seeds", *seeds, "--out", f"results/pilot_tune/{setting(lam, h)}"])


def summarize():
    import glob
    import pandas as pd
    rows = []
    for p in glob.glob("results/pilot_tune/*/*/*/events.csv"):
        ev = pd.read_csv(p)
        if "run_complete" not in set(ev.event):
            continue
        q, c = ev[ev.event == "query"].seconds.sum(), ev[ev.event == "compact"].seconds.sum()
        rows.append({"setting": p.replace("\\", "/").split("/")[2], "scenario": ev.scenario[0], "seed": ev.seed[0],
                     "query_s": q, "compact_s": c, "J": q + c})
    df = pd.DataFrame(rows)
    piv = df.pivot_table(index="setting", columns="scenario", values="J", aggfunc="mean")
    piv["mean_J"] = piv.mean(axis=1)
    piv["n_runs"] = df.groupby("setting").size()
    piv = piv.sort_values("mean_J")
    piv.round(1).to_csv("results/pilot_tune/summary.csv")
    print(piv.round(1).to_string())
    return piv


if __name__ == "__main__":
    if "--summarize" not in sys.argv:
        run_all(write_configs())
    summarize()

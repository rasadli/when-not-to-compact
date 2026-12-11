"""Task 6.5: resumable batch runner. Each run is a separate process; finished runs (same config hash) are skipped.

python scripts/run_batch.py --config configs/stable.yaml --scenario stable --methods none all filecount ours \
    --seeds 101 102 103 104 105 [--out results/raw] [--sweep]
"""
import argparse, os, random, shutil, subprocess, sys, time
from pathlib import Path
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from src.config import load_config, config_hash

BUDGETED = {"filecount", "ours", "ours_nodecay", "ours_notype", "ours_noskip"}


def run_folder(out, scenario, method, budget, seed, cfg):
    return Path(out) / scenario / f"{method}_b{budget}_s{seed}_c{config_hash(cfg)}"


def is_complete(folder):
    ev = Path(folder) / "events.csv"
    return ev.exists() and "run_complete" in ev.read_text()


def plan_runs(methods, seeds, budgets):
    runs = []
    for seed in seeds:
        order = list(methods)
        random.Random(seed).shuffle(order)          # method order per seed, so machine drift favours no one
        for m in order:
            for b in (budgets if m in BUDGETED else [0.0]):
                runs.append((m, seed, b))
    return runs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["stable", "shift"])
    ap.add_argument("--methods", nargs="+", required=True)
    ap.add_argument("--seeds", nargs="+", type=int, required=True)
    ap.add_argument("--sweep", action="store_true", help="use budget.fractions_sweep instead of _main")
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="results/raw")
    a = ap.parse_args()
    cfg = load_config(a.config)
    budgets = cfg["budget"]["fractions_sweep" if a.sweep else "fractions_main"]
    runs = plan_runs(a.methods, a.seeds, budgets)
    failed, t_batch = [], time.time()
    for i, (m, seed, b) in enumerate(runs, 1):
        out = run_folder(a.out, a.scenario, m, b, seed, cfg)
        if is_complete(out):
            print(f"[{i}/{len(runs)}] SKIP (complete) {out}", flush=True)
            continue
        if out.exists():
            shutil.rmtree(out)                       # partial run: start clean
        cmd = [sys.executable, os.path.join(ROOT, "scripts", "run_experiment.py"), "--config", a.config,
               "--scenario", a.scenario, "--method", m, "--seed", str(seed),
               "--budget-frac", str(b), "--out", str(out)]
        print(f"[{i}/{len(runs)}] RUN {m} seed={seed} b={b} ({time.time() - t_batch:.0f}s into batch)", flush=True)
        if subprocess.run(cmd).returncode != 0:
            failed.append((m, seed, b))
            print("FAILED", m, seed, b, file=sys.stderr, flush=True)
    print(f"batch done in {time.time() - t_batch:.0f}s; failed: {failed or 'none'}", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

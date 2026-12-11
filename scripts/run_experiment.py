"""Task 6.1: one run in its own Python process (fresh JVM).

python scripts/run_experiment.py --config configs/stable.yaml --scenario stable --method ours --seed 1 \
    --budget-frac 0.25 --out results/pilot/stable/<folder>
"""
import argparse, os, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.config import load_config
from src.simulator import run

ap = argparse.ArgumentParser()
ap.add_argument("--config", required=True)
ap.add_argument("--scenario", required=True, choices=["stable", "shift"])
ap.add_argument("--method", required=True)
ap.add_argument("--seed", type=int, required=True)
ap.add_argument("--budget-frac", type=float, required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--keep-table", action="store_true", help="keep the run's table copy (smoke checks)")
a = ap.parse_args()
m = run(load_config(a.config), a.scenario, a.method, a.seed, a.budget_frac, a.out, keep_table=a.keep_table)
print(f"done {m['run_id']} in {m['wall_seconds']:.0f}s")

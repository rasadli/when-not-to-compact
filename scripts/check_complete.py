"""Task 6.10: completeness check of an experiment root.

python scripts/check_complete.py --config configs/stable.yaml --scenario stable --methods none all filecount ours \
    --seeds 101 102 103 104 105 [--out results/raw] [--sweep]
"""
import argparse, os, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from src.config import load_config
from scripts.run_batch import plan_runs, run_folder, is_complete

ap = argparse.ArgumentParser()
ap.add_argument("--scenario", required=True)
ap.add_argument("--methods", nargs="+", required=True)
ap.add_argument("--seeds", nargs="+", type=int, required=True)
ap.add_argument("--sweep", action="store_true")
ap.add_argument("--config", required=True)
ap.add_argument("--out", default="results/raw")
a = ap.parse_args()
cfg = load_config(a.config)
runs = plan_runs(a.methods, a.seeds, cfg["budget"]["fractions_sweep" if a.sweep else "fractions_main"])
missing = [(m, s, b) for m, s, b in runs if not is_complete(run_folder(a.out, a.scenario, m, b, s, cfg))]
print(f"{a.scenario}: expected {len(runs)}, complete {len(runs) - len(missing)}")
for m, s, b in missing:
    print("  missing:", m, "seed", s, "budget", b)
sys.exit(1 if missing else 0)

"""Overnight chain: wait for scripts/tune.py to finish, freeze the best (decay, horizon) by mean J on the pilot
seeds into configs/base.yaml, then run the 40 core evaluation runs (stable, then shift)."""
import os, re, subprocess, sys, time
import pandas as pd

SUMMARY = "results/pilot_tune/summary.csv"
t0 = time.time()
while not os.path.exists(SUMMARY):
    if time.time() - t0 > 5 * 3600:
        sys.exit("tuning did not finish within 5 hours; not starting the core runs")
    time.sleep(60)
time.sleep(5)

piv = pd.read_csv(SUMMARY, index_col=0)
complete = piv[piv.n_runs == piv.n_runs.max()]
best = complete.mean_J.idxmin()
lam, h = re.match(r"l([\d.]+)_h(\d+)", best).groups()
print(f"tuning: best setting {best} (mean J {complete.mean_J.min():.1f} s)", flush=True)

p = "configs/base.yaml"
s = open(p, encoding="utf-8").read()
old = re.search(r"  ours: \{decay: [\d.]+, horizon: \d+, threshold: [\d.]+\}", s).group(0)
s = s.replace(old, f"  ours: {{decay: {lam}, horizon: {h}, threshold: 1.0}}   # frozen after pilot tuning (6.3)")
open(p, "w", encoding="utf-8").write(s)
with open("docs/results_notes.md", "a", encoding="utf-8") as f:
    f.write("\n## Pilot tuning and config freeze (6.3–6.4)\n\nOurs, decay λ ∈ {0.5, 0.7, 0.9} × horizon H ∈ {2, 3, 4}, "
            "pilot seeds 1–2, both scenarios; chosen by mean J (`results/pilot_tune/summary.csv`):\n\n"
            + "```\n" + piv.round(1).to_string() + "\n```" + f"\n\n**Frozen:** λ = {lam}, H = {h}, θ = 1.0, "
            f"B = 0.25 × C_all = 0.25 × 3.701 s. Frozen at {time.strftime('%Y-%m-%d %H:%M')}; no changes after this.\n")

seeds = ["101", "102", "103", "104", "105"]
for scen in ("stable", "shift"):
    print(f"== core runs: {scen}", flush=True)
    subprocess.run([sys.executable, "scripts/run_batch.py", "--config", f"configs/{scen}.yaml", "--scenario", scen,
                    "--methods", "none", "all", "filecount", "ours", "--seeds", *seeds, "--out", "results/raw"])
for scen in ("stable", "shift"):
    subprocess.run([sys.executable, "scripts/check_complete.py", "--config", f"configs/{scen}.yaml", "--scenario", scen,
                    "--methods", "none", "all", "filecount", "ours", "--seeds", *seeds, "--out", "results/raw"])
print("overnight chain finished", flush=True)

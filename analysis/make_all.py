"""Task 8.6: regenerate every table, figure and the report from results/ with one command.

Usage, from the repo root: python -m analysis.make_all
Steps whose inputs do not exist yet (e.g. no evaluation runs) are skipped with a note.
"""
import os, subprocess, sys

STEPS = [
    ("cost model", [sys.executable, "-m", "src.cost_model"], "results/microbench/compaction_costs.csv"),
    ("RQ1", [sys.executable, "-m", "analysis.rq1"], "results/cost_model.json"),
    ("aggregate", [sys.executable, "-m", "analysis.aggregate"], "results/raw/stable"),
    ("RQ2", [sys.executable, "-m", "analysis.rq2"], "results/summary_runs.csv"),
    ("RQ3", [sys.executable, "-m", "analysis.rq3"], "results/raw/shift"),
    ("query types", [sys.executable, "-m", "analysis.qtype"], "results/raw/stable"),
    ("supplementary", [sys.executable, "-m", "analysis.supplementary"], "results/supp"),
    ("report", [sys.executable, "report/build_report.py"], "report/template.docx"),
]

failed = []
for name, cmd, needs in STEPS:
    if not os.path.exists(needs):
        print(f"-- skip {name}: {needs} not found")
        continue
    print(f"== {name}", flush=True)
    if subprocess.run(cmd, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).returncode != 0:
        failed.append(name)
print("failed:", failed or "none")
sys.exit(1 if failed else 0)

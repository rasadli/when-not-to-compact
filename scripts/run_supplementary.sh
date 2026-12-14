#!/usr/bin/env bash
# Supplementary experiments, run one after another (never in parallel, so timings do not interfere).
# Order: scalability (main table) -> budget sweep -> larger-data microbenchmark -> ablations (optional).
set -u
PY=.venv/Scripts/python.exe
export PYTHONIOENCODING=utf-8
SEEDS="101 102 103 104 105"
echo "== scalability $(date)"
for c in 1 2 4 8; do $PY -m experiments.scalability --cores $c --tag main; done
echo "== budget sweep $(date)"
for s in stable shift; do
  $PY scripts/run_batch.py --config configs/$s.yaml --scenario $s --methods filecount ours --seeds $SEEDS --sweep --out results/supp/sweep
done
for s in stable shift; do
  $PY scripts/check_complete.py --config configs/$s.yaml --scenario $s --methods filecount ours --seeds $SEEDS --sweep --out results/supp/sweep
done
echo "== larger data $(date)"
$PY scripts/build_large_snapshot.py && $PY -m experiments.scalability --cores 4 --source data/large_snapshot --tag large --f-full 1 50
echo "== ablations $(date)"
$PY scripts/run_batch.py --config configs/shift.yaml --scenario shift --methods ours_nodecay ours_notype ours_noskip --seeds $SEEDS --out results/supp/ablation
$PY scripts/check_complete.py --config configs/shift.yaml --scenario shift --methods ours_nodecay ours_notype ours_noskip --seeds $SEEDS --out results/supp/ablation
# same-session control for the ablations (added after a drift check showed this session was slower than the main runs)
$PY scripts/run_batch.py --config configs/shift.yaml --scenario shift --methods ours --seeds $SEEDS --out results/supp/ablation
echo "== all supplementary done $(date)"

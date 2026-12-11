import os
from collections import Counter
import pytest
from src.config import load_config, deep_merge
from src.workload import (date_range, make_schedule, load_or_make_schedule, ingestion_targets, schedule_key)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ALL_DATES = date_range("2024-01-01", "2024-02-29")


@pytest.fixture(scope="module")
def cfg():
    return _cfg("shift")


def _cfg(name):
    cwd = os.getcwd()
    os.chdir(ROOT)          # 'extends' paths are relative to the repo root
    try:
        return load_config(f"configs/{name}.yaml")
    finally:
        os.chdir(cwd)


def test_seed_determinism(cfg):
    a = make_schedule(ALL_DATES, cfg, "shift", 101)
    assert a == make_schedule(ALL_DATES, cfg, "shift", 101)
    assert a != make_schedule(ALL_DATES, cfg, "shift", 102)
    w = cfg["workload"]
    assert len(a) == w["n_cycles"] * w["queries_per_cycle"]


def test_different_config_different_cache_file(cfg, tmp_path):
    small = deep_merge(cfg, {"workload": {"n_cycles": 3, "queries_per_cycle": 4}})
    assert schedule_key(small, ALL_DATES) != schedule_key(cfg, ALL_DATES)
    full = load_or_make_schedule(ALL_DATES, cfg, "shift", 1, str(tmp_path))
    smoke = load_or_make_schedule(ALL_DATES, small, "shift", 1, str(tmp_path))
    assert len(full) == 320 and len(smoke) == 12 and len(os.listdir(tmp_path)) == 2
    assert load_or_make_schedule(ALL_DATES, cfg, "shift", 1, str(tmp_path)) == full   # cached


def test_query_mix(cfg):
    big = deep_merge(cfg, {"workload": {"n_cycles": 250}})          # 5,000 queries
    counts = Counter(q["qtype"] for q in make_schedule(ALL_DATES, big, "stable", 7))
    n = sum(counts.values())
    assert n == 5000
    for qtype, p in cfg["workload"]["mix"].items():
        assert abs(counts[qtype] / n - p) <= 0.03


def _top(sched, cycles, k=5):
    c = Counter(p for q in sched if q["cycle"] in cycles for p in q["partitions"])
    return {p for p, _ in c.most_common(k)}


def test_shift_moves_hot_set(cfg):
    s = cfg["workload"]["shift_cycle"]
    n = cfg["workload"]["n_cycles"]
    shift = make_schedule(ALL_DATES, cfg, "shift", 101)
    stable = make_schedule(ALL_DATES, cfg, "stable", 101)
    before, after = range(0, s), range(s, n)
    assert _top(shift, before).isdisjoint(_top(shift, after))
    assert _top(shift, after) <= set(date_range(*cfg["workload"]["hot_after"]))
    assert _top(stable, before) <= set(date_range(*cfg["workload"]["hot_before"]))
    assert _top(stable, after) <= set(date_range(*cfg["workload"]["hot_before"]))


def test_partitions_exist(cfg):
    snap = os.path.join(ROOT, cfg["data"]["snapshot"])
    if os.path.isdir(snap):
        from src.table_ops import partition_stats
        existing = set(partition_stats(snap).partition)
        assert existing == set(ALL_DATES)
    else:
        existing = set(ALL_DATES)
    for scen in ("stable", "shift"):
        for seed in cfg["seeds"]["pilot"] + cfg["seeds"]["eval"]:
            for q in make_schedule(ALL_DATES, cfg, scen, seed):
                assert set(q["partitions"]) <= existing
                assert (q["qtype"] == "full_scan") == (q["partitions"] == [])
                assert len(set(q["partitions"])) == len(q["partitions"])


def test_ingestion_targets(cfg):
    a = ingestion_targets(ALL_DATES, 3, cfg, 101)
    assert len(a) == 10 and len(set(a)) == 10
    assert a == ingestion_targets(ALL_DATES, 3, cfg, 101)
    assert a[:7] == ALL_DATES[-7:]
    assert set(a) <= set(ALL_DATES)

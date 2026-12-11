"""Task 3.2: seeded workload schedule (stable + shift) and per-cycle ingestion plan.

The whole schedule is generated up front and cached as JSON, so every method with the same
seed and config runs exactly the same queries.
"""
import hashlib, json, os
import numpy as np
import pandas as pd


def date_range(lo, hi):
    """Inclusive list of YYYY-MM-DD strings."""
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(lo, hi, freq="D")]


def make_schedule(all_dates, cfg, scenario, seed):
    w = cfg["workload"]
    rng = np.random.default_rng(seed)
    hot_before = date_range(*w["hot_before"])
    hot_after = date_range(*w["hot_after"])
    missing = sorted(set(hot_before + hot_after) - set(all_dates))
    assert not missing, f"hot-set dates not in the table: {missing[:3]}... (update hot_before/hot_after)"
    # shuffle once so the Zipf rank is not simply date order
    rng.shuffle(hot_before)
    rng.shuffle(hot_after)
    qtypes, probs = list(w["mix"].keys()), list(w["mix"].values())
    shift = w["shift_cycle"] if scenario == "shift" else None
    sched = []
    for c in range(w["n_cycles"]):
        hot = hot_after if (shift is not None and c >= shift) else hot_before
        zipf = np.arange(1, len(hot) + 1) ** (-w["zipf_s"])
        zipf = zipf / zipf.sum()
        for i in range(w["queries_per_cycle"]):
            qtype = str(rng.choice(qtypes, p=probs))
            if qtype == "full_scan":
                parts = []
            else:
                k = 1 if qtype == "filter" else int(rng.integers(1, 4))
                if rng.random() < w["p_background"]:
                    parts = [str(d) for d in rng.choice(all_dates, size=k, replace=False)]
                else:
                    parts = [hot[j] for j in rng.choice(len(hot), size=k, replace=False, p=zipf)]
            sched.append({"cycle": c, "qid": i, "qtype": qtype, "partitions": parts})
    return sched


def schedule_key(cfg, all_dates):
    """Short hash of everything the schedule depends on, so different configs never share a file."""
    blob = json.dumps({"workload": cfg["workload"], "dates": list(all_dates)}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:10]


def load_or_make_schedule(all_dates, cfg, scenario, seed, folder):
    path = os.path.join(folder, f"{scenario}_seed{seed}_{schedule_key(cfg, all_dates)}.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    sched = make_schedule(all_dates, cfg, scenario, seed)
    os.makedirs(folder, exist_ok=True)
    with open(path, "w") as f:
        json.dump(sched, f)
    return sched


def ingestion_targets(all_dates, cycle, cfg, seed):
    """Last `ingest_recent` dates + `ingest_random` seeded older dates (late arrivals)."""
    w = cfg["workload"]
    rng = np.random.default_rng(seed * 1000 + cycle)
    recent = list(all_dates[-w["ingest_recent"]:])
    older = [d for d in all_dates if d not in recent]
    extra = [str(d) for d in rng.choice(older, size=w["ingest_random"], replace=False)]
    return recent + extra

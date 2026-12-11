"""Task 5.6 + 5.7: policy tests with a synthetic stats table and a fixed cost model (no Spark)."""
import math, random
import pandas as pd
import pytest
from src.cost_model import CostModel, MB
from src.policies import make_policy, NoCompaction, CompactAll, FileCountRule, BudgetAwarePolicy
from src.policies.budget_aware import NoDecay, NoType, NoSkip
from src.simulator import available_budget, next_debt, execute_compactions

PARTS = [f"2024-01-{d:02d}" for d in range(1, 11)]
REASONS = {"not_worth_it", "fits_budget", "over_budget"}


def stats(n_files=None):
    n_files = n_files or [30 + i for i in range(len(PARTS))]
    return pd.DataFrame({"partition": PARTS, "n_files": n_files, "bytes": [2 * MB] * len(PARTS)})


def cm(d_filter=0.01, d_count=0.005, d_scan=0.0):
    return CostModel({"filter": [0.1, d_filter, 0.0], "count": [0.1, d_count, 0.0],
                      "full_scan": [2.0, d_scan, 0.0], "compact": [0.3, 0.004, 0.1]})


def q(qtype, *parts):
    return {"qtype": qtype, "partitions": list(parts)}


def cycle(hot=(), n=10, scans=0):
    return [q("filter", p) for p in hot for _ in range(n)] + [q("full_scan")] * scans


def cost_of(model, st, chosen):
    idx = st.set_index("partition")
    return sum(model.compact_cost(idx.n_files[p], idx.bytes[p]) for p in chosen)


class FakeLog:
    def __init__(self):
        self.rows = []

    def write(self, **row):
        self.rows.append(row)


# ---------------------------------------------------------------- baselines
def test_baselines_select_all_or_nothing():
    st = stats()
    assert NoCompaction().select(st, 1e9) == []
    all_ = CompactAll()
    assert all_.select(st, float("inf")) == PARTS and not all_.budgeted
    assert {d["reason"] for d in all_.decisions} == {"unbudgeted"}
    assert CompactAll().select(stats([1] * len(PARTS)), float("inf")) == []


def test_filecount_rule_budget_extremes():
    st = stats([10, 25, 21, 20, 40, 5, 22, 30, 19, 50])
    fc = FileCountRule(cm(), n_threshold=20)
    assert fc.select(st, 0.0) == []
    chosen = fc.select(st, float("inf"))
    assert set(chosen) == set(st[st.n_files > 20].partition)
    assert list(st.set_index("partition").n_files[chosen]) == sorted(st[st.n_files > 20].n_files, reverse=True)


# ---------------------------------------------------------------- budget respected
@pytest.mark.parametrize("budget", [0.0, 0.7, 1.5, 3.0, 100.0])
def test_budget_respected(budget):
    st, model = stats(), cm()
    ours = BudgetAwarePolicy(model)
    for _ in range(5):
        ours.observe(cycle(hot=PARTS, n=5))
    for pol in (FileCountRule(model), ours):
        assert cost_of(model, st, pol.select(st, budget)) <= budget + 1e-12


# ---------------------------------------------------------------- feature checks
def test_cold_partitions_never_chosen_without_scan_benefit():
    st, ours = stats(), BudgetAwarePolicy(cm(d_scan=0.0))
    for _ in range(5):
        ours.observe(cycle(hot=PARTS[:2], scans=5))
    chosen = ours.select(st, 1e9)
    assert set(chosen) == set(PARTS[:2])


def test_cold_partition_may_be_chosen_with_scan_benefit():
    st, ours = stats(), BudgetAwarePolicy(cm(d_scan=0.01))
    for _ in range(5):
        ours.observe(cycle(scans=10))                      # full scans only, no targeted access
    chosen = ours.select(st, 1e9)
    assert chosen and all(d["reason"] == "fits_budget" for d in ours.decisions if d["partition"] in chosen)


def test_one_decision_per_partition_with_files_to_remove():
    n = [1, 1] + [30 + i for i in range(len(PARTS) - 2)]   # two partitions already compact
    st, ours = stats(n), BudgetAwarePolicy(cm())
    for _ in range(3):
        ours.observe(cycle(hot=PARTS[2:6], n=5))
    ours.select(st, 1.5)
    parts = [d["partition"] for d in ours.decisions]
    assert sorted(parts) == sorted(PARTS[2:]) and len(parts) == len(set(parts))
    assert {d["reason"] for d in ours.decisions} <= REASONS
    assert {"not_worth_it", "fits_budget", "over_budget"} == {d["reason"] for d in ours.decisions}


def test_skip_when_nothing_is_worth_it():
    st, ours = stats(), BudgetAwarePolicy(cm(d_filter=1e-6, d_count=1e-6, d_scan=1e-6))
    for _ in range(5):
        ours.observe(cycle(hot=PARTS, n=10, scans=5))
    assert ours.select(st, 1e9) == []
    assert {d["reason"] for d in ours.decisions} == {"not_worth_it"}


def test_recency_old_hot_set_fades():
    st, ours = stats(), BudgetAwarePolicy(cm())
    old, new = PARTS[:3], PARTS[5:8]
    for _ in range(6):
        ours.observe(cycle(hot=old))
    rates, ranks = [], []
    for _ in range(5):
        ours.observe(cycle(hot=new))
        chosen = ours.select(st, 1e9)
        rates.append(ours.rate[(old[0], "filter")])
        ranks.append(chosen.index(old[0]) if old[0] in chosen else len(PARTS))
    assert all(a > b for a, b in zip(rates, rates[1:]))
    assert all(a <= b for a, b in zip(ranks, ranks[1:])) and ranks[-1] > ranks[0]
    assert set(ours.select(st, 1e9)[:3]) == set(new)


def test_full_scans_alone_never_trigger_compaction_when_delta_nonpositive():
    for d_scan in (0.0, -0.001):
        ours = BudgetAwarePolicy(cm(d_scan=d_scan))
        for _ in range(5):
            ours.observe(cycle(scans=20))
        assert ours.select(stats(), 1e9) == []


# ---------------------------------------------------------------- budget accounting
def test_debt_carry_over_worked_example():
    B, debt, avail, debts = 10.0, 0.0, [], []
    for spent in (25, 0, 0):
        avail.append(available_budget(B, debt))
        debt = next_debt(debt, spent, B)
        debts.append(debt)
    assert avail == [10, 0, 5] and debts == [15, 5, 0]


def test_executor_admission_rule():
    rnd = random.Random(0)
    st, model = stats(), cm()
    for budget in (0.0, 0.5, 1.0, 2.5, 5.0):
        actual = {}

        def fake_compact(spark, table, p):
            row = st.set_index("partition").loc[p]
            actual[p] = model.compact_cost(row.n_files, row.bytes) * rnd.uniform(0.5, 2.0)
            return {"seconds": actual[p], "n_before": row.n_files, "n_after": 1, "bytes": row.bytes}

        log = FakeLog()
        spent = execute_compactions(None, None, PARTS, st, budget, model, log, 0, compact_fn=fake_compact)
        assert spent == pytest.approx(sum(actual.values()))
        assert spent <= budget + (max(actual.values()) if actual else 0)
        events = [r["event"] for r in log.rows]
        assert events.count("compact") == len(actual) and len(events) == len(PARTS)
        skipped = [r for r in log.rows if r["event"] == "decision"]
        assert all(r["reason"] == "actual_budget_exhausted" for r in skipped)


def test_executor_unbudgeted_runs_everything():
    st, model, log = stats(), cm(), FakeLog()
    done = execute_compactions(None, None, PARTS, st, math.inf, model, log, 0,
                               compact_fn=lambda s, t, p: {"seconds": 1.0, "n_before": 30, "n_after": 1, "bytes": 1})
    assert done == len(PARTS) and all(r["event"] == "compact" for r in log.rows)


# ---------------------------------------------------------------- 5.7 ablations differ from ours
def test_nodecay_differs():
    st, model = stats(), cm()
    a, b = BudgetAwarePolicy(model), NoDecay(model)
    for c in range(8):
        hot = [PARTS[0]] if c < 5 else [PARTS[1]]
        a.observe(cycle(hot=hot)); b.observe(cycle(hot=hot))
    one = model.compact_cost(st.n_files[1], st.bytes[1]) + 1e-9      # room for exactly one compaction
    assert a.select(st, one) == [PARTS[1]]     # recent hot partition wins
    assert b.select(st, one) == [PARTS[0]]     # cumulative mean still prefers the old one


def test_notype_differs():
    st, model = stats(), cm(d_scan=-0.001)
    a, b = BudgetAwarePolicy(model), NoType(model)
    for _ in range(5):
        a.observe(cycle(scans=20)); b.observe(cycle(scans=20))
    assert a.select(st, 1e9) == [] and len(b.select(st, 1e9)) > 0


def test_noskip_differs():
    st, model = stats(), cm(d_filter=1e-6, d_count=1e-6)
    a, b = BudgetAwarePolicy(model), NoSkip(model)
    for _ in range(5):
        a.observe(cycle(hot=PARTS)); b.observe(cycle(hot=PARTS))
    budget = 2.0
    assert a.select(st, budget) == []
    chosen = b.select(st, budget)
    assert chosen and cost_of(model, st, chosen) <= budget


def test_make_policy_names():
    cfg = {"policies": {"filecount": {"n_threshold": 20}, "ours": {"decay": 0.7, "horizon": 3, "threshold": 1.0}}}
    for name in ("none", "all", "filecount", "ours", "ours_nodecay", "ours_notype", "ours_noskip"):
        assert make_policy(name, cfg, cm()).name == name
    with pytest.raises(ValueError):
        make_policy("nope", cfg, cm())

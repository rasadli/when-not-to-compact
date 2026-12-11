"""Task 5.4 (+ ablations 5.7): our budget-aware, workload-adaptive policy.

The three features the report points to are marked (a), (b), (c).
"""
from collections import Counter
from src.policies.base import Policy, fill_budget, decision
from src.table_ops import target_files

ACCESS_TYPES = ("filter", "count")


def count_accesses(cycle_queries):
    counts = Counter()
    for q in cycle_queries:
        if q["qtype"] == "full_scan":
            counts[("*", "full_scan")] += 1
        else:
            for p in q["partitions"]:
                counts[(p, q["qtype"])] += 1
    return counts


class BudgetAwarePolicy(Policy):
    name = "ours"
    skip = True                              # (c) on; ours_noskip turns it off

    def __init__(self, cm, decay=0.7, horizon=3, threshold=1.0):
        self.cm, self.decay, self.h, self.theta = cm, decay, horizon, threshold
        self.rate = {}                       # (partition | "*", qtype) -> queries per cycle

    def observe(self, cycle_queries):
        counts = count_accesses(cycle_queries)
        for key in set(self.rate) | set(counts):                          # (a) recency
            self.rate[key] = self.decay * self.rate.get(key, 0.0) + (1 - self.decay) * counts[key]

    def gain(self, partition, removed):
        """Expected seconds saved per cycle if `removed` files disappear from this partition."""
        g = self.rate.get(("*", "full_scan"), 0.0) * self.cm.delta("full_scan", removed)   # (b) per type
        for t in ACCESS_TYPES:
            g += self.rate.get((partition, t), 0.0) * self.cm.delta(t, removed)
        return g

    def select(self, stats, budget_s):
        self.decisions = []
        ranked = []
        for r in stats.itertuples(index=False):
            removed = r.n_files - target_files(r.bytes)
            if removed <= 0:
                continue
            benefit = self.h * self.gain(r.partition, removed)
            cost = self.cm.compact_cost(r.n_files, r.bytes)
            if self.skip and benefit <= self.theta * cost:                   # (c) skip
                self.decisions.append(decision(r.partition, "skipped", "not_worth_it", cost, benefit))
                continue
            ranked.append((benefit / cost, r.partition, cost, benefit))
        ranked.sort(key=lambda x: (-x[0], x[1]))
        return fill_budget(ranked, budget_s, self.decisions)


# ---------------------------------------------------------------- 5.7 ablations (one feature removed each)
class NoDecay(BudgetAwarePolicy):
    """(a) removed: rate = cumulative mean of counts since the start."""
    name = "ours_nodecay"

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.total, self.n = Counter(), 0

    def observe(self, cycle_queries):
        self.n += 1
        self.total.update(count_accesses(cycle_queries))
        self.rate = {k: v / self.n for k, v in self.total.items()}


class NoType(BudgetAwarePolicy):
    """(b) removed: one pooled per-file saving (mean of filter and count) for every access, full scans included."""
    name = "ours_notype"

    def gain(self, partition, removed):
        pooled = sum(self.cm.delta(t, removed) for t in ACCESS_TYPES) / len(ACCESS_TYPES)
        accesses = self.rate.get(("*", "full_scan"), 0.0) + sum(
            self.rate.get((partition, t), 0.0) for t in ACCESS_TYPES)
        return accesses * pooled


class NoSkip(BudgetAwarePolicy):
    """(c) removed: never skip; fill the budget by benefit/cost ranking anyway."""
    name = "ours_noskip"
    skip = False

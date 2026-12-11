"""Tasks 5.2 + 5.3: the three baselines."""
from src.policies.base import Policy, fill_budget, decision
from src.table_ops import target_files


class NoCompaction(Policy):
    name = "none"
    budgeted = False        # never spends, so it gets no budget B (and needs no c_all_per_cycle)

    def select(self, stats, budget_s):
        self.decisions = []
        return []


class CompactAll(Policy):
    """Unbudgeted reference: compact every partition that has more files than its target."""
    name = "all"
    budgeted = False

    def select(self, stats, budget_s):
        chosen = [r.partition for r in stats.itertuples(index=False)
                  if r.n_files > target_files(r.bytes)]
        self.decisions = [decision(p, "selected", "unbudgeted") for p in chosen]
        return chosen


class FileCountRule(Policy):
    """Budgeted rule: partitions with more than N files, most files first."""
    name = "filecount"

    def __init__(self, cm, n_threshold=20):
        self.cm, self.n = cm, n_threshold

    def select(self, stats, budget_s):
        self.decisions = []
        cand = stats[stats.n_files > self.n].sort_values(["n_files", "partition"],
                                                         ascending=[False, True])
        ranked = [(r.n_files, r.partition, self.cm.compact_cost(r.n_files, r.bytes), None)
                  for r in cand.itertuples(index=False)]
        return fill_budget(ranked, budget_s, self.decisions)

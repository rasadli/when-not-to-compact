"""Task 5.1: policy interface and the shared budget filler (frozen interface).

observe(cycle_queries): called once per cycle with that cycle's queries (schedule dicts), after they ran.
select(stats, budget_s) -> list[partition]: stats = partition_stats() DataFrame (partition, n_files, bytes).
Every select() resets self.decisions and leaves one decision dict per partition it considered.
"""


class Policy:
    budgeted = True
    name = "base"
    decisions = []          # select() replaces this with one dict per partition considered

    def observe(self, cycle_queries):
        pass

    def select(self, stats, budget_s):
        raise NotImplementedError


def decision(partition, verdict, reason, cost=None, benefit=None):
    return {"partition": partition, "decision": verdict, "reason": reason,
            "cost": cost, "benefit": benefit}


def fill_budget(ranked, budget_s, decisions):
    """ranked: (score, partition, predicted_cost, benefit) in the desired order.
    Greedy: take an item if its predicted cost still fits; record every verdict.
    Both budgeted methods use this same function; only their ranking differs."""
    chosen, spent = [], 0.0
    for _, part, cost, benefit in ranked:
        if spent + cost <= budget_s:
            chosen.append(part)
            spent += cost
            decisions.append(decision(part, "selected", "fits_budget", cost, benefit))
        else:
            decisions.append(decision(part, "skipped", "over_budget", cost, benefit))
    return chosen

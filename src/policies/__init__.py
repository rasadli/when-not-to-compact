from src.policies.baselines import NoCompaction, CompactAll, FileCountRule
from src.policies.budget_aware import BudgetAwarePolicy, NoDecay, NoType, NoSkip

METHODS = ("none", "all", "filecount", "ours")
ABLATIONS = {"ours_nodecay": NoDecay, "ours_notype": NoType, "ours_noskip": NoSkip}


def make_policy(name, cfg, cm):
    p = cfg["policies"]
    if name == "none":
        return NoCompaction()
    if name == "all":
        return CompactAll()
    if name == "filecount":
        return FileCountRule(cm, n_threshold=p["filecount"]["n_threshold"])
    if name == "ours":
        return BudgetAwarePolicy(cm, **p["ours"])
    if name in ABLATIONS:
        return ABLATIONS[name](cm, **p["ours"])
    raise ValueError(f"unknown method {name}")

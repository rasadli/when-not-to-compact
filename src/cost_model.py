"""Task 4.3: linear cost model fitted on the microbenchmarks.

T = a + b * n_files + c * MB, per query type and for compaction.
Usage: python -m src.cost_model [configs/base.yaml]   -> writes cfg["cost_model"] (results/cost_model.json)
"""
import json, sys
import numpy as np
import pandas as pd

MB = 1024 * 1024
QTYPES = ("filter", "count", "full_scan")
MB_SPREAD_MIN = 0.10   # drop the MB feature if its coefficient of variation at fixed n_files is below this


def fit_linear(df, use_mb=True):
    cols = [np.ones(len(df)), df["n_files"].to_numpy(float)]
    if use_mb:
        cols.append(df["bytes"].to_numpy(float) / MB)
    X = np.column_stack(cols)
    y = df["seconds"].to_numpy(float)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ coef
    r2 = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    coef = list(coef) + ([] if use_mb else [0.0])
    return [float(c) for c in coef], float(r2)


def mb_varies(df):
    """True if MB varies independently of n_files (i.e. within groups of equal n_files)."""
    groups = df.groupby("n_files")["bytes"]
    cv = groups.agg(lambda s: s.std(ddof=0) / s.mean())[groups.size() > 1]
    return bool(len(cv) and cv.mean() >= MB_SPREAD_MIN)


def query_frame(qdf, qtype):
    return (qdf[qdf.qtype == qtype]
            .rename(columns={"total_files_read": "n_files", "bytes_read": "bytes"})
            [["n_files", "bytes", "seconds"]])


def fit_all(query_csv, compaction_csv):
    qdf, cdf = pd.read_csv(query_csv), pd.read_csv(compaction_csv)
    out, r2, used_mb = {}, {}, {}
    for qt in QTYPES:
        d = query_frame(qdf, qt)
        used_mb[qt] = mb_varies(d)
        out[qt], r2[qt] = fit_linear(d, use_mb=used_mb[qt])
    d = cdf[["n_files", "bytes", "seconds"]]
    used_mb["compact"] = mb_varies(d)
    out["compact"], r2["compact"] = fit_linear(d, use_mb=used_mb["compact"])
    out["r2"], out["used_mb"] = r2, used_mb
    return out


class CostModel:
    def __init__(self, coefs):
        self.c = coefs

    @classmethod
    def load(cls, path):
        with open(path) as f:
            return cls(json.load(f))

    def query_time(self, qtype, n_files, nbytes):
        a, b, c = self.c[qtype]
        return a + b * n_files + c * nbytes / MB

    def delta(self, qtype, files_removed):
        """Predicted seconds saved per query of this type; may be <= 0 (feature (b) relies on that)."""
        return self.c[qtype][1] * files_removed

    def compact_cost(self, n_files, nbytes):
        a, b, c = self.c["compact"]
        return max(0.05, a + b * n_files + c * nbytes / MB)


if __name__ == "__main__":
    from src.config import load_config
    cfg = load_config(sys.argv[1] if len(sys.argv) > 1 else "configs/base.yaml")
    model = fit_all("results/microbench/query_costs.csv", "results/microbench/compaction_costs.csv")
    with open(cfg["cost_model"], "w") as f:
        json.dump(model, f, indent=2)
    print(json.dumps(model, indent=2))

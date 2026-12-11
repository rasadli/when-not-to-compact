import json
import numpy as np
import pandas as pd
import pytest
from src.cost_model import fit_linear, mb_varies, CostModel, MB


def synthetic(a, b, c, n=200, seed=0, vary_mb=True):
    rng = np.random.default_rng(seed)
    n_files = rng.choice([1, 10, 50, 100, 200, 400], n)
    mb = rng.uniform(1, 3, n) if vary_mb else np.full(n, 2.0)
    secs = a + b * n_files + c * mb + rng.normal(0, 1e-4, n)
    return pd.DataFrame({"n_files": n_files, "bytes": mb * MB, "seconds": secs})


def test_fit_recovers_coefficients():
    coef, r2 = fit_linear(synthetic(0.2, 0.003, 0.05))
    assert coef == pytest.approx([0.2, 0.003, 0.05], abs=1e-3) and r2 > 0.999


def test_fit_without_mb_pads_zero():
    coef, _ = fit_linear(synthetic(0.2, 0.003, 0.0, vary_mb=False), use_mb=False)
    assert len(coef) == 3 and coef[2] == 0.0 and coef[1] == pytest.approx(0.003, abs=1e-4)


def test_mb_varies():
    assert mb_varies(synthetic(0, 0, 0, vary_mb=True))
    assert not mb_varies(synthetic(0, 0, 0, vary_mb=False))


def test_cost_model_methods(tmp_path):
    coefs = {"filter": [0.1, 0.002, 0.0], "count": [0.1, 0.001, 0.0], "full_scan": [2.0, -0.0001, 0.0],
             "compact": [0.3, 0.004, 0.1]}
    p = tmp_path / "cm.json"
    p.write_text(json.dumps(coefs))
    cm = CostModel.load(str(p))
    assert cm.query_time("filter", 50, 2 * MB) == pytest.approx(0.2)
    assert cm.delta("filter", 35) == pytest.approx(0.07)
    assert cm.delta("full_scan", 35) < 0                      # compaction can make full scans no faster
    assert cm.compact_cost(36, 2 * MB) == pytest.approx(0.3 + 0.144 + 0.2)
    assert CostModel({"compact": [-1, 0, 0]}).compact_cost(1, 0) == 0.05   # floor

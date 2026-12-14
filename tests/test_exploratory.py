"""0.4.0 tests: forecast variants, memory, dips. TEST FIXTURE DATA — every series is synthetic."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from elg import dips, forecast, information as I, protocol, variants
from tests.test_analysis import synthetic


@pytest.fixture(scope="module")
def pp():
    return protocol.load()


@pytest.fixture(scope="module")
def xp():
    return protocol.load(which="exploratory")


def test_defaults_reproduce_primary(pp):
    units, nights = synthetic(seed=4)
    a = forecast.run(units, pp)
    q = copy.deepcopy(pp)
    q["data"].update(ir_band="W2", optical_lag_days=0)
    q["design"]["train_window_units"] = None
    b = forecast.run(units, q)
    assert a["delta"] == b["delta"] and a["forecasts"] == b["forecasts"]


def test_lag_shifts_window_into_the_past(pp):
    n = pd.DataFrame({"band": "r", "oid": "a", "night": np.arange(100), "t": np.arange(100.0),
                      "flux": np.r_[np.full(60, 1.0), np.full(40, 2.0)], "flux_err": 0.01, "n_exp": 1})
    d0 = dict(pp["data"], optical_window_days=10, optical_min_reference_nights=5)
    x0, _, _ = forecast.optical_feature(n, 100.0, d0)
    x1, _, _ = forecast.optical_feature(n, 100.0, dict(d0, optical_lag_days=50))
    assert x0 > 0.5 and abs(x1) < 1e-9       # the lagged window sees only the earlier, flat part


def test_train_window_limits_history(pp):
    units, _ = synthetic(seed=6, n_units=16)
    q = copy.deepcopy(pp)
    q["design"]["train_window_units"] = 4
    r = forecast.run(units, q)
    assert r["status"] == "computed" and all(len(f["train_units"]) <= 4 for f in r["forecasts"])


def test_variant_grid(xp, pp):
    vl = variants.variant_list(xp, pp)
    g = xp["variants"]["grid"]
    assert len(vl) == len(g["ir_band"]) * len(g["optical_band"]) * len(g["optical_lag_days"]) * len(g["optical_window_days"]) + 1
    assert sum(v["is_primary"] for v in vl) == 1 and len({v["key"] for v in vl}) == len(vl)


def nightly(seed, dips_at=()):
    rng = np.random.default_rng(seed)
    t = np.sort(np.concatenate([58300 + 365.25 * k + np.cumsum(rng.integers(1, 4, 90)) for k in range(4)])).astype(float)
    y = rng.normal(0, 0.01, len(t))
    for t0 in dips_at:                                   # sudden drop, slow recovery
        dt = t - t0
        y[(dt >= 0)] -= 0.08 * np.exp(-dt[dt >= 0] / 15)
    return pd.DataFrame({"t": t, "y": y, "e": 0.01, "season": ((t - 58300) // 365.25).astype(int)})


def test_dips_found_and_assessed(xp):
    c = xp["dips"]
    s = nightly(1, dips_at=(58420.0, 59180.0))
    evs, _, sig = dips.events(s, c)
    assert len(evs) == 2 and all(e["fast_fall"] for e in evs if e["fast_fall"] is not None)
    assert dips.events(nightly(2), c)[0] == []


def test_km_and_binomial():
    assert dips.km_median([1, 2, 3, 4], [False] * 4) == 2
    assert dips.km_median([5, 6], [True, True]) is None
    assert abs(dips.binom_sf(0, 5, 0.3) - 1.0) < 1e-12 and abs(dips.binom_sf(5, 5, 0.5) - 1 / 32) < 1e-12


def test_exploratory_protocol_separate(xp):
    assert xp["kind"] == "exploratory"
    shas = {protocol.sha_of(protocol.current_text(w)) for w in ("primary", "secondary", "exploratory")}
    assert len(shas) == 3

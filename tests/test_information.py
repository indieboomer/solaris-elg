"""0.3.0 tests: information layer (secondary protocol). TEST FIXTURE DATA — every series is synthetic."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from elg import information as I, protocol


@pytest.fixture(scope="module")
def p():
    return protocol.load(which="secondary")


def sampling(seed=3, seasons=6, per=70):
    """Irregular ZTF-like nights: seasons of ~240 d, 1-6 d spacing."""
    rng = np.random.default_rng(seed)
    t, s = [], []
    for k in range(seasons):
        x = 58300 + 365.25 * k + np.cumsum(rng.integers(1, 7, per))
        t += list(x)
        s += [2018 + k] * per
    return pd.DataFrame({"t": np.array(t, float), "y": 0.0, "e": 0.01, "season": s})


def test_secondary_protocol_is_separate(p):
    assert p["kind"] == "exploratory" and p["inference"]["fdr"] == "bh"
    assert protocol.sha_of(protocol.current_text("secondary")) != protocol.sha_of(protocol.current_text("primary"))
    r = protocol.freeze("secondary")
    sha, _, kind = protocol.active("secondary")
    assert sha == r["sha"] and kind == "exploratory"
    assert protocol.state("primary").get("confirmatory_sha") != sha     # never touches the primary record


def test_estimators_basic():
    rng = np.random.default_rng(0)
    x = rng.normal(size=4000)
    assert abs(I.permutation_entropy([x], 3) - 1.0) < 0.01               # i.i.d. -> maximal
    assert I.permutation_entropy([np.arange(200.0)], 3) == 0.0            # monotone -> one pattern
    s = I.symbolize([x], 3)[0]
    assert 0.9 < I.lempel_ziv([s], 3, 32) < 1.1                            # i.i.d. uniform symbols
    assert I._lz76([0] * 50) <= 3
    saw = np.tile(np.r_[np.linspace(0, 1, 9), 0.0], 60)                   # slow rise, sudden drop
    assert I.ordinal_irreversibility([saw], 3) > 0.1
    assert I.ordinal_irreversibility([np.sin(np.arange(600) / 5.0)], 3) < 0.02


def test_lag_pairs_respect_physical_lag():
    t = np.array([0.0, 1, 2, 3, 10, 11, 30])
    i, j = I.lag_pairs(t, 10.0, 0.2)
    d = t[j] - t[i]
    assert len(d) and np.all(np.abs(d - 10) <= 2.0) and np.all(j > i)


def test_ou_fit_recovers_timescale(p):
    s = sampling()
    rng = np.random.default_rng(5)
    fit = {"mu": 0.0, "sd": 0.05, "tau": 40.0}
    x = I.null_series(s, fit, rng)
    f = I.ou_fit(x["t"].to_numpy(), x["y"].to_numpy(), x["e"].to_numpy())
    assert 15 < f["tau"] < 120 and 0.03 < f["sd"] < 0.08


def test_kalman_white_noise_limit():
    t = np.arange(50.0) * 100
    y = np.random.default_rng(1).normal(size=50)
    lp = I.ou_logpred(t, y, np.full(50, 1e-6), 0.0, 1.0, 1.0)            # tau << spacing -> independent
    ref = -0.5 * (np.log(2 * np.pi) + y ** 2)
    assert np.allclose(lp, ref, atol=1e-6)


def test_dips_detected_against_matched_null(p):
    """Asymmetric dips make increment skewness negative; the matched OU null does not."""
    s = sampling(per=90)
    fit = {"mu": 0.0, "sd": 0.03, "tau": 30.0}
    dips = [I.asymmetry_at_lag(*(lambda x: (x["t"].to_numpy(), x["y"].to_numpy()))(I.inject(s, "asymmetric_dips", fit, p, np.random.default_rng(k))),
                               3, 0.2, 60) for k in range(25)]
    nulls = [I.asymmetry_at_lag(*(lambda x: (x["t"].to_numpy(), x["y"].to_numpy()))(I.null_series(s, fit, np.random.default_rng(100 + k))),
                                3, 0.2, 60) for k in range(25)]
    assert np.median(dips) < np.quantile(nulls, 0.1)


def test_psf_screen_lists_exclusions(p):
    z = pd.DataFrame({"band": ["r", "r"], "night": [1, 2], "t": [1.0, 2.0], "mag": [13.5, 15.2],
                      "chi": [0.7, 10.9], "sharp": [0.0, 0.88]})
    kept, ex = I.psf_screen(z, p)
    assert len(kept) == 1 and len(ex) == 1 and ex[0]["night"] == 2


def test_admissibility_is_reported(p):
    s = sampling().assign(y=lambda d: np.random.default_rng(2).normal(0, 0.02, len(d)))
    segs, info = I.binned_segments(s, p)
    assert "admissible" in info and (info["admissible"] or info["reason"])
    m = I.series_metrics(s, p)
    if not m["_segments"]["admissible"]:
        assert math.isnan(m["permutation_entropy"])


def test_evaluate_marks_unrecoverable_metric_na(p):
    rows = [{"kind": "null", "x": v} for v in np.random.default_rng(0).normal(size=100)] + \
           [{"kind": k, "x": v} for k in p["simulation"]["recovery"]["signals"] for v in np.random.default_rng(1).normal(size=60)]
    ev = I.evaluate({"x": 0.1}, rows, p)
    assert ev["x"]["status"] == "N/A" and ev["x"]["p"] is None and "recover" in ev["x"]["reason"]


def test_bh():
    q = I.bh({"a": 0.01, "b": 0.04, "c": 0.03, "d": float("nan")})
    assert set(q) == {"a", "b", "c"} and abs(q["a"] - 0.03) < 1e-12 and abs(q["b"] - 0.04) < 1e-12

"""0.2.0 tests: protocol order, forecasts without leakage, simulations, Holm.
TEST FIXTURE DATA — every series here is synthetic."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from elg import analysis, forecast, protocol, simulate


@pytest.fixture(scope="module")
def p():
    return protocol.load()


def synthetic(seed=1, n_units=14):
    rng = np.random.default_rng(seed)
    tu = np.array([58300 + 182.6 * k + rng.uniform(0, 2) for k in range(n_units)])
    units = pd.DataFrame({"unit": range(n_units), "t_start": tu - 0.5, "t_end": tu + 0.5, "t": tu, "n_exp": 12,
                          "n_visits": 1, "season": (2018 + (tu - 58300) // 365).astype(int),
                          "y": 17 + rng.normal(0, 0.1, n_units), "err": 0.07, "x": np.nan, "x_nights": 0,
                          "x_ref_nights": 0})
    tn = np.arange(58150, 61000, 3.0)
    nights = pd.DataFrame({"band": "r", "oid": "a", "night": tn.astype(int), "t": tn,
                           "flux": 18 + rng.normal(0, 0.4, len(tn)), "flux_err": 0.2, "n_exp": 2})
    feats = [forecast.optical_feature(nights, t, protocol.load()["data"]) for t in units["t_start"]]
    units["x"] = [a for a, _, _ in feats]
    units["x_nights"] = [b for _, b, _ in feats]
    return units, nights


def test_protocol_yaml_is_complete(p):
    for k in ("data", "design", "models", "result", "simulation", "controls", "inference"):
        assert k in p
    assert p["simulation"]["m_quick"] == 99 and p["controls"]["n"]["quick"] == 50
    assert p["data"]["band_substitution_in_primary_test"] is False


def test_order_freeze_before_forecast(p):
    # in a fresh data volume nothing is frozen: forecasts refuse to run
    st = protocol.state()
    if not st["frozen"]:
        with pytest.raises(RuntimeError):
            protocol.active()
    r = protocol.freeze()
    sha, _, kind = protocol.active()
    assert sha == r["sha"] and kind == "confirmatory"
    assert (protocol.root() / f"{sha}.yaml").read_text(encoding="utf-8") == protocol.current_text()


def test_optical_feature_uses_only_past_nights(p):
    _, nights = synthetic()
    t0 = 59000.0
    a = forecast.optical_feature(nights, t0, p["data"])
    later = nights.copy()
    later.loc[later["t"] >= t0, "flux"] *= 5      # change everything from the unit start on
    assert forecast.optical_feature(later, t0, p["data"]) == a
    assert a[1] >= p["data"]["optical_min_nights"]


def test_units_merge_passes(p):
    # two visits 5 d apart are one pass; a visit 40 d later is a new unit
    t = np.array([0, 0.3, 5.0, 5.2, 45.0, 45.2]) + 59000
    w = pd.DataFrame({"t": t, "instrument": "NEOWISE", "season": 2020, "w2_flux": 17.0, "w2_flux_err": 0.3})
    u = forecast.units_from_tables(w, pd.DataFrame(columns=["band", "oid", "night", "t", "flux", "flux_err"]), p)
    assert list(u["n_visits"]) == [2, 1] and list(u["n_exp"]) == [4, 2]


def test_forecast_and_leakage(p):
    units, _ = synthetic()
    r = forecast.run(units, p)
    assert r["status"] == "computed" and r["n_test"] == len(units) - p["design"]["min_train_units"]
    assert all(f["n_train"] == f["train_units"][-1] + 1 for f in r["forecasts"])
    assert np.isfinite(r["delta"])
    lk = analysis.leakage_check(units, p)
    assert lk["status"] == "passed" and lk["n_units_checked"] > 0


def test_insufficient_data(p):
    units, _ = synthetic()
    units["x"] = np.nan
    assert forecast.run(units, p)["status"] == "insufficient data"


def test_positive_control_beats_red_noise(p):
    units, nights = synthetic()
    m = simulate.marginals(units, nights)
    pos = [simulate.one((units, nights, "positive", p, m, s, 0.9, 0.0))["delta"] for s in range(12)]
    null = [simulate.one((units, nights, "red_noise", p, m, s, 0.0, 0.0))["delta"] for s in range(12)]
    assert np.mean(pos) > np.mean(null)
    s = simulate.summarise([{"scenario": "red_noise", "f": 0, "lag": 0, "seed": i, "delta": d, "status": "computed"}
                            for i, d in enumerate(null)] +
                           [{"scenario": "positive", "f": 0.5, "lag": 0, "seed": i, "delta": d, "status": "computed"}
                            for i, d in enumerate(pos)], p)
    assert s["synthetic"] is True and s["threshold"] is not None


def test_every_scenario_runs(p):
    units, nights = synthetic()
    m = simulate.marginals(units, nights)
    for sc, f, lag in simulate.configs(p):
        r = simulate.one((units, nights, sc, p, m, 3, f, lag))
        assert r["status"] == "computed" and np.isfinite(r["delta"]), sc


def test_holm():
    adj = analysis.holm({"a": 0.01, "b": 0.04, "c": 1.0})
    assert adj["a"] == pytest.approx(0.03) and adj["b"] == pytest.approx(0.08) and adj["c"] == 1.0


def test_tap_upload_multipart():
    from elg import archive
    body, ctype = archive._multipart({"QUERY": "SELECT 1", "UPLOAD": "elgpos,param:elgpos", "__files__": {"elgpos": "<VOTABLE/>"}})
    b = ctype.split("boundary=")[1]
    assert body.count(f"--{b}".encode()) == 4 and b'filename="elgpos.xml"' in body and b"<VOTABLE/>" in body
    assert archive._multipart({"QUERY": "x", "__files__": {"a": "1"}}) == archive._multipart({"QUERY": "x", "__files__": {"a": "1"}})

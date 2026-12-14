"""0.5.0 tests: controls v2 protocol and selection. TEST FIXTURE DATA where values are made up."""
from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from elg import config, controls_v2 as V, protocol


def test_forecast_sections_identical_to_primary():
    a = yaml.safe_load(protocol.current_text("primary"))
    b = yaml.safe_load(protocol.current_text("controls_v2"))
    for k in ("data", "design", "models", "result", "simulation", "inference", "decisions_before_unblinding"):
        assert a[k] == b[k], k
    assert b["controls"]["version"] == 2 and b["controls"]["selection"] == "variability_first"
    assert protocol.sha_of(protocol.current_text("controls_v2")) != protocol.sha_of(protocol.current_text("primary"))


def test_tiles_cover_region_deterministically():
    b = yaml.safe_load(protocol.current_text("controls_v2"))["controls"]["sky"]
    r = b["tile_radius_deg"]
    t1, t2 = V.tiles(b["standard"], r), V.tiles(b["standard"], r)
    assert t1 == t2 and 100 < len(t1) < 400
    s = V._unit(*V.region_samples(b["standard"], step=3.0).T)
    c = V._unit(*np.array(t1).T)
    ang = np.degrees(np.arccos(np.clip(s @ c.T, -1, 1))).min(axis=1)
    assert ang.max() <= r
    assert len(V.tiles(b["extended"], r)) >= len(t1)


def test_balance_required_features():
    rng = np.random.default_rng(1)
    kept = pd.DataFrame({"variability_index": rng.uniform(0.06, 0.11, 40), "opt_amp_train": rng.uniform(0.05, 0.12, 40),
                         "w2_snr": rng.uniform(20, 60, 40), "g": rng.uniform(12, 15, 40), "bp_rp": 1.9, "parallax": 8.0,
                         "abs_b": 50.0, "ecl_lat": 20.0, "n_test": 5})
    tf = {"variability_index": 0.081, "opt_amp_train": 0.08, "w2_snr": 40, "g": 20.0, "bp_rp": 1.86, "parallax": 9.5,
          "abs_b": 66.0, "ecl_lat": 26.0, "n_test": 5}
    bal = {b["feature"]: b for b in V.balance(tf, kept)}
    assert all(bal[f]["inside_5_95"] for f in V.FEATURES_REQUIRED)
    assert not bal["g"]["inside_5_95"] and not bal["g"]["required"]     # reported only, never blocks
    tf["opt_amp_train"] = 0.5
    assert not {b["feature"]: b for b in V.balance(tf, kept)}["opt_amp_train"]["inside_5_95"]


def test_verdicts():
    p = yaml.safe_load(protocol.current_text("controls_v2"))
    base = {"status": "computed", "n_kept": 30, "exchangeable": True, "interpretable": True, "p_controls": 0.4, "p_holm": 1.0}
    assert "not distinguishable" in V._verdict(base, p)
    assert "not interpretable" in V._verdict({**base, "interpretable": False, "n_kept": 5}, p)
    assert "larger than" in V._verdict({**base, "p_controls": 0.01, "p_holm": 0.03}, p)
    assert V._verdict({"status": "insufficient data"}, p) == "insufficient data"

"""Exploratory variants of the primary forecast test (protocol ``exploratory.yaml``).

Each variant is the frozen primary protocol with only listed keys changed: infrared band (W1),
optical band (g), a backward shift of the optical window (optical -> IR lag), the window length,
the PSF-screened ZTF input, and the training window of the memory comparison. Every variant has
its own red-noise null (SYNTHETIC) in its own sampling; the confirmatory result is not replaced.
"""
from __future__ import annotations

import copy
import itertools

import numpy as np
import pandas as pd

from . import experiment, forecast, information, prepare, simulate

PRIMARY = {"ir_band": "W2", "optical_band": "r", "optical_lag_days": 0, "optical_window_days": 30, "psf": False}


def variant_list(xp: dict, primary_p: dict) -> list[dict]:
    g = xp["variants"]["grid"]
    out = []
    for ir, ob, lag, win in itertools.product(g["ir_band"], g["optical_band"], g["optical_lag_days"], g["optical_window_days"]):
        out.append({"ir_band": ir, "optical_band": ob, "optical_lag_days": lag, "optical_window_days": win, "psf": False})
    out.append({**PRIMARY, "psf": True})
    for v in out:
        v["key"] = key(v)
        v["is_primary"] = all(v[k] == PRIMARY[k] for k in PRIMARY) and \
            primary_p["data"]["optical_window_days"] == PRIMARY["optical_window_days"]
    return out


def key(v: dict) -> str:
    return f"{v['ir_band']}|{v['optical_band']}|lag{v['optical_lag_days']:g}|win{v['optical_window_days']:g}" + ("|psf" if v["psf"] else "")


def apply(p: dict, v: dict) -> dict:
    q = copy.deepcopy(p)
    for k in ("ir_band", "optical_band", "optical_lag_days", "optical_window_days"):
        q["data"][k] = v[k]
    return q


def inputs(code: str, v: dict, xp: dict, pv: dict):
    """(units, nights of the variant's optical band) for a target, with the variant's input rules."""
    d = experiment.tdir(code)
    w = pd.read_parquet(d / "wise_clean.parquet")
    if v["psf"]:
        z = pd.read_parquet(d / "ztf_clean.parquet")
        z, _ = information.psf_screen(z, {"data": {"ztf_psf_quality": xp["variants"]["psf_screen"]}})
        n = prepare.ztf_nights(z)
    else:
        n = pd.read_parquet(d / "ztf_nights.parquet")
    units = forecast.units_from_tables(w, n, pv)
    units = units[np.isfinite(units["y"]) & np.isfinite(units["err"])].reset_index(drop=True)
    nb = n[n["band"] == pv["data"]["optical_band"]] if len(n) else n
    return units, nb


def null_worker(args) -> dict:
    units, nights, pv, m, seed, vkey = args
    rng = np.random.default_rng(seed)
    uu, _ = simulate.realize(units, nights, "red_noise", pv, m, rng)
    r = forecast.run(uu, pv)
    return {"variant": vkey, "seed": seed, "delta": r.get("delta"), "status": r["status"], "synthetic": True}


def memory(units: pd.DataFrame, p: dict, k: int) -> dict:
    """M0 log-predictive gain of the expanding window over the last-k-units window (descriptive)."""
    full = forecast.run(units, p)
    q = copy.deepcopy(p)
    q["design"]["train_window_units"] = k
    short = forecast.run(units, q)
    if full["status"] != "computed" or short["status"] != "computed":
        return {"status": "insufficient data"}
    a = np.array([r["m0_logp"] for r in full["forecasts"]])
    b = np.array([r["m0_logp"] for r in short["forecasts"]])
    d = a - b
    return {"status": "computed", "train_window_units": k, "n_test": int(len(d)), "gain_long_over_short": float(d.mean()),
            "se": float(d.std(ddof=1) / np.sqrt(len(d))) if len(d) > 1 else None,
            "per_unit": [{"unit": r["unit"], "gain": float(x)} for r, x in zip(full["forecasts"], d)],
            "note": "descriptive: positive = the long W2 history forecasts W2 better than the last units alone"}

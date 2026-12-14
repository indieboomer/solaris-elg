"""Simulations in the real sampling of a target (protocol §C4–C5).

SYNTHETIC: every series made here is simulated, labelled ``synthetic`` in the results and
never shown as an observation or placed in a target's tables.

The unit times, unit errors and ZTF r night times/errors/object ids of the target are kept;
only the fluxes are replaced. Marginal amplitudes come from each series alone (optical from
the optical nights, W2 from the W2 units), never from their joint behaviour, so nothing about
the optical–IR relation of the target enters the simulation.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import forecast

SCENARIOS = ("measurement_noise", "red_noise", "common_trend", "spots", "dust_occultation", "neighbour_blend")


def _ou(times: np.ndarray, sd: float, tau: float, rng) -> np.ndarray:
    """Exact OU sample at irregular times (stationary, unit-free)."""
    order = np.argsort(times)
    ts = times[order]
    out = np.empty(len(ts))
    if len(ts) == 0:
        return out
    out[0] = rng.normal(0, sd)
    for i in range(1, len(ts)):
        a = math.exp(-(ts[i] - ts[i - 1]) / tau)
        out[i] = a * out[i - 1] + rng.normal(0, sd * math.sqrt(max(1 - a * a, 0.0)))
    res = np.empty_like(out)
    res[order] = out
    return res


def marginals(units: pd.DataFrame, nights: pd.DataFrame) -> dict:
    """Intrinsic relative amplitudes of each series separately (noise variance removed)."""
    rel_o, err_o = [], []
    for _, g in nights.groupby("oid"):
        ref = float(np.median(g["flux"]))
        rel_o += list(g["flux"] / ref - 1)
        err_o += list(g["flux_err"] / ref)
    vo = float(np.var(rel_o)) - float(np.median(np.square(err_o))) if rel_o else 0.0
    ref_y = float(np.median(units["y"]))
    rel_y = units["y"] / ref_y - 1
    vi = float(np.var(rel_y)) - float(np.median((units["err"] / ref_y) ** 2))
    floor_o = 0.5 * float(np.median(err_o)) if err_o else 1e-3
    floor_i = 0.5 * float(np.median(units["err"] / ref_y))
    return {"sd_opt": math.sqrt(max(vo, floor_o ** 2)), "sd_ir": math.sqrt(max(vi, floor_i ** 2)),
            "sd_opt_floored": vo < floor_o ** 2, "sd_ir_floored": vi < floor_i ** 2, "ref_y": ref_y}


def realize(units: pd.DataFrame, nights: pd.DataFrame, scenario: str, p: dict, m: dict, rng,
            f: float = 0.0, lag: float = 0.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One synthetic realization at the target's sampling. Returns (units, nights)."""
    sp = p["simulation"]
    tn = nights["t"].to_numpy()
    tu = units["t"].to_numpy()
    so, si = m["sd_opt"], m["sd_ir"]
    to, ti = sp["optical_ou_tau_days"], sp["ir_ou_tau_days"]
    zero_o, zero_i = np.zeros(len(tn)), np.zeros(len(tu))
    if scenario == "measurement_noise":
        o, i = zero_o, zero_i
    elif scenario == "red_noise":
        o, i = _ou(tn, so, to, rng), _ou(tu, si, ti, rng)
    elif scenario == "common_trend":
        t0, span = min(tn.min(), tu.min()), max(tn.max(), tu.max()) - min(tn.min(), tu.min())
        lin = lambda t: (t - t0) / span - 0.5
        sgn = rng.choice([-1, 1])
        o = _ou(tn, so / math.sqrt(2), to, rng) + sgn * so * math.sqrt(6) * lin(tn) / math.sqrt(2)
        i = _ou(tu, si / math.sqrt(2), ti, rng) + sgn * si * math.sqrt(6) * lin(tu) / math.sqrt(2)
    elif scenario == "spots":
        P, ph = sp["rotation_period_days"], rng.uniform(0, 2 * math.pi)
        o = so * math.sqrt(2) * np.sin(2 * math.pi * tn / P + ph) / math.sqrt(2) + _ou(tn, so / math.sqrt(2), to, rng)
        i = sp["spot_ir_to_optical_amplitude_ratio"] * so * np.sin(2 * math.pi * tu / P + ph) + _ou(tu, si, ti, rng)
    elif scenario == "dust_occultation":
        t0, t1 = min(tn.min(), tu.min()) - 60, max(tn.max(), tu.max())
        n_ev = rng.poisson(2.0 * (t1 - t0) / 365.25)
        starts, durs = rng.uniform(t0, t1, n_ev), rng.uniform(20, 60, n_ev)
        depth = rng.uniform(0.5, 1.5, n_ev) * so

        def dips(t):
            out = np.zeros(len(t))
            for s, d, a in zip(starts, durs, depth):
                out -= a * ((t >= s) & (t < s + d))
            return out
        o = _ou(tn, so, to, rng) + dips(tn)
        i = _ou(tu, si, ti, rng) + sp["dust_ir_to_optical_depth_ratio"] * dips(tu)
    elif scenario == "neighbour_blend":
        allt = np.concatenate([tn, tu])
        nb = _ou(allt, 1.0, to, rng)
        o = _ou(tn, so / math.sqrt(2), to, rng) + so / math.sqrt(2) * nb[:len(tn)]
        i = _ou(tu, si / math.sqrt(2), ti, rng) + si / math.sqrt(2) * nb[len(tn):]
    elif scenario == "positive":
        allt = np.concatenate([tn, tu - lag])
        lat = _ou(allt, so, to, rng)
        o = lat[:len(tn)]
        c = math.sqrt(f) * si / so
        i = c * lat[len(tn):] + _ou(tu, math.sqrt(max(1 - f, 0)) * si, ti, rng)
    else:
        raise KeyError(scenario)
    nn = nights.copy()
    ref_o = nn.groupby("oid")["flux"].transform("median").to_numpy()
    nn["flux"] = ref_o * (1 + o) + rng.normal(0, nn["flux_err"].to_numpy())
    uu = units.copy()
    uu["y"] = m["ref_y"] * (1 + i) + rng.normal(0, uu["err"].to_numpy())
    # recompute the optical feature from the simulated nights (past only, same rule as for data)
    feats = [forecast.optical_feature(nn, ts, p["data"]) for ts in uu["t_start"]]
    uu["x"] = [a for a, _, _ in feats]
    uu["x_nights"] = [b for _, b, _ in feats]
    return uu, nn


def one(args) -> dict:
    """Worker unit: one realization -> delta (picklable for the process pool)."""
    units, nights, scenario, p, m, seed, f, lag = args
    rng = np.random.default_rng(seed)
    uu, _ = realize(units, nights, scenario, p, m, rng, f, lag)
    r = forecast.run(uu, p)
    return {"scenario": scenario, "f": f, "lag": lag, "seed": seed, "delta": r.get("delta"),
            "status": r["status"]}


def configs(p: dict) -> list[tuple[str, float, float]]:
    pc = p["simulation"]["positive_control"]
    return [(s, 0.0, 0.0) for s in SCENARIOS] + [("positive", f, lag) for f in pc["explained_fraction"]
                                                  for lag in pc["lag_days"]]


def summarise(rows: list[dict], p: dict, target_delta: float | None = None) -> dict:
    df = pd.DataFrame(rows)
    df = df[df["delta"].notna()]
    sp = p["simulation"]
    ref = df[df["scenario"] == sp["reference_null"]]["delta"]
    thr = float(np.quantile(ref, 0.95)) if len(ref) else None
    out = {"threshold": thr, "reference_null": sp["reference_null"], "n_per_config": int(df.groupby(["scenario", "f", "lag"]).size().min()) if len(df) else 0,
           "scenarios": [], "power": []}
    for (s, f, lag), g in df.groupby(["scenario", "f", "lag"]):
        d = g["delta"].to_numpy()
        rec = {"scenario": s, "f": float(f), "lag": float(lag), "n": int(len(d)), "mean": float(d.mean()),
               "q05": float(np.quantile(d, 0.05)), "q50": float(np.median(d)), "q95": float(np.quantile(d, 0.95)),
               "rate_above_threshold": float(np.mean(d > thr)) if thr is not None else None,
               "rate_se": float(math.sqrt(max(np.mean(d > thr) * (1 - np.mean(d > thr)), 1e-12) / len(d))) if thr is not None else None}
        if target_delta is not None:
            rec["target_percentile"] = float(np.mean(d <= target_delta))
        (out["power"] if s == "positive" else out["scenarios"]).append(rec)
    me = sp["minimal_effect_of_interest"]
    pw = [r for r in out["power"] if r["f"] == me["explained_fraction"] and r["lag"] == me["lag_days"]]
    out["power_at_minimal_effect"] = pw[0]["rate_above_threshold"] if pw else None
    out["power_ok"] = bool(pw and pw[0]["rate_above_threshold"] is not None and pw[0]["rate_above_threshold"] >= sp["power_threshold"])
    lag0 = sorted([r for r in out["power"] if r["lag"] == 0], key=lambda r: r["f"])
    out["detection_limit_f_lag0"] = next((r["f"] for r in lag0 if (r["rate_above_threshold"] or 0) >= sp["power_threshold"]), None)
    out["resolution"] = 1.0 / max(out["n_per_config"], 1)
    out["synthetic"] = True
    return out

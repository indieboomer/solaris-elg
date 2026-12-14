"""Primary test: out-of-sample forecast of the W2 flux of each NEOWISE unit (protocol §B).

Everything a forecast uses is computed from data strictly before the unit starts:
the optical feature, its reference level, the standardisation, the model hyper-parameters
and the model weights. ``units_from_tables`` builds the units; ``run`` performs the
expanding-window forecasts for M0 and M1.

Models are Gaussian processes with measurement errors:
  constant : y = mu + white(s) + e
  trend    : y = mu + gamma * t + white(s) + e
  ou       : y = mu + OU(sigma, tau) + white(s) + e
Linear terms (mu, gamma and, for M1, beta * x) carry Gaussian priors from the protocol and
are integrated analytically (Bayesian ridge for beta). Hyper-parameters are fitted by
maximum marginal likelihood on the training units; M0 family weights are AICc weights and
M1 uses the same weights, so M1 differs from M0 only by the optical term.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize

LOG2PI = math.log(2 * math.pi)


# --------------------------------------------------------------------- units -----------
def units_from_tables(wise_clean: pd.DataFrame, ztf_clean_nights: pd.DataFrame, p: dict) -> pd.DataFrame:
    """Forecast units with W2 flux, error and the past-only optical feature."""
    d = p["data"]
    w = wise_clean[wise_clean["instrument"] == d["ir_instrument"]].sort_values("t")
    cols = ["unit", "t_start", "t_end", "t", "n_exp", "n_visits", "season", "y", "err", "x", "x_nights", "x_ref_nights"]
    if w.empty:
        return pd.DataFrame(columns=cols)
    t = w["t"].to_numpy()
    vid = np.concatenate([[0], np.cumsum(np.diff(t) > d["visit_gap_days"])])
    w = w.assign(visit=vid)
    vis = w.groupby("visit")["t"].agg(["min", "max"])
    unit_of_visit, u, prev_end = {}, -1, -np.inf
    for v, r in vis.iterrows():
        if r["min"] - prev_end >= d["merge_units_closer_than_days"]:
            u += 1
        unit_of_visit[v] = u
        prev_end = r["max"]
    w = w.assign(unit=w["visit"].map(unit_of_visit))
    nights = ztf_clean_nights[ztf_clean_nights["band"] == d["optical_band"]] if len(ztf_clean_nights) else ztf_clean_nights
    band = str(d.get("ir_band", "W2")).lower()          # exploratory variants may use W1
    rows = []
    for uid, g in w.groupby("unit"):
        f, e = g[f"{band}_flux"].to_numpy(), g[f"{band}_flux_err"].to_numpy()
        ok = np.isfinite(f) & np.isfinite(e) & (e > 0)
        f, e = f[ok], e[ok]
        if len(f) == 0:
            continue
        wt = 1 / e ** 2
        y = float(np.sum(wt * f) / np.sum(wt))
        se = max(float(1 / np.sqrt(wt.sum())), float(np.std(f, ddof=1) / np.sqrt(len(f))) if len(f) > 1 else 0.0)
        t0 = float(g["t"].min())
        x, n_win, n_ref = optical_feature(nights, t0, d)
        rows.append({"unit": int(uid), "t_start": t0, "t_end": float(g["t"].max()), "t": float(g["t"].mean()),
                     "n_exp": int(len(f)), "n_visits": int(g["visit"].nunique()), "season": int(g["season"].iloc[0]),
                     "y": y, "err": se, "x": x, "x_nights": n_win, "x_ref_nights": n_ref})
    return pd.DataFrame(rows, columns=cols)


def optical_feature(nights: pd.DataFrame, t_start: float, d: dict):
    """Median relative r flux over the nights in [t_start - window, t_start); each object id is
    referenced to the median of its own earlier nights. Returns (x or nan, n_window_nights, n_ref).
    Exploratory variants may shift the window back by ``optical_lag_days`` (default 0)."""
    if nights is None or len(nights) == 0:
        return np.nan, 0, 0
    t_start = t_start - float(d.get("optical_lag_days", 0.0))
    past = nights[nights["t"] < t_start]
    rel, n_ref = [], 0
    for oid, g in past.groupby("oid"):
        if len(g) < d["optical_min_reference_nights"]:
            continue
        ref = float(np.median(g["flux"]))
        n_ref += len(g)
        win = g[g["t"] >= t_start - d["optical_window_days"]]
        rel += [(n, f / ref - 1.0) for n, f in zip(win["night"], win["flux"])]
    if not rel:
        return np.nan, 0, n_ref
    n_nights = len({n for n, _ in rel})
    if n_nights < d["optical_min_nights"]:
        return np.nan, n_nights, n_ref
    return float(np.median([v for _, v in rel])), n_nights, n_ref


# --------------------------------------------------------------------- models ----------
FAMILY_PARAMS = {"constant": 1, "trend": 1, "ou": 3}       # fitted hyper-parameters
FAMILY_LINEAR = {"constant": 1, "trend": 2, "ou": 1}       # integrated linear terms


def _kernel(family, theta, t1, t2, same: bool):
    if family != "ou":
        return np.zeros((len(t1), len(t2)))
    sig, tau = math.exp(theta[1]), math.exp(theta[2])
    return sig ** 2 * np.exp(-np.abs(t1[:, None] - t2[None, :]) / tau)


def _design(family, t_years, x, with_x):
    cols = [np.ones_like(t_years)]
    if family == "trend":
        cols.append(t_years)
    if with_x:
        cols.append(x)
    return np.column_stack(cols)


def _prior_var(family, with_x, mp):
    v = [mp["mean_prior_sd"] ** 2]
    if family == "trend":
        v.append(mp["trend_prior_sd_per_year"] ** 2)
    if with_x:
        v.append(mp["beta_prior_sd"] ** 2)
    return np.array(v)


def _cov(family, theta, t, e, H, pv):
    s = math.exp(theta[0])
    K = _kernel(family, theta, t, t, True) + np.diag(e ** 2 + s ** 2) + (H * pv) @ H.T
    return K


def _nll(theta, family, t, ty, y, e, x, with_x, mp):
    H = _design(family, ty, x, with_x)
    K = _cov(family, theta, t, e, H, _prior_var(family, with_x, mp))
    try:
        L = np.linalg.cholesky(K + 1e-9 * np.eye(len(y)))
    except np.linalg.LinAlgError:
        return 1e10
    a = np.linalg.solve(L, y)
    return 0.5 * float(a @ a) + float(np.sum(np.log(np.diag(L)))) + 0.5 * len(y) * LOG2PI


def _fit(family, t, ty, y, e, x, with_x, mp):
    lo, hi = math.log(mp["ou_tau_bounds_days"][0]), math.log(mp["ou_tau_bounds_days"][1])
    if family == "ou":
        starts = [np.array([math.log(0.3), math.log(0.7), math.log(300.0)]),
                  np.array([math.log(0.7), math.log(0.3), math.log(100.0)])]
        bounds = [(math.log(1e-3), math.log(10.0)), (math.log(1e-3), math.log(10.0)), (lo, hi)]
    else:
        starts = [np.array([math.log(0.5)])]
        bounds = [(math.log(1e-3), math.log(10.0))]
    best = None
    for s0 in starts:
        r = minimize(_nll, s0, args=(family, t, ty, y, e, x, with_x, mp), method="L-BFGS-B", bounds=bounds)
        if best is None or r.fun < best.fun:
            best = r
    return best.x, float(best.fun)


def _predict(family, theta, t, ty, y, e, x, ts, tys, es, xs, with_x, mp):
    H = _design(family, ty, x, with_x)
    Hs = _design(family, np.atleast_1d(tys), np.atleast_1d(xs), with_x)
    pv = _prior_var(family, with_x, mp)
    s = math.exp(theta[0])
    K = _cov(family, theta, t, e, H, pv) + 1e-9 * np.eye(len(y))
    ks = _kernel(family, theta, t, np.atleast_1d(ts), False) + (H * pv) @ Hs.T
    kss = float(_kernel(family, theta, np.atleast_1d(ts), np.atleast_1d(ts), True)[0, 0] + ((Hs * pv) @ Hs.T)[0, 0] + s ** 2 + es ** 2)
    sol = np.linalg.solve(K, np.column_stack([y, ks]))
    mean = float(ks[:, 0] @ sol[:, 0])
    var = max(kss - float(ks[:, 0] @ sol[:, 1]), 1e-12)
    beta = None
    if with_x:  # posterior mean of the optical coefficient (standardised units)
        bcol = len(pv) - 1
        beta = float(pv[bcol] * H[:, bcol] @ sol[:, 0])
    return mean, var, beta


def _aicc(nll, k, n):
    return 2 * nll + 2 * k + (2 * k * (k + 1) / (n - k - 1) if n - k - 1 > 0 else 1e6)


def forecast_one(train: pd.DataFrame, test_row: pd.Series, p: dict) -> dict:
    """Forecast one unit from its training units only (both models, mixture over families)."""
    mp, dz = p["models"], p["design"]
    ym, ysd = float(train["y"].mean()), float(train["y"].std(ddof=1))
    ysd = max(ysd, float(np.median(train["err"])), 1e-9)
    xm, xsd = float(train["x"].mean()), float(train["x"].std(ddof=1))
    x_ok = np.isfinite(xsd) and xsd > 0
    t0 = float(train["t"].mean())
    y = (train["y"].to_numpy() - ym) / ysd
    e = train["err"].to_numpy() / ysd
    t = train["t"].to_numpy()
    ty = (t - t0) / 365.25
    x = (train["x"].to_numpy() - xm) / xsd if x_ok else np.zeros(len(train))
    ts, tys = float(test_row["t"]), (float(test_row["t"]) - t0) / 365.25
    es = float(test_row["err"]) / ysd
    xs = (float(test_row["x"]) - xm) / xsd if x_ok else 0.0
    ys = (float(test_row["y"]) - ym) / ysd
    fams = ["constant"] if len(train) < dz["short_series_train_units"] else list(mp["families"])
    fits0, fits1 = {}, {}
    for f in fams:
        fits0[f] = _fit(f, t, ty, y, e, x, False, mp)
        fits1[f] = _fit(f, t, ty, y, e, x, x_ok, mp)
    n = len(y)
    aic = np.array([_aicc(fits0[f][1], FAMILY_PARAMS[f] + FAMILY_LINEAR[f], n) for f in fams])
    w = np.exp(-0.5 * (aic - aic.min()))
    w /= w.sum()
    out = {"weights": dict(zip(fams, w.round(6).tolist()))}
    for tag, fits, with_x in (("m0", fits0, False), ("m1", fits1, x_ok)):
        comps = [_predict(f, fits[f][0], t, ty, y, e, x, ts, tys, es, xs, with_x, mp) for f in fams]
        means = np.array([c[0] for c in comps])
        vars_ = np.array([c[1] for c in comps])
        lp = np.log(w) - 0.5 * (LOG2PI + np.log(vars_) + (ys - means) ** 2 / vars_)
        logp = float(np.logaddexp.reduce(lp)) - math.log(ysd)          # density of the flux in mJy
        mix_mean = float(np.sum(w * means))
        mix_var = float(np.sum(w * (vars_ + means ** 2)) - mix_mean ** 2)
        out[tag] = {"mean": ym + ysd * mix_mean, "sd": ysd * math.sqrt(max(mix_var, 1e-12)), "logp": logp,
                    "families": {f: {"mean": ym + ysd * c[0], "sd": ysd * math.sqrt(c[1]),
                                     "theta": [float(v) for v in fits[f][0]]} for f, c in zip(fams, comps)}}
        if tag == "m1":
            betas = [c[2] for c in comps if c[2] is not None]
            # coefficient in physical units: d(W2 relative flux) / d(r relative flux)
            out["beta_std"] = float(np.sum(w[:len(betas)] * np.array(betas))) if betas and x_ok else None
            out["slope_rel"] = (out["beta_std"] * ysd / xsd / ym) if (out["beta_std"] is not None and ym) else None
    out["x_informative"] = bool(x_ok)
    return out


def run(units: pd.DataFrame, p: dict, label: str = "") -> dict:
    """Expanding-window forecasts of all forecastable units, Δ and its diagnostics."""
    dz = p["design"]
    use = units[np.isfinite(units["x"])].sort_values("t_start").reset_index(drop=True)
    n_train = dz["min_train_units"]
    test = use.iloc[n_train:]
    feas = {"n_units": int(len(units)), "n_usable": int(len(use)), "n_test": int(len(test)),
            "test_seasons": int(test["season"].nunique()) if len(test) else 0}
    feas["ok"] = bool(feas["n_test"] >= dz["min_test_units"] and feas["test_seasons"] >= dz["min_test_seasons"])
    if not feas["ok"]:
        return {"label": label, "status": "insufficient data", "feasibility": feas, "forecasts": []}
    rows = []
    k = dz.get("train_window_units")                    # exploratory memory variant; None = expanding
    for i in range(n_train, len(use)):
        train, row = use.iloc[max(0, i - k) if k else 0:i], use.iloc[i]
        fc = forecast_one(train, row, p)
        rows.append({"unit": int(row["unit"]), "t_start": float(row["t_start"]), "t": float(row["t"]),
                     "season": int(row["season"]), "y": float(row["y"]), "err": float(row["err"]), "x": float(row["x"]),
                     "x_nights": int(row["x_nights"]), "n_train": int(i), "cutoff": float(row["t_start"]),
                     "m0_mean": fc["m0"]["mean"], "m0_sd": fc["m0"]["sd"], "m0_logp": fc["m0"]["logp"],
                     "m1_mean": fc["m1"]["mean"], "m1_sd": fc["m1"]["sd"], "m1_logp": fc["m1"]["logp"],
                     "delta": fc["m1"]["logp"] - fc["m0"]["logp"], "weights": fc["weights"],
                     "beta_std": fc.get("beta_std"), "slope_rel": fc.get("slope_rel"),
                     "x_informative": fc["x_informative"],
                     "train_units": [int(u) for u in train["unit"]]})
    f = pd.DataFrame(rows)
    d = f["delta"].to_numpy()
    res = {"label": label, "status": "computed", "feasibility": feas, "forecasts": rows,
           "delta": float(d.mean()), "delta_se": float(d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 1 else None,
           "n_test": int(len(d)),
           "mae_m0": float(np.mean(np.abs(f["y"] - f["m0_mean"]))), "mae_m1": float(np.mean(np.abs(f["y"] - f["m1_mean"])))}
    res["mae_difference"] = res["mae_m1"] - res["mae_m0"]
    res["leave_one_unit_out"] = [{"unit": int(u), "delta_without": float(np.delete(d, k).mean())}
                                 for k, u in enumerate(f["unit"])] if len(d) > 1 else []
    res["leave_one_season_out"] = [{"season": int(s), "n_removed": int((f["season"] == s).sum()),
                                    "delta_without": float(d[f["season"] != s].mean()) if (f["season"] != s).any() else None}
                                   for s in sorted(f["season"].unique())]
    last = rows[-1]
    res["slope_rel_last"] = last["slope_rel"]
    return res

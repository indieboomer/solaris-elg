"""Information layer (secondary protocol ``secondary.yaml``, EXPLORATORY; brief §D).

Estimators adapted from SOLARIS ``scientific/information_metrics/estimators.py`` (rev 761754f):
plug-in entropies with Miller–Madow correction, LZ76, ordinal patterns, ordinal time
irreversibility. No Kepler calibration is carried over; every estimator is checked here, in the
target's own sampling, for its ability to recover injected structure, and is reported N/A if it
cannot.

Two classes of measures:

* **cadence-robust** (all nights, physical time): mutual information and increment skewness at
  fixed physical lags (pairs of nights separated by lag ± tolerance); one-step-ahead predictive
  gain of an Ornstein–Uhlenbeck (OU) model with measurement errors (Kalman filter) over white
  noise, and the memory gain of the fitted OU timescale over a short one, both on held-out seasons;
* **equal-cadence** (admissible segments only): permutation entropy, LZ complexity, ordinal time
  irreversibility on fixed-width bins without empty bins.

Null: Gaussian OU matched to each band (sd, tau, mean by maximum likelihood with the errors),
sampled at the real night times with the real errors — SYNTHETIC, labelled as such.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize

LOG2 = math.log(2)


# ===================================================================== estimators (SOLARIS) ====
def entropy_from_counts(c, miller_madow: bool = False) -> float:
    c = np.asarray(c, dtype=float)
    c = c[c > 0]
    n = c.sum()
    if n == 0:
        return float("nan")
    p = c / n
    h = float(-(p * np.log2(p)).sum())
    if miller_madow:
        h += (len(c) - 1) / (2 * n * LOG2)
    return h


def symbolize(segs: list[np.ndarray], k: int) -> list[np.ndarray]:
    """Equiprobable partition with edges from all segments together."""
    allv = np.concatenate(segs)
    edges = np.quantile(allv, np.linspace(0, 1, k + 1)[1:-1])
    return [np.searchsorted(edges, s, side="right").astype(np.int64) for s in segs]


def _lz76(s) -> int:
    """Number of phrases of the Lempel–Ziv (1976) parsing (Kaspar & Schuster)."""
    n = len(s)
    if n == 0:
        return 0
    c, l, i, k, k_max = 1, 1, 0, 1, 1
    while True:
        if s[i + k - 1] == s[l + k - 1]:
            k += 1
            if l + k > n:
                c += 1
                break
        else:
            if k > k_max:
                k_max = k
            i += 1
            if i == l:
                c += 1
                l += k_max
                if l + 1 > n:
                    break
                i, k, k_max = 0, 1, 1
            else:
                k = 1
    return c


def lempel_ziv(sym_segs, k: int, min_len: int) -> float:
    """Length-weighted normalised LZ76, c·log_k(n)/n (≈1 for an i.i.d. uniform source)."""
    num, den = 0.0, 0
    for s in sym_segs:
        n = len(s)
        if n < min_len:
            continue
        c = _lz76(list(int(v) for v in s))
        num += c * math.log(n) / math.log(max(k, 2))
        den += n
    return num / den if den else float("nan")


def ordinal_codes(seg: np.ndarray, order: int) -> np.ndarray:
    n = len(seg) - (order - 1)
    if n <= 0:
        return np.zeros(0, dtype=np.int64)
    emb = np.stack([seg[j: j + n] for j in range(order)], axis=1)
    ranks = np.argsort(np.argsort(emb, axis=1, kind="stable"), axis=1, kind="stable")
    code = np.zeros(n, dtype=np.int64)
    for j in range(order):
        code = code * order + ranks[:, j]
    return code


def permutation_entropy(segs, order: int) -> float:
    codes = [c for c in (ordinal_codes(s, order) for s in segs) if len(c)]
    if not codes:
        return float("nan")
    _, c = np.unique(np.concatenate(codes), return_counts=True)
    return entropy_from_counts(c) / math.log2(math.factorial(order))


def ordinal_irreversibility(segs, order: int) -> float:
    """Jensen–Shannon divergence (bits) between forward and time-reversed ordinal patterns."""
    fwd = [ordinal_codes(s, order) for s in segs]
    bwd = [ordinal_codes(s[::-1], order) for s in segs]
    if not any(len(c) for c in fwd):
        return float("nan")
    m = order ** order
    p = np.bincount(np.concatenate(fwd), minlength=m).astype(float)
    q = np.bincount(np.concatenate(bwd), minlength=m).astype(float)
    p, q = p / p.sum(), q / q.sum()
    mid = 0.5 * (p + q)

    def kl(a, b):
        nz = a > 0
        return float((a[nz] * np.log2(a[nz] / b[nz])).sum())
    return 0.5 * kl(p, mid) + 0.5 * kl(q, mid)


# ===================================================================== cadence-robust ==========
def lag_pairs(t: np.ndarray, lag: float, tol: float) -> tuple[np.ndarray, np.ndarray]:
    """Index pairs (i, j), t_j > t_i, with |t_j - t_i - lag| <= max(tol*lag, 1 d). t sorted."""
    w = max(tol * lag, 1.0)
    lo = np.searchsorted(t, t + lag - w, side="left")
    hi = np.searchsorted(t, t + lag + w, side="right")
    counts = hi - lo
    i = np.repeat(np.arange(len(t)), counts)
    j = np.concatenate([np.arange(a, b) for a, b in zip(lo, hi)]) if counts.sum() else np.zeros(0, int)
    keep = j > i
    return i[keep], j[keep]


def mi_at_lag(t, y, lag, tol, k, min_pairs) -> tuple[float, int]:
    """Plug-in MI (bits) of equiprobable symbols at a physical lag, bias-corrected for independence."""
    i, j = lag_pairs(t, lag, tol)
    if len(i) < min_pairs:
        return float("nan"), int(len(i))
    s = symbolize([y], k)[0]
    joint = np.bincount(s[i] * k + s[j], minlength=k * k).reshape(k, k).astype(float)
    n = joint.sum()
    px, py, pj = joint.sum(1) / n, joint.sum(0) / n, joint / n
    nz = pj > 0
    mi = float((pj[nz] * np.log2(pj[nz] / np.outer(px, py)[nz])).sum())
    return mi - (k - 1) ** 2 / (2 * n * LOG2), int(n)


def asymmetry_at_lag(t, y, lag, tol, min_pairs) -> float:
    """Normalised third moment of increments y(t+lag) - y(t): zero for a time-reversible process;
    negative when drops are faster than rises (e.g. sudden dimming, slow recovery)."""
    i, j = lag_pairs(t, lag, tol)
    if len(i) < min_pairs:
        return float("nan")
    d = y[j] - y[i]
    sd = d.std()
    return float((d ** 3).mean() / sd ** 3) if sd > 0 else 0.0


# ---------------------------------------------------------------- OU with measurement errors ---
def ou_logpred(t, y, e, mu, sd, tau) -> np.ndarray:
    """One-step-ahead predictive log densities (nats) of an OU process observed with errors e."""
    out = np.empty(len(t))
    m, P = 0.0, sd * sd
    v0 = sd * sd
    prev = None
    for n in range(len(t)):
        if prev is not None:
            a = math.exp(-(t[n] - prev) / tau)
            m, P = a * m, a * a * P + v0 * (1 - a * a)
        S = P + e[n] * e[n]
        r = y[n] - mu - m
        out[n] = -0.5 * (math.log(2 * math.pi * S) + r * r / S)
        K = P / S
        m, P = m + K * r, (1 - K) * P
        prev = t[n]
    return out


def ou_fit(t, y, e, tau_fixed: float | None = None) -> dict:
    """Maximum-likelihood mean, sd and tau (0.5–3000 d) of an OU process with errors."""
    sd0 = max(float(np.std(y)), 1e-4)

    def nll(th):
        mu, lsd = th[0], th[1]
        tau = tau_fixed if tau_fixed is not None else math.exp(th[2])
        return -float(ou_logpred(t, y, e, mu, math.exp(lsd), tau).sum())
    x0 = [float(np.median(y)), math.log(sd0)] + ([] if tau_fixed is not None else [math.log(30.0)])
    bounds = [(None, None), (math.log(1e-5), math.log(10 * sd0 + 1e-3))] + \
        ([] if tau_fixed is not None else [(math.log(0.5), math.log(3000.0))])
    best = None
    starts = [x0] if tau_fixed is not None else [x0, x0[:2] + [math.log(3.0)], x0[:2] + [math.log(300.0)]]
    for s in starts:
        r = minimize(nll, s, method="L-BFGS-B", bounds=bounds)
        if best is None or r.fun < best.fun:
            best = r
    th = best.x
    return {"mu": float(th[0]), "sd": float(math.exp(th[1])),
            "tau": float(tau_fixed if tau_fixed is not None else math.exp(th[2])), "nll": float(best.fun)}


def predictive(t, y, e, season, p) -> dict:
    """Held-out seasons: mean log-predictive gain (nats/night) of OU over white noise, and of
    the fitted OU timescale over a short one (memory)."""
    seas = np.unique(season)
    n_tr = max(1, int(round(len(seas) * p["metrics"]["predictive"]["train_fraction_seasons"])))
    if len(seas) < 2 or n_tr >= len(seas):
        return {"pred_gain": float("nan"), "memory_gain": float("nan"), "ou_tau": float("nan")}
    tr = np.isin(season, seas[:n_tr])
    fit = ou_fit(t[tr], y[tr], e[tr])
    short = ou_fit(t[tr], y[tr], e[tr], tau_fixed=p["metrics"]["memory"]["short_tau_days"])
    # evaluate on the whole series, score only test nights (the filter carries the past forward)
    lp = ou_logpred(t, y, e, fit["mu"], fit["sd"], fit["tau"])[~tr]
    ls = ou_logpred(t, y, e, short["mu"], short["sd"], short["tau"])[~tr]
    mu_w, v_w = float(np.mean(y[tr])), float(np.var(y[tr]))
    vt = np.maximum(v_w, e[~tr] ** 2)
    lw = -0.5 * (np.log(2 * np.pi * vt) + (y[~tr] - mu_w) ** 2 / vt)
    return {"pred_gain": float(np.mean(lp - lw)), "memory_gain": float(np.mean(lp - ls)), "ou_tau": fit["tau"]}


# ===================================================================== series and segments =====
def psf_screen(z: pd.DataFrame, p: dict) -> tuple[pd.DataFrame, list[dict]]:
    """Drop single exposures with a failed PSF fit; return the kept rows and the exclusions."""
    q = p["data"]["ztf_psf_quality"]
    if z.empty or "chi" not in z or "sharp" not in z:
        return z, []
    bad = (z["chi"] > q["max_chi"]) | (z["sharp"].abs() > q["max_abs_sharp"])
    ex = [{"band": r.band, "night": int(r.night), "t": float(r.t), "mag": float(r.mag), "chi": float(r.chi),
           "sharp": float(r.sharp), "reason": "PSF fit: chi > %g or |sharp| > %g" % (q["max_chi"], q["max_abs_sharp"])}
          for r in z[bad].itertuples()]
    return z[~bad], ex


def band_series(nights: pd.DataFrame, band: str) -> pd.DataFrame:
    """Relative flux per object id (median of that id's nights = 1), sorted by time."""
    g = nights[nights["band"] == band]
    if g.empty:
        return pd.DataFrame(columns=["t", "y", "e", "season"])
    parts = []
    for _, h in g.groupby("oid"):
        ref = float(np.median(h["flux"]))
        if ref > 0:
            parts.append(pd.DataFrame({"t": h["t"], "y": h["flux"] / ref - 1, "e": h["flux_err"] / ref, "season": h["season"]}))
    return pd.concat(parts).sort_values("t", kind="stable").reset_index(drop=True) if parts else \
        pd.DataFrame(columns=["t", "y", "e", "season"])


def binned_segments(s: pd.DataFrame, p: dict) -> tuple[list[np.ndarray], dict]:
    """Fixed-width bins (means), runs of consecutive non-empty bins >= min_segment_bins."""
    sg = p["segments"]
    B = float(sg["ztf_bin_days"])
    if s.empty:
        return [], {"admissible": False, "reason": "no nights"}
    t0 = float(s["t"].min())
    b = np.floor((s["t"].to_numpy() - t0) / B).astype(int)
    jitter = float(np.std((s["t"].to_numpy() - t0) / B - (b + 0.5)))
    vals = pd.Series(s["y"].to_numpy()).groupby(b).mean()
    idx = vals.index.to_numpy()
    breaks = np.where(np.diff(idx) != 1)[0] + 1
    segs = [vals.to_numpy()[a:z] for a, z in zip(np.r_[0, breaks], np.r_[breaks, len(idx)])]
    segs = [x for x in segs if len(x) >= sg["min_segment_bins"]]
    n = int(sum(len(x) for x in segs))
    info = {"bin_days": B, "n_segments": len(segs), "n_bins": n, "segment_lengths": [len(x) for x in segs],
            "jitter_fraction": jitter, "filled_bins_all": int(len(idx))}
    if jitter > sg["max_bin_jitter_fraction"]:
        info.update(admissible=False, reason=f"sampling inside bins too irregular (jitter {jitter:.2f})")
    elif n < sg["min_total_bins"]:
        info.update(admissible=False, reason=f"only {n} bins in runs of >= {sg['min_segment_bins']} consecutive "
                                              f"{B:g}-d bins (need {sg['min_total_bins']})")
    else:
        info.update(admissible=True, reason="")
    return segs, info


def wise_segments(wise: pd.DataFrame, band: str, p: dict) -> tuple[list[np.ndarray], dict]:
    """Exposures inside each visit (gap > 1 d separates visits) as relative flux."""
    sg = p["segments"]
    col, ecol = f"{band.lower()}_flux", f"{band.lower()}_flux_err"
    w = wise[np.isfinite(wise[col])].sort_values("t") if col in wise else pd.DataFrame()
    if w.empty:
        return [], {"admissible": False, "reason": "no exposures"}
    ref = float(np.median(w[col]))
    t = w["t"].to_numpy()
    vid = np.r_[0, np.cumsum(np.diff(t) > 1.0)]
    segs, ratios = [], []
    for v in np.unique(vid):
        m = vid == v
        if m.sum() < sg["wise_min_exposures_per_visit"]:
            continue
        dt = np.diff(t[m])
        ratio = float(dt.max() / max(np.median(dt), 1e-6))
        ratios.append(ratio)
        if ratio <= sg["wise_max_spacing_ratio"]:
            segs.append(w[col].to_numpy()[m] / ref - 1)
    info = {"n_visits_all": int(len(np.unique(vid))), "n_segments": len(segs), "n_exposures": int(sum(len(x) for x in segs)),
            "median_spacing_ratio": float(np.median(ratios)) if ratios else None}
    if len(segs) < sg["wise_min_visits"]:
        info.update(admissible=False, reason=f"only {len(segs)} visits with >= {sg['wise_min_exposures_per_visit']} "
                                              f"regularly spaced exposures (need {sg['wise_min_visits']})")
    else:
        info.update(admissible=True, reason="")
    return segs, info


# ===================================================================== metric tables ===========
SEGMENT_METRICS = ("permutation_entropy", "lempel_ziv", "ordinal_irreversibility")
SEASON_METRICS = ("amplitude", "permutation_entropy", "ordinal_irreversibility", "mi_lag3", "mi_lag10", "asym_lag3", "asym_lag10")


def segment_metrics(segs, p) -> dict:
    k, o = p["metrics"]["symbols_k"], p["metrics"]["permutation_order"]
    if not segs:
        return {m: float("nan") for m in SEGMENT_METRICS}
    return {"permutation_entropy": permutation_entropy(segs, o),
            "lempel_ziv": lempel_ziv(symbolize(segs, k), k, p["segments"]["min_segment_bins"]),
            "ordinal_irreversibility": ordinal_irreversibility(segs, o)}


def series_metrics(s: pd.DataFrame, p: dict, with_predictive: bool = True) -> dict:
    """All metrics of one ZTF band series (relative flux)."""
    mt = p["metrics"]
    t, y, e, season = (s[c].to_numpy(dtype=float) for c in ("t", "y", "e", "season"))
    out = {"n_nights": int(len(t)), "amplitude": float(np.sqrt(max(np.var(y) - np.median(e ** 2), 0.0)))}
    for lag in mt["mi_lags_days"]:
        out[f"mi_lag{lag:g}"] = mi_at_lag(t, y, lag, mt["mi_lag_tolerance"], mt["symbols_k"], mt["mi_min_pairs"])[0]
    for lag in mt["asymmetry_lags_days"]:
        out[f"asym_lag{lag:g}"] = asymmetry_at_lag(t, y, lag, mt["mi_lag_tolerance"], mt["mi_min_pairs"])
    segs, info = binned_segments(s, p)
    seg = segment_metrics(segs, p) if info["admissible"] else {m: float("nan") for m in SEGMENT_METRICS}
    out.update(seg)
    if with_predictive:
        out.update(predictive(t, y, e, season, p))
    out["_segments"] = info
    # per season (cadence-robust metrics within the season; ordinal metrics on its segments)
    rows = []
    for sv in np.unique(season):
        m = season == sv
        if m.sum() < p["per_season"]["min_nights"]:
            continue
        ss = s[m]
        r = {"season": int(sv), "n_nights": int(m.sum()),
             "amplitude": float(np.sqrt(max(np.var(y[m]) - np.median(e[m] ** 2), 0.0)))}
        for lag in (3, 10):
            r[f"mi_lag{lag}"] = mi_at_lag(t[m], y[m], lag, mt["mi_lag_tolerance"], mt["symbols_k"], 30)[0]
            r[f"asym_lag{lag}"] = asymmetry_at_lag(t[m], y[m], lag, mt["mi_lag_tolerance"], 30)
        sseg, _ = binned_segments(ss, {**p, "segments": {**p["segments"], "min_total_bins": 0}})
        sm = segment_metrics(sseg, p) if sseg else {}
        r["permutation_entropy"] = sm.get("permutation_entropy", float("nan"))
        r["ordinal_irreversibility"] = sm.get("ordinal_irreversibility", float("nan"))
        rows.append(r)
    out["_seasons"] = rows
    out["_unusual"] = unusual_season(rows)
    return out


def unusual_season(rows: list[dict]) -> dict:
    """Most unusual season per metric: max |m_s - median| / (IQR/1.349), and over all metrics."""
    res = {}
    for m in SEASON_METRICS:
        v = np.array([r.get(m, np.nan) for r in rows], dtype=float)
        ok = np.isfinite(v)
        if ok.sum() < 3:
            continue
        q1, med, q3 = np.quantile(v[ok], [0.25, 0.5, 0.75])
        sc = (q3 - q1) / 1.349
        if sc <= 0:
            continue
        z = np.abs(v - med) / sc
        z[~ok] = -np.inf
        i = int(np.argmax(z))
        res[m] = {"z": float(z[i]), "season": rows[i]["season"], "median": float(med), "iqr": float(q3 - q1)}
    if res:
        top = max(res.items(), key=lambda kv: kv[1]["z"])
        res["_max"] = {"metric": top[0], **top[1]}
    return res


def wise_metrics(wise: pd.DataFrame, p: dict) -> dict:
    out = {}
    for band in p["data"]["wise_bands"]:
        segs, info = wise_segments(wise, band, p)
        o = p["metrics"]["permutation_order"]
        out[band] = {"permutation_entropy": permutation_entropy(segs, o) if info["admissible"] else float("nan"),
                     "ordinal_irreversibility": ordinal_irreversibility(segs, o) if info["admissible"] else float("nan"),
                     "_segments": info}
    return out


# ===================================================================== synthetic series ========
def null_series(s: pd.DataFrame, fit: dict, rng) -> pd.DataFrame:
    """SYNTHETIC: matched OU at the real night times plus N(0, e) noise."""
    t, e = s["t"].to_numpy(dtype=float), s["e"].to_numpy(dtype=float)
    x = np.empty(len(t))
    x[0] = rng.normal(0, fit["sd"])
    for i in range(1, len(t)):
        a = math.exp(-(t[i] - t[i - 1]) / fit["tau"])
        x[i] = a * x[i - 1] + rng.normal(0, fit["sd"] * math.sqrt(max(1 - a * a, 0.0)))
    return s.assign(y=fit["mu"] + x + rng.normal(0, 1, len(t)) * e, synthetic=True)


def inject(s: pd.DataFrame, kind: str, fit: dict, p: dict, rng) -> pd.DataFrame:
    """SYNTHETIC: null plus a known structure in the same sampling."""
    base = null_series(s, fit, rng)
    t = base["t"].to_numpy(dtype=float)
    sig = p["simulation"]["recovery"]["signals"]
    if kind == "periodic":
        lo, hi = sig["periodic"]["period_days"]
        P = math.exp(rng.uniform(math.log(lo), math.log(hi)))
        add = sig["periodic"]["amplitude_sd"] * fit["sd"] * math.sqrt(2) * np.sin(2 * np.pi * t / P + rng.uniform(0, 2 * np.pi))
    elif kind == "asymmetric_dips":
        d = sig["asymmetric_dips"]
        span = t.max() - t.min()
        n = rng.poisson(d["rate_per_year"] * span / 365.25)
        add = np.zeros(len(t))
        for t0 in rng.uniform(t.min(), t.max(), n):
            dt = t - t0
            fall = (dt > -d["fall_days"]) & (dt <= 0)
            add[fall] -= d["depth_sd"] * fit["sd"] * (1 + dt[fall] / d["fall_days"])
            rec = dt > 0
            add[rec] -= d["depth_sd"] * fit["sd"] * np.exp(-dt[rec] / d["recovery_days"])
    else:
        raise ValueError(kind)
    return base.assign(y=base["y"].to_numpy() + add)


SCALAR_METRICS = ("amplitude", "permutation_entropy", "lempel_ziv", "ordinal_irreversibility", "pred_gain", "memory_gain")


def scalars(m: dict, p: dict) -> dict:
    keys = list(SCALAR_METRICS) + [f"mi_lag{lag:g}" for lag in p["metrics"]["mi_lags_days"]] + \
        [f"asym_lag{lag:g}" for lag in p["metrics"]["asymmetry_lags_days"]]
    out = {k: m.get(k, float("nan")) for k in keys}
    out["unusual_season_z"] = (m.get("_unusual", {}).get("_max") or {}).get("z", float("nan"))
    return out


def sim_worker(args) -> dict:
    """One synthetic realization (null or injected) of one band; returns its scalar metrics."""
    s, fit, p, kind, seed = args
    rng = np.random.default_rng(seed)
    x = null_series(s, fit, rng) if kind == "null" else inject(s, kind, fit, p, rng)
    m = series_metrics(x, p, with_predictive=True)
    return {"kind": kind, "seed": seed, "synthetic": True, **scalars(m, p)}


# ===================================================================== statistics ==============
def two_sided_p(obs: float, null: np.ndarray) -> float:
    null = null[np.isfinite(null)]
    if not np.isfinite(obs) or len(null) < 10:
        return float("nan")
    med = np.median(null)
    return float((1 + np.sum(np.abs(null - med) >= abs(obs - med))) / (1 + len(null)))


def auc(a: np.ndarray, b: np.ndarray) -> float:
    """P(a > b) + 0.5 P(a = b)."""
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) < 5 or len(b) < 5:
        return float("nan")
    gt = (a[:, None] > b[None, :]).mean()
    eq = (a[:, None] == b[None, :]).mean()
    return float(gt + 0.5 * eq)


def bh(pvals: dict) -> dict:
    """Benjamini–Hochberg q-values over a dict of p-values (NaN entries are not in the family)."""
    keys = [k for k, v in pvals.items() if v is not None and np.isfinite(v)]
    if not keys:
        return {}
    p = np.array([pvals[k] for k in keys])
    o = np.argsort(p)
    n = len(p)
    q = np.empty(n)
    q[o] = np.minimum.accumulate((p[o] * n / np.arange(1, n + 1))[::-1])[::-1]
    return {k: float(min(v, 1.0)) for k, v in zip(keys, q)}


def evaluate(obs: dict, rows: list[dict], p: dict) -> dict:
    """Target metric vs matched null; recovery AUC per metric and injected class."""
    rec = p["simulation"]["recovery"]
    null = [r for r in rows if r["kind"] == "null"]
    out = {}
    for k, v in obs.items():
        nv = np.array([r.get(k, np.nan) for r in null], dtype=float)
        med = float(np.nanmedian(nv)) if np.isfinite(nv).any() else float("nan")
        aucs = {}
        for kind in rec["signals"]:
            sv = np.array([r.get(k, np.nan) for r in rows if r["kind"] == kind], dtype=float)
            nm = nv[: rec["m_per_class"]]
            aucs[kind] = auc(np.abs(sv - med), np.abs(nm - med))
        best = max([a for a in aucs.values() if np.isfinite(a)], default=float("nan"))
        if not np.isfinite(v):
            status, reason = "N/A", "not computable for the target (see admissibility)"
        elif not np.isfinite(best):
            status, reason = "N/A", "recovery not testable (metric undefined in the simulations)"
        elif best < rec["min_auc"]:
            status, reason = "N/A", f"does not recover injected structure at this sampling (best AUC {best:.2f} < {rec['min_auc']})"
        else:
            status, reason = "ok", ""
        out[k] = {"value": v, "null_median": med, "null_q05": float(np.nanquantile(nv, 0.05)) if np.isfinite(nv).any() else None,
                  "null_q95": float(np.nanquantile(nv, 0.95)) if np.isfinite(nv).any() else None,
                  "percentile": float(np.mean(nv[np.isfinite(nv)] <= v)) if np.isfinite(v) and np.isfinite(nv).any() else None,
                  "p": two_sided_p(v, nv) if status == "ok" else None, "recovery_auc": aucs, "status": status, "reason": reason}
    # the unusual-season statistic is one-sided (large = unusual) and repeats the whole selection
    if "unusual_season_z" in out and out["unusual_season_z"]["status"] == "ok":
        nv = np.array([r.get("unusual_season_z", np.nan) for r in null], dtype=float)
        nv = nv[np.isfinite(nv)]
        v = obs["unusual_season_z"]
        out["unusual_season_z"]["p"] = float((1 + np.sum(nv >= v)) / (1 + len(nv))) if len(nv) >= 10 else None
    return out


# ===================================================================== WISE within visits ======
def wise_null(segs, rng, kind="null", amp=1.0):
    """SYNTHETIC. 'null': exposures shuffled inside each visit (keeps values, destroys order);
    'drift': a sinusoid over the visit (one period per visit, time-reversible) and 'sawtooth':
    a slow rise and a sudden drop (time-irreversible), each added to the shuffled exposures."""
    out = []
    for s in segs:
        x = rng.permutation(s)
        if kind == "drift":
            ph = rng.uniform(0, 2 * np.pi)
            x = x + amp * np.std(s) * math.sqrt(2) * np.sin(2 * np.pi * np.arange(len(s)) / len(s) + ph)
        elif kind == "sawtooth":
            u = (np.arange(len(s)) / len(s) + rng.uniform(0, 1)) % 1.0
            x = x + amp * np.std(s) * math.sqrt(12) * (u - 0.5)
        out.append(x)
    return out


def wise_evaluate(wise: pd.DataFrame, p: dict, seed: int) -> dict:
    o = p["metrics"]["permutation_order"]
    rec = p["simulation"]["recovery"]
    res = {}
    for band in p["data"]["wise_bands"]:
        segs, info = wise_segments(wise, band, p)
        r = {"_segments": info}
        if not info["admissible"]:
            for m in ("permutation_entropy", "ordinal_irreversibility"):
                r[m] = {"value": None, "status": "N/A", "reason": info["reason"]}
            res[band] = r
            continue
        rng = np.random.default_rng(seed + (0 if band == "W1" else 1))
        fn = {"permutation_entropy": lambda s: permutation_entropy(s, o),
              "ordinal_irreversibility": lambda s: ordinal_irreversibility(s, o)}
        nulls = [wise_null(segs, rng) for _ in range(p["simulation"]["m_null"])]
        injected = {k: [wise_null(segs, rng, k) for _ in range(rec["m_per_class"])] for k in rec["wise_signals"]}
        for m, f in fn.items():
            v = f(segs)
            nv = np.array([f(x) for x in nulls])
            med = float(np.median(nv))
            aucs = {k: auc(np.abs(np.array([f(x) for x in xs]) - med), np.abs(nv[: rec["m_per_class"]] - med))
                    for k, xs in injected.items()}
            a = max([x for x in aucs.values() if np.isfinite(x)], default=float("nan"))
            ok = np.isfinite(a) and a >= rec["min_auc"]
            r[m] = {"value": float(v), "null_median": med, "null_q05": float(np.quantile(nv, 0.05)),
                    "null_q95": float(np.quantile(nv, 0.95)), "percentile": float(np.mean(nv <= v)),
                    "p": two_sided_p(v, nv) if ok else None, "recovery_auc": aucs,
                    "status": "ok" if ok else "N/A",
                    "reason": "" if ok else f"does not recover injected within-visit structure (best AUC {a:.2f} < {rec['min_auc']})",
                    "null": "exposures shuffled inside each visit (synthetic)"}
        res[band] = r
    return res


def leave_one_season_out(s: pd.DataFrame, p: dict) -> list[dict]:
    """Influence (descriptive): every scalar metric recomputed without one season."""
    out = []
    for sv in sorted(s["season"].unique()):
        rest = s[s["season"] != sv]
        if rest["season"].nunique() < 2:
            continue
        m = series_metrics(rest, p, with_predictive=True)
        out.append({"season_left_out": int(sv), **{k: v for k, v in scalars(m, p).items() if k != "unusual_season_z"}})
    return out

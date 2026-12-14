"""Dips and recovery in ZTF (protocol ``exploratory.yaml``, EXPLORATORY; brief §D).

The event definition (residual from a running median that excludes the night's own
neighbourhood, below -threshold robust sigma on >= min_nights nights) is kept apart from the
recovery assessment (time from the minimum to the first night above -recovery sigma; a gap in
the observations before recovery censors the time). Events are compared with a matched OU null
(SYNTHETIC) in the same sampling; the other band is used for confirmation.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import information


def residuals(s: pd.DataFrame, c: dict) -> tuple[np.ndarray, float]:
    t, y = s["t"].to_numpy(float), s["y"].to_numpy(float)
    H, E = c["baseline_half_window_days"], c["baseline_exclude_days"]
    lo = np.searchsorted(t, t - H, side="left")
    hi = np.searchsorted(t, t + H, side="right")
    r = np.full(len(t), np.nan)
    for i in range(len(t)):
        idx = np.arange(lo[i], hi[i])
        idx = idx[np.abs(t[idx] - t[i]) > E]
        if len(idx) >= c["baseline_min_nights"]:
            r[i] = y[i] - np.median(y[idx])
    ok = np.isfinite(r)
    sig = 1.4826 * float(np.median(np.abs(r[ok] - np.median(r[ok])))) if ok.sum() > 10 else float("nan")
    return r, sig


def events(s: pd.DataFrame, c: dict) -> tuple[list[dict], np.ndarray, float]:
    t = s["t"].to_numpy(float)
    r, sig = residuals(s, c)
    if not np.isfinite(sig) or sig <= 0:
        return [], r, sig
    z = r / sig
    low = np.where(np.isfinite(z) & (z < -c["threshold_sigma"]))[0]
    groups, cur = [], []
    for i in low:
        if cur and t[i] - t[cur[-1]] >= c["join_days"]:
            groups.append(cur)
            cur = []
        cur.append(i)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        if len(g) < c["min_nights"]:
            continue
        imin = g[int(np.argmin(z[g]))]
        ev = {"t_first": float(t[g[0]]), "t_min": float(t[imin]), "n_nights": len(g), "depth": float(r[imin]),
              "depth_sigma": float(z[imin])}
        # fall: last night before the event that is back above -recovery sigma
        before = [i for i in range(g[0] - 1, -1, -1) if np.isfinite(z[i])]
        prev = next((i for i in before if z[i] > -c["recovery_sigma"]), None)
        ev["fall_days"] = float(t[imin] - t[prev]) if prev is not None and t[g[0]] - t[prev] <= c["censor_gap_days"] else None
        # recovery: first later night above -recovery sigma; censored by a gap or the end of data
        last, rec, cens = t[imin], None, False
        for i in range(imin + 1, len(t)):
            if t[i] - last > c["censor_gap_days"]:
                cens = True
                break
            last = t[i]
            if np.isfinite(z[i]) and z[i] > -c["recovery_sigma"]:
                rec = t[i]
                break
        else:
            cens = rec is None
        ev["recovery_days"] = float((rec if rec is not None else last) - t[imin])
        ev["recovery_censored"] = bool(rec is None)
        if ev["fall_days"] is None:
            ev["fast_fall"] = None
        elif not ev["recovery_censored"]:
            ev["fast_fall"] = bool(ev["fall_days"] < ev["recovery_days"])
        else:  # censored recovery longer than the fall still decides
            ev["fast_fall"] = True if ev["recovery_days"] > ev["fall_days"] else None
        out.append(ev)
    return out, r, sig


def km_median(times, censored) -> float | None:
    """Kaplan–Meier median; None when survival never drops to 0.5."""
    if not len(times):
        return None
    order = np.argsort(times)
    t, c = np.asarray(times, float)[order], np.asarray(censored, bool)[order]
    n, S = len(t), 1.0
    for i in range(n):
        if not c[i]:
            S *= 1 - 1 / (n - i)
            if S <= 0.5:
                return float(t[i])
    return None


def confirm(evs: list[dict], other: pd.DataFrame | None, c: dict) -> None:
    if other is None or other.empty:
        for e in evs:
            e["confirmed_other_band"] = None
        return
    r, sig = residuals(other, c)
    t = other["t"].to_numpy(float)
    z = r / sig if sig and np.isfinite(sig) else np.full(len(t), np.nan)
    for e in evs:
        m = (t >= e["t_first"] - c["confirm_days"]) & (t <= e["t_min"] + c["confirm_days"])
        if not m.any() or not np.isfinite(z[m]).any():
            e["confirmed_other_band"] = None          # no simultaneous observation
        else:
            e["confirmed_other_band"] = bool(np.nanmin(z[m]) < -c["confirm_sigma"])


def summary(evs: list[dict]) -> dict:
    ff = [e["fast_fall"] for e in evs if e["fast_fall"] is not None]
    return {"n_events": len(evs), "n_fall_defined": len(ff), "n_fast_fall": int(sum(ff)),
            "frac_fast_fall": float(np.mean(ff)) if ff else None,
            "km_median_recovery_days": km_median([e["recovery_days"] for e in evs], [e["recovery_censored"] for e in evs]),
            "n_censored": int(sum(e["recovery_censored"] for e in evs))}


def null_worker(args) -> dict:
    s, fit, c, seed, band = args
    x = information.null_series(s, fit, np.random.default_rng(seed))
    evs, _, _ = events(x, c)
    return {"band": band, "seed": seed, **summary(evs), "synthetic": True}


def binom_sf(k: int, n: int, p0: float) -> float:
    """P(X >= k), X ~ Binomial(n, p0)."""
    return float(sum(math.comb(n, j) * p0 ** j * (1 - p0) ** (n - j) for j in range(k, n + 1)))

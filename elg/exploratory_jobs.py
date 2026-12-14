"""Exploratory analyses of 0.4.0 (protocol ``exploratory.yaml``): forecast variants (lags, W1, g,
window, PSF screen), memory, dips and recovery; BH FDR over the whole family.

Order as in the primary test: freeze → nulls in each target's sampling (SYNTHETIC) → target
values. The confirmatory primary result is read, never recomputed or replaced.
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from . import analysis, archive, config, dips, experiment, forecast, information as I, protocol, simulate, targets, variants
from .jobs import job_type


def xdir(code: str, sha: str):
    d = config.RESULTS_DIR / "exploratory" / code / sha[:16]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _vnull(args):
    return variants.null_worker(args)


def _dnull(args):
    return dips.null_worker(args)


def _read_rows(path):
    rows = []
    if path.exists():
        seen = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                k = json.dumps({kk: r[kk] for kk in ("variant", "band", "seed") if kk in r}, sort_keys=True)
                if k not in seen:
                    seen.add(k)
                    rows.append(r)
    return rows


def _append(path):
    def on_result(key, r):
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(experiment._finite(r)) + "\n")
    return on_result


def run_variants(ctx, code: str, ci: int, sha: str, xp: dict, pp: dict) -> dict:
    d = xdir(code, sha)
    vl = variants.variant_list(xp, pp)
    nl = xp["variants"]["null_model"]
    prepared, items = {}, []
    for vi, v in enumerate(vl):
        pv = variants.apply(pp, v)
        units, nights = variants.inputs(code, v, xp, pv)
        cov = analysis.coverage(units, pv)
        prepared[v["key"]] = (v, pv, units, nights, cov)
        if not cov["ok"]:
            continue
        feas = units[np.isfinite(units["x"]) & np.isfinite(units["y"])]
        m = simulate.marginals(feas, nights)
        for j in range(nl["m"]):
            seed = int(nl["seed"]) + 1_000_000 * ci + 1000 * vi + j
            items.append((f"var:{code}:{sha[:12]}:{v['key']}:{j}", (units, nights, pv, m, seed, v["key"])))
    rows_path = d / "variants_null.jsonl"
    if items:
        ctx.log(f"{code}: {len(items)} synthetic realizations for {sum(1 for x in prepared.values() if x[4]['ok'])} feasible variants")
        ctx.map(_vnull, items, _append(rows_path), label=f"{code} variant nulls")
    rows = _read_rows(rows_path)
    out = []
    for k, (v, pv, units, nights, cov) in prepared.items():
        rec = {**v, "coverage": cov}
        if not cov["ok"]:
            rec.update(status="insufficient data", p=None)
            out.append(rec)
            continue
        r = forecast.run(units, pv, label=k)
        nd = np.array([x["delta"] for x in rows if x["variant"] == k and x["delta"] is not None], dtype=float)
        rec.update(status=r["status"], delta=r.get("delta"), delta_se=r.get("delta_se"), n_test=r.get("n_test"),
                   mae_difference=r.get("mae_difference"), null_n=int(len(nd)),
                   null_q95=float(np.quantile(nd, 0.95)) if len(nd) else None,
                   p=float((1 + np.sum(nd >= r["delta"])) / (1 + len(nd))) if r["status"] == "computed" and len(nd) else None,
                   leave_one_season_out=r.get("leave_one_season_out"),
                   per_unit=[{k: f[k] for k in ("unit", "t", "season", "y", "err", "x", "m0_mean", "m0_sd", "m1_mean", "m1_sd", "delta")}
                             for f in r.get("forecasts", [])])
        out.append(rec)
    pv0 = prepared[next(k for k, x in prepared.items() if x[0]["is_primary"])]
    mem = variants.memory(pv0[2], pv0[1], xp["variants"]["memory_train_window_units"]) if pv0[4]["ok"] else {"status": "insufficient data"}
    return {"variants": out, "memory": mem}


def run_dips(ctx, code: str, ci: int, sha: str, xp: dict) -> dict:
    c = xp["dips"]
    d = xdir(code, sha)
    try:
        z = pd.read_parquet(experiment.tdir(code) / "ztf_clean.parquet")
    except (OSError, ValueError):
        return {"status": "no data"}
    z, excluded = I.psf_screen(z, {"data": {"ztf_psf_quality": c["psf_screen"]}})
    from . import prepare
    nights = prepare.ztf_nights(z)
    series, fits, items = {}, {}, []
    for bi, band in enumerate(c["bands"]):
        s = I.band_series(nights, band)
        if len(s) < 60:
            continue
        series[band] = s
        fits[band] = I.ou_fit(s["t"].to_numpy(float), s["y"].to_numpy(float), s["e"].to_numpy(float))
        for j in range(c["null_model"]["m"]):
            seed = int(c["null_model"]["seed"]) + 1_000_000 * ci + 100_000 * bi + j
            items.append((f"dip:{code}:{sha[:12]}:{band}:{j}", (s, fits[band], c, seed, band)))
    rows_path = d / "dips_null.jsonl"
    if items:
        ctx.map(_dnull, items, _append(rows_path), label=f"{code} dip nulls")
    rows = _read_rows(rows_path)
    out = {"status": "computed" if series else "insufficient data", "psf_excluded": excluded, "bands": {}}
    for band, s in series.items():
        evs, r, sig = dips.events(s, c)
        other = [b for b in series if b != band]
        dips.confirm(evs, series[other[0]] if other else None, c)
        sm = dips.summary(evs)
        nb = [x for x in rows if x["band"] == band]
        ne = np.array([x["n_events"] for x in nb], dtype=float)
        p_n = float((1 + np.sum(ne >= sm["n_events"])) / (1 + len(ne))) if len(ne) else None
        n_def = int(sum(x["n_fall_defined"] for x in nb))
        p0 = float(sum(x["n_fast_fall"] for x in nb) / n_def) if n_def else None
        p_ff = dips.binom_sf(sm["n_fast_fall"], sm["n_fall_defined"], p0) if p0 is not None and sm["n_fall_defined"] >= 3 else None
        kmn = [x["km_median_recovery_days"] for x in nb if x["km_median_recovery_days"] is not None]
        out["bands"][band] = {**sm, "sigma": sig, "ou_fit": fits[band], "events": evs,
                              "null": {"m": len(nb), "n_events_mean": float(ne.mean()) if len(ne) else None,
                                       "n_events_q95": float(np.quantile(ne, 0.95)) if len(ne) else None,
                                       "frac_fast_fall_pooled": p0, "n_events_pooled": n_def,
                                       "km_median_recovery_q50": float(np.median(kmn)) if kmn else None,
                                       "synthetic": True},
                              "p_n_events": p_n, "p_fast_fall": p_ff,
                              "curve": {"t": s["t"].tolist(), "resid_sigma": [None if not np.isfinite(v) else float(v / sig) for v in r]}}
    return out


@job_type("exploratory", "Exploratory analyses (lags, W1, memory, dips)",
          "Variants of the forecast test (optical lag, window, g band, W1, PSF screen) each with its own red-noise "
          "null in the real sampling, memory of the W2 history, dips and recovery in ZTF against a matched OU null; "
          "BH FDR over the family. Exploratory; the confirmatory primary result is not changed.")
def job_exploratory(ctx, params):
    protocol.freeze("exploratory")
    sha, xp, kind = protocol.active("exploratory")
    psha, pp, _ = protocol.active("primary")
    ctx.log(f"Exploratory protocol frozen: {sha[:12]}; base primary protocol {psha[:12]}")
    codes = params.get("targets") or config.load_settings()["targets"]
    done = ctx.done_units()
    out = {}
    for ci, code in enumerate(codes):
        if f"target:{code}" in done:
            continue
        ctx.checkpoint()
        if not (experiment.tdir(code) / "wise_clean.parquet").exists():
            res = {"code": code, "status": "no data"}
        else:
            var = run_variants(ctx, code, ci, sha, xp, pp)
            dp = run_dips(ctx, code, ci, sha, xp)
            protocol.mark_unblinded(sha, f"job{ctx.job_id}", "exploratory")
            res = {"code": code, "status": "computed", **var, "dips": dp}
        res.update(exploratory_protocol_sha=sha, primary_protocol_sha=psha, code_sha=protocol.code_sha(),
                   version=config.VERSION, created_utc=_utc(), exploratory=True)
        archive.write_json_atomic(xdir(code, sha) / "exploratory.json", experiment._finite(res))
        ctx.log(f"{code}: exploratory analyses {res['status']}")
        ctx.mark_done(f"target:{code}")
        out[code] = res["status"]
    summary()
    return out


def load(code: str, sha: str | None = None) -> dict | None:
    if sha is None:
        try:
            sha = protocol.active("exploratory")[0]
        except RuntimeError:
            return None
    return experiment._read_json(config.RESULTS_DIR / "exploratory" / code / sha[:16] / "exploratory.json")


def summary() -> dict:
    try:
        sha, xp, kind = protocol.active("exploratory")
    except RuntimeError:
        return {"status": "exploratory protocol not frozen"}
    res = {t["code"]: load(t["code"], sha) or {"status": "not run"} for t in targets.ordered()}
    pv = {}
    for code, r in res.items():
        for v in r.get("variants") or []:
            if v.get("p") is not None and not v.get("is_primary"):
                pv[f"{code}|forecast|{v['key']}"] = v["p"]
        for band, b in ((r.get("dips") or {}).get("bands") or {}).items():
            if b.get("p_n_events") is not None:
                pv[f"{code}|dips {band}|n_events"] = b["p_n_events"]
            if b.get("p_fast_fall") is not None:
                pv[f"{code}|dips {band}|fast_fall"] = b["p_fast_fall"]
    q = I.bh(pv)
    s = {"exploratory_protocol_sha": sha, "family_size": len(pv), "q_threshold": xp["inference"]["q"],
         "tests": [{"test": k, "p": pv[k], "q": q.get(k)} for k in sorted(pv)],
         "significant_after_fdr": sorted([{"test": k, "p": pv[k], "q": q[k]} for k in q if q[k] <= xp["inference"]["q"]], key=lambda x: x["q"]),
         "targets": {c: r.get("status") for c, r in res.items()}, "built_utc": _utc(),
         "note": "Exploratory. The variant equal to the primary settings is shown for reference only; the confirmatory "
                 "result is in Controls & Models. Nothing here bears on life or technology."}
    archive.write_json_atomic(config.RESULTS_DIR / "exploratory" / "summary.json", experiment._finite(s))
    return s

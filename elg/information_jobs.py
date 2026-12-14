"""Information-layer job (secondary protocol, EXPLORATORY): freeze → synthetic null and recovery
in each target's sampling → target metrics → descriptive comparison with the downloaded control
pool → BH FDR over the whole family.

Order matters as in the primary test: the null and the recovery check are computed from the
marginal OU fit of each band before any target metric is computed and stored.
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from . import archive, config, controls, experiment, information as I, prepare, protocol, sky, targets
from .jobs import job_type


def idir(code: str, sha: str):
    d = config.RESULTS_DIR / "information" / code / sha[:16]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sim(args):
    return I.sim_worker(args)


def _inputs(code: str, p: dict):
    """Clean ZTF exposures after the PSF-quality screen, rebuilt into nights; WISE exposures."""
    d = experiment.tdir(code)
    try:
        z = pd.read_parquet(d / "ztf_clean.parquet")
        wise = pd.read_parquet(d / "wise_clean.parquet")
    except (OSError, ValueError):
        return None, None, []
    z, excluded = I.psf_screen(z, p)
    return prepare.ztf_nights(z), wise, excluded


def control_metrics(code: str, p: dict, ctx=None) -> dict:
    """Metrics of the r band for the control candidates already downloaded (cache only)."""
    try:
        psha, pp, _ = protocol.active()
    except RuntimeError:
        return {"status": "N/A", "reason": "primary protocol not frozen: no control pool"}
    ctl = controls.load(code, psha)
    g = experiment.gaia_info(code)
    if not ctl or not g or g.get("status") != "ok":
        return {"status": "N/A", "reason": "controls step not run for this target"}
    downloaded = {str(c["source_id"]) for c in ctl.get("controls", [])} | \
        {str(c["source_id"]) for c in ctl.get("lost", []) if not str(c.get("reason", "")).startswith(("not needed", "archive"))}
    cand = controls.candidates(targets.get(code), g["match"], pp)   # served from the cache
    rows = [r for r in cand.to_dict("records") if r["source_id"] in downloaded]
    out = []
    for i, r in enumerate(rows):
        try:
            fx = controls.fetch_control(r)                           # served from the cache
        except Exception as exc:  # noqa: BLE001 - recorded, never hidden
            out.append({"source_id": r["source_id"], "status": "error", "reason": str(exc)[:120]})
            continue
        z = fx["ztf"]
        if not len(z):
            continue
        t = {"code": f"C{r['source_id']}", "ra": r["ra"], "dec": r["dec"]}
        gaia = {"match": {"ra": r["ra"], "dec": r["dec"], "pmra": r["pmra"], "pmdec": r["pmdec"]}, "ref_epoch": r["ref_epoch"]}
        jd0 = prepare.conjunction_jd0(r["ra"], r["dec"])
        _, zc, _ = prepare.prepare_ztf(z, t, gaia, float(config.load_settings()["match_radius_arcsec"]), jd0)
        zc, _ = I.psf_screen(zc, p)
        nights = prepare.ztf_nights(zc)
        s = I.band_series(nights, "r")
        if len(s) < p["data"]["min_nights_per_band"]:
            continue
        m = I.series_metrics(s, p, with_predictive=True)
        out.append({"source_id": r["source_id"], "status": "ok", "g": r["phot_g_mean_mag"], "bp_rp": r["bp_rp"],
                    **I.scalars(m, p)})
        if ctx:
            ctx.checkpoint()
            ctx.progress(0.9 + 0.08 * (i + 1) / max(len(rows), 1), f"{code}: control metrics {i + 1}/{len(rows)}")
    return {"status": "computed", "n": sum(1 for o in out if o["status"] == "ok"), "stars": out,
            "note": "descriptive only: information metrics depend on amplitude and star type (SOLARIS R8)"}


@job_type("information", "Information layer (secondary, exploratory)",
          "SOLARIS information metrics on ZTF and WISE with a frozen secondary protocol: admissibility of each "
          "estimator, matched OU null and signal recovery in the real sampling (synthetic), target metrics, "
          "most unusual season, control pool, BH FDR. Exploratory; does not change the primary test.")
def job_information(ctx, params):
    fr = protocol.freeze("secondary")
    sha, p, kind = protocol.active("secondary")
    ctx.log(f"Secondary protocol frozen: {sha[:12]} (exploratory)")
    codes = params.get("targets") or config.load_settings()["targets"]
    rec = p["simulation"]["recovery"]
    out = {}
    for ci, code in enumerate(codes):
        ctx.checkpoint()
        d = idir(code, sha)
        nights, wise, excluded = _inputs(code, p)
        res = {"code": code, "secondary_protocol_sha": sha, "protocol_kind": kind, "code_sha": protocol.code_sha(),
               "created_utc": _utc(), "bands": {}, "wise": None, "exploratory": True}
        res["psf_excluded"] = excluded
        if nights is None:
            res["status"] = "no data"
            archive.write_json_atomic(d / "information.json", res)
            out[code] = "no data"
            continue
        # 1. null and recovery (synthetic), from each band's marginal OU fit
        series, fits = {}, {}
        for band in p["data"]["bands"]:
            s = I.band_series(nights, band)
            if len(s) < p["data"]["min_nights_per_band"]:
                res["bands"][band] = {"status": "N/A", "reason": f"{len(s)} nights (< {p['data']['min_nights_per_band']})"}
                continue
            series[band] = s
            fits[band] = I.ou_fit(s["t"].to_numpy(float), s["y"].to_numpy(float), s["e"].to_numpy(float))
        rows_path = d / "simulations.jsonl"
        items = []
        for bi, band in enumerate(series):
            seed0 = int(p["simulation"]["seed"]) + 1_000_000 * ci + 100_000 * bi
            for j in range(p["simulation"]["m_null"]):
                items.append((f"info:{code}:{sha[:12]}:{band}:null:{j}", (series[band], fits[band], p, "null", seed0 + j)))
            for ki, kind_ in enumerate(rec["signals"]):
                for j in range(rec["m_per_class"]):
                    items.append((f"info:{code}:{sha[:12]}:{band}:{kind_}:{j}",
                                   (series[band], fits[band], p, kind_, seed0 + 10_000 * (ki + 1) + j)))
        if items:
            ctx.log(f"{code}: {len(items)} synthetic realizations for the information layer")

            def on_result(key, r):
                r["band"] = key.split(":")[3]
                with open(rows_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(experiment._finite(r)) + "\n")
            ctx.map(_sim, items, on_result, label=f"{code} information null")
        rows = []
        if rows_path.exists():
            seen = set()
            for line in rows_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    k = (r["band"], r["kind"], r["seed"])
                    if k not in seen:
                        seen.add(k)
                        rows.append({kk: (np.nan if vv is None else vv) for kk, vv in r.items()})
        # 2. target metrics (first look at the target under this protocol)
        protocol.mark_unblinded(sha, f"job{ctx.job_id}", "secondary")
        for band, s in series.items():
            m = I.series_metrics(s, p, with_predictive=True)
            obs = I.scalars(m, p)
            ev = I.evaluate(obs, [r for r in rows if r["band"] == band], p)
            res["bands"][band] = {"status": "computed", "n_nights": int(len(s)), "ou_fit": fits[band],
                                  "segments": m["_segments"], "metrics": ev, "seasons": m["_seasons"],
                                  "unusual_season": m["_unusual"], "influence": I.leave_one_season_out(s, p),
                                  "null": "matched OU (synthetic)"}
        res["wise"] = I.wise_evaluate(wise, p, int(p["simulation"]["seed"]) + 7 * ci)
        # 3. control pool (descriptive)
        res["controls"] = control_metrics(code, p, ctx) if p["controls"]["use_downloaded_pool"] else None
        res["status"] = "computed" if series else "insufficient data"
        archive.write_json_atomic(d / "information.json", experiment._finite(res))
        ctx.log(f"{code}: information layer {res['status']}")
        out[code] = res["status"]
        ctx.progress((ci + 1) / len(codes), f"{code} done", force=True)
    summary()
    return out


def family(res_by_code: dict) -> dict:
    """All defined p-values of the family: target x instrument/band x metric."""
    pv = {}
    for code, r in res_by_code.items():
        for band, b in (r.get("bands") or {}).items():
            for m, v in (b.get("metrics") or {}).items():
                if v.get("p") is not None:
                    pv[f"{code}|ZTF {band}|{m}"] = v["p"]
        for band, b in (r.get("wise") or {}).items():
            for m, v in b.items():
                if not m.startswith("_") and isinstance(v, dict) and v.get("p") is not None:
                    pv[f"{code}|WISE {band}|{m}"] = v["p"]
    return pv


def load(code: str, sha: str | None = None) -> dict | None:
    if sha is None:
        try:
            sha = protocol.active("secondary")[0]
        except RuntimeError:
            return None
    return experiment._read_json(config.RESULTS_DIR / "information" / code / sha[:16] / "information.json")


def summary() -> dict:
    try:
        sha, p, kind = protocol.active("secondary")
    except RuntimeError:
        return {"status": "secondary protocol not frozen"}
    res = {t["code"]: load(t["code"], sha) or {"status": "not run"} for t in targets.ordered()}
    pv = family(res)
    q = I.bh(pv)
    hits = sorted([{"test": k, "p": pv[k], "q": q[k]} for k in q if q[k] <= p["inference"]["q"]], key=lambda x: x["q"])
    s = {"secondary_protocol_sha": sha, "kind": kind, "family_size": len(pv), "q_threshold": p["inference"]["q"],
         "tests": [{"test": k, "p": pv[k], "q": q.get(k)} for k in sorted(pv)], "significant_after_fdr": hits,
         "targets": {c: r.get("status") for c, r in res.items()}, "built_utc": _utc(),
         "note": "Exploratory. A metric that differs from a linear Gaussian (OU) null shows non-linear, non-Gaussian or "
                 "time-asymmetric variability; it does not identify a cause and says nothing about life or technology."}
    archive.write_json_atomic(config.RESULTS_DIR / "information" / "summary.json", experiment._finite(s))
    return s

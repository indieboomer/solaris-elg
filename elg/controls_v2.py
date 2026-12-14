"""Controls v2 (0.5.0, protocol ``controls_v2.yaml``): variability-matched control stars.

ELG-4 is far more variable than stars of its colour, magnitude and distance in its 5-degree
field, so the 0.2.0 controls (1 of 50 kept) cannot answer the primary question. Here the Gaia
DR3 variability index sqrt(n_obs)/(flux/error) selects candidates of similar variability from
the whole ZTF sky (|b| cut, Dec >= -28 deg), queried as overlapping cones. Every candidate gets
the identical frozen forecast test; lost candidates are listed with their reason.

The target's Δ comes from the same sections as the primary protocol (copied verbatim, tested),
so it is the confirmatory number; this is a re-analysis, labelled exploratory.
"""
from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd

from . import analysis, archive, config, controls, experiment, forecast, protocol, sky, sources, targets
from .jobs import job_type

WHICH = "controls_v2"
COLS = ("source_id, ra, dec, ref_epoch, pmra, pmdec, parallax, phot_g_mean_mag, bp_rp, ruwe, l, b, ecl_lat, "
        "phot_g_n_obs, phot_g_mean_flux_over_error")
VAR = "SQRT(phot_g_n_obs)/phot_g_mean_flux_over_error"


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def vdir(code: str, sha: str):
    d = config.RESULTS_DIR / "controls_v2" / code / sha[:16]
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ sky tiling -------------
def _unit(ra, dec):
    ra, dec = np.radians(ra), np.radians(dec)
    return np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)], axis=-1)


def region_samples(scope: dict, step: float = 1.5) -> np.ndarray:
    """(ra, dec) points every ``step`` degrees inside the region (Dec and |b| limits)."""
    dec = np.arange(scope["dec_min"], 90.0, step)
    pts = []
    for d in dec:
        n = max(1, int(round(360 * math.cos(math.radians(d)) / step)))
        ra = np.arange(n) * 360.0 / n
        pts.append(np.column_stack([ra, np.full(n, d)]))
    pts = np.vstack(pts)
    return pts[np.abs(_gal_b(pts)) >= scope["abs_b_min"]]


def _gal_b(pts):
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    return SkyCoord(pts[:, 0] * u.deg, pts[:, 1] * u.deg).galactic.b.deg


def tiles(scope: dict, radius: float) -> list[tuple[float, float]]:
    """Deterministic cone centres covering the region: a Fibonacci grid, made denser until every
    sample point lies within radius - 1 deg of a centre. Centres closer to the Galactic plane than
    |b| = abs_b_min - 4 deg are not used (they would scan dense fields outside the region); centres
    touching no sample are dropped."""
    s = _unit(*region_samples(scope).T)
    for n in range(40, 2000, 10):
        k = np.arange(n) + 0.5
        dec = np.degrees(np.arcsin(1 - 2 * k / n))
        ra = (np.degrees(np.pi * (1 + 5 ** 0.5) * k)) % 360
        ok = (np.abs(_gal_b(np.column_stack([ra, dec]))) >= scope["abs_b_min"] - 4.0) & (dec >= scope["dec_min"] - radius)
        ra, dec = ra[ok], dec[ok]
        c = _unit(ra, dec)
        ang = np.degrees(np.arccos(np.clip(s @ c.T, -1, 1)))
        if ang.min(axis=1).max() <= radius - 1.0:
            used = ang.min(axis=0) <= radius
            return [(round(float(a), 4), round(float(b), 4)) for a, b in zip(ra[used], dec[used])]
    raise RuntimeError("sky tiling did not converge")


# ------------------------------------------------------------------ candidates -------------
def target_row(code: str) -> dict:
    """Gaia DR3 row of the target with the variability index (IRSA, cached)."""
    g = experiment.gaia_info(code)
    if not g or g.get("status") != "ok":
        raise RuntimeError(f"{code}: no Gaia match")
    m = g["match"]
    q = (f"SELECT {COLS} FROM gaia_dr3_source WHERE "
         f"CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{m['ra']},{m['dec']},{3 / 3600}))=1")
    df, _ = sources.tap("gaia_controls_v2", sources.IRSA_TAP, q, code, release="IRSA DR3")
    df["source_id"] = df["source_id"].astype(str)
    hit = df[df["source_id"] == str(m["source_id"])]
    if hit.empty:
        hit = df.iloc[(df["phot_g_mean_mag"] - m["phot_g_mean_mag"]).abs().argsort()[:1]]
    r = hit.iloc[0].to_dict()
    r["variability_index"] = math.sqrt(r["phot_g_n_obs"]) / r["phot_g_mean_flux_over_error"]
    return r


def candidates(code: str, p: dict, scope_name: str, ctx=None) -> tuple[pd.DataFrame, dict, list]:
    c = p["controls"]
    m, scope = c["match"], c["sky"][scope_name]
    t = target_row(code)
    v, ratio = t["variability_index"], m["variability_ratio_max"]
    lo_c, hi_c = t["bp_rp"] + m["bp_rp_window"][0], t["bp_rp"] + m["bp_rp_window"][1]
    cuts = (f"dec >= {scope['dec_min']} AND ABS(b) >= {scope['abs_b_min']} "
            f"AND phot_g_mean_mag BETWEEN {t['phot_g_mean_mag'] - m['g_mag_tolerance']:.3f} AND {t['phot_g_mean_mag'] + m['g_mag_tolerance']:.3f} "
            f"AND bp_rp BETWEEN {lo_c:.3f} AND {hi_c:.3f} AND parallax >= {m['min_parallax_over_target'] * t['parallax']:.4f} "
            f"AND ruwe < {m['max_ruwe']} AND phot_g_mean_flux_over_error > 0 "
            f"AND {VAR} BETWEEN {v / ratio:.5f} AND {v * ratio:.5f}")
    centres = tiles(scope, c["sky"]["tile_radius_deg"])
    def cone(ra, dec, r):
        q = f"SELECT {COLS} FROM gaia_dr3_source WHERE CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra},{dec},{r}))=1 AND {cuts}"
        return sources.tap("gaia_controls_v2", sources.IRSA_TAP, q, code, release="IRSA DR3 (controls v2 sky)", timeout=900)[0]

    def one(i, ra, dec, r=None, depth=0):
        """One tile; a tile the archive cannot finish is replaced by 7 cones of radius 0.55 r that
        cover it (centre + 6 at 0.866 r), down to two levels. The cuts define the candidates, so the
        union is the same set."""
        r = r or c["sky"]["tile_radius_deg"]
        err = None
        for attempt in range(2):
            try:
                return cone(ra, dec, r)
            except archive.ArchiveError as exc:
                err = str(exc)[:200]
                time.sleep(10 * (attempt + 1))
        if depth >= 2:
            raise RuntimeError(f"{code}: Gaia tile {i + 1}/{len(centres)} failed after splitting ({err}); run the job again to resume")
        subs = [(ra, dec)]
        for k in range(6):
            pa = math.radians(60 * k)
            d = math.radians(0.866 * r)
            d0, r0 = math.radians(dec), math.radians(ra)
            d1 = math.asin(math.sin(d0) * math.cos(d) + math.cos(d0) * math.sin(d) * math.cos(pa))
            r1 = r0 + math.atan2(math.sin(pa) * math.sin(d) * math.cos(d0), math.cos(d) - math.sin(d0) * math.sin(d1))
            subs.append((round(math.degrees(r1) % 360, 4), round(math.degrees(d1), 4)))
        out = [one(i, a, b, round(0.55 * r, 4), depth + 1) for a, b in subs]
        return pd.concat(out, ignore_index=True)

    parts, log = [None] * len(centres), [None] * len(centres)
    with ThreadPoolExecutor(3) as ex:          # order of completion does not matter: tiles are re-ordered below
        futs = {ex.submit(one, i, ra, dec): i for i, (ra, dec) in enumerate(centres)}
        for k, f in enumerate(as_completed(futs)):
            i = futs[f]
            parts[i] = f.result()
            log[i] = {"tile": i, "ra": centres[i][0], "dec": centres[i][1], "n": len(parts[i])}
            if ctx:
                ctx.checkpoint()
                ctx.progress(0.05 * (k + 1) / len(centres), f"{code} controls v2: Gaia sky tiles {k + 1}/{len(centres)}", force=True)
    df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLS.split(", "))
    df["source_id"] = df["source_id"].astype(str)
    for col in COLS.split(", "):
        if col != "source_id":
            df[col] = pd.to_numeric(df[col], errors="coerce")   # empty tiles come back without dtypes
    df = df.drop_duplicates("source_id")
    df = df[df["source_id"] != str(t["source_id"])]
    for o in targets.TARGETS.values():
        df = df[sources.sep_arcsec(o["ra"], o["dec"], df["ra"], df["dec"]) > 5.0]
    for o in targets.WITHDRAWN.values():
        pos = sky.designation_position(o["audit_dir"])
        if pos:
            df = df[sources.sep_arcsec(pos[0], pos[1], df["ra"], df["dec"]) > 20.0]
    vi = np.sqrt(df["phot_g_n_obs"].astype(float)) / df["phot_g_mean_flux_over_error"].astype(float)
    z = np.column_stack([np.log(vi / v) / np.log(ratio), (df["phot_g_mean_mag"] - t["phot_g_mean_mag"]) / m["g_mag_tolerance"],
                         (df["bp_rp"] - t["bp_rp"]) / 0.7, np.log(df["parallax"] / t["parallax"])])
    df = df.assign(variability_index=vi, match_distance=np.sqrt((z ** 2).sum(axis=1)), abs_b=df["b"].abs())
    rng = np.random.default_rng(c["seed"])
    df = df.iloc[rng.permutation(len(df))].sort_values("match_distance", kind="stable").reset_index(drop=True)
    return df, t, log


# ------------------------------------------------------------------ evaluation -------------
FEATURES_REQUIRED = ("variability_index", "opt_amp_train", "w2_snr")
FEATURES_REPORTED = ("g", "bp_rp", "parallax", "abs_b", "ecl_lat", "n_test")


def balance(target: dict, kept: pd.DataFrame) -> list[dict]:
    rows = []
    for f in FEATURES_REQUIRED + FEATURES_REPORTED:
        req = f in FEATURES_REQUIRED
        if kept.empty or f not in kept or target.get(f) is None:
            rows.append({"feature": f, "required": req, "target": target.get(f), "inside_5_95": False, "note": "no data"})
            continue
        v = kept[f].dropna().to_numpy(dtype=float)
        lo, hi = (float(np.quantile(v, 0.05)), float(np.quantile(v, 0.95))) if len(v) else (None, None)
        rows.append({"feature": f, "required": req, "target": target[f], "controls_median": float(np.median(v)) if len(v) else None,
                     "controls_q05": lo, "controls_q95": hi, "target_percentile": float(np.mean(v <= target[f])) if len(v) else None,
                     "inside_5_95": bool(len(v) and lo <= target[f] <= hi)})
    return rows


def evaluate(code: str, sha: str, p: dict, scope: str, target_run: dict, t_units: pd.DataFrame, t_nights: pd.DataFrame,
             ctx=None, threads: int = 4) -> dict:
    c = p["controls"]
    s = config.load_settings()
    cand, trow, tile_log = candidates(code, p, scope, ctx)
    n_pool = len(cand)
    rows = cand.head(int(c["n_max_download"])).to_dict("records")
    if ctx:
        ctx.log(f"{code}: {n_pool} Gaia candidates of similar variability in the {scope} sky ({len(tile_log)} tiles); downloading {len(rows)}")
    wise, failed = controls.neowise_batches(code, rows, ctx=ctx) if rows else ({}, {})
    fetched = {}
    with ThreadPoolExecutor(threads) as ex:
        futs = {ex.submit(controls.fetch_control, r): r["source_id"] for r in rows}
        for i, f in enumerate(as_completed(futs)):
            sid = futs[f]
            try:
                fetched[sid] = f.result()
                if sid in wise:
                    fetched[sid]["neowise"] = wise[sid]
            except archive.ArchiveError as exc:
                failed[sid] = str(exc)[:200]
            if ctx:
                ctx.checkpoint()
                ctx.progress(0.3 + 0.6 * (i + 1) / len(rows), f"{code} controls v2: ZTF {i + 1}/{len(rows)}")
    t_amp = controls.training_amplitude(t_units, t_nights, p)
    amax = c["after_download"]["ztf_training_amplitude_ratio_max"]
    kept, lost = [], []
    for r in rows:
        sid = r["source_id"]
        base = {"source_id": sid, "ra": r["ra"], "dec": r["dec"], "variability_index": r["variability_index"]}
        if sid in failed or "neowise" not in fetched.get(sid, {}):
            lost.append({**base, "reason": "archive error: " + failed.get(sid, "NEOWISE missing")})
            continue
        fx = fetched[sid]
        if fx["crowded"]:
            lost.append({**base, "reason": "crowded: Gaia source within 6\" and < 4 mag fainter"})
            continue
        units, nights = controls.control_units(r, fx, p, s)
        for col in ("x", "y", "err", "t_start"):
            if col in units:   # sparse controls can yield all-None (object) columns
                units[col] = pd.to_numeric(units[col], errors="coerce")
        run = forecast.run(units, p, label=sid)
        if run["status"] != "computed":
            lost.append({**base, "reason": "primary test not feasible (optical coverage)"})
            continue
        amp = controls.training_amplitude(units, nights, p)
        if t_amp and amp and not (1 / amax <= amp / t_amp <= amax):
            lost.append({**base, "reason": f"ZTF training amplitude ratio {amp / t_amp:.2f} outside 1/{amax}-{amax}",
                         "delta_descriptive": run["delta"], "opt_amp_train": amp})
            continue
        if t_amp and amp is None:
            lost.append({**base, "reason": "ZTF training amplitude not measurable"})
            continue
        snr = float(np.median(units["y"] / units["err"])) if len(units) else None
        kept.append({**base, "g": r["phot_g_mean_mag"], "bp_rp": r["bp_rp"], "parallax": r["parallax"], "abs_b": abs(r["b"]),
                     "ecl_lat": r["ecl_lat"], "match_distance": r["match_distance"], "opt_amp_train": amp, "w2_snr": snr,
                     "n_test": run["n_test"], "delta": run["delta"], "delta_se": run.get("delta_se"),
                     "mae_difference": run["mae_difference"], "synthetic": False})
    t_snr = float(np.median(t_units["y"] / t_units["err"])) if len(t_units) else None
    tf = {"variability_index": trow["variability_index"], "opt_amp_train": t_amp, "w2_snr": t_snr, "g": trow["phot_g_mean_mag"],
          "bp_rp": trow["bp_rp"], "parallax": trow["parallax"], "abs_b": abs(trow["b"]), "ecl_lat": trow["ecl_lat"],
          "n_test": target_run["n_test"]}
    kd = pd.DataFrame(kept)
    bal = balance(tf, kd)
    exch = bool(kept) and all(b["inside_5_95"] for b in bal if b["required"])
    out = {"code": code, "scope": scope, "protocol_sha": sha, "target_features": tf, "target_delta": target_run["delta"],
           "target_delta_se": target_run.get("delta_se"), "target_n_test": target_run["n_test"],
           "n_pool": n_pool, "n_downloaded": len(rows), "n_kept": len(kept), "controls": kept, "lost": lost,
           "tiles": tile_log, "balance": bal, "exchangeable": exch, "min_controls": c["min_controls"]}
    if kept:
        cd = kd["delta"].to_numpy(dtype=float)
        out["p_controls"] = float((1 + np.sum(cd >= target_run["delta"])) / (1 + len(cd)))
        out["p_resolution"] = 1 / (1 + len(cd))
        out["controls_q95"] = float(np.quantile(cd, 0.95))
        out["controls_median"] = float(np.median(cd))
    out["interpretable"] = bool(kept) and exch and len(kept) >= c["min_controls"]
    out["status"] = "computed"
    out["created_utc"] = _utc()
    out["note"] = ("Controls were forecast with the frozen protocol; no parameter was calibrated on them. "
                   "Re-analysis: the target Δ was known when the protocol was written.")
    archive.write_json_atomic(vdir(code, sha) / f"{scope}.json", experiment._finite(out))
    return out


# ------------------------------------------------------------------ job --------------------
@job_type("controls_v2", "Controls v2 (variability-matched, whole sky)",
          "Re-analysis of the primary test (protocol controls_v2.yaml): control stars of similar Gaia variability from "
          "the whole ZTF sky, the identical frozen forecast test, p against the controls, Holm over 3 targets.")
def job_controls_v2(ctx, params):
    scope = params.get("scope", "standard")
    protocol.freeze(WHICH)
    sha, p, _ = protocol.active(WHICH)
    if scope not in p["controls"]["sky"] or scope == "tile_radius_deg":
        raise RuntimeError(f"unknown scope {scope}")
    ctx.log(f"Controls v2 protocol frozen: {sha[:12]}; scope {scope}")
    codes = params.get("targets") or config.load_settings()["targets"]
    out = {}
    for code in codes:
        ctx.checkpoint()
        try:
            units, nights, _ = analysis.target_inputs(code, p)
        except RuntimeError as exc:
            ctx.log(f"{code}: {exc}")
            out[code] = "no data"
            continue
        tn = experiment.tdir(code) / "ztf_nights.parquet"
        all_nights = pd.read_parquet(tn)
        run = forecast.run(units, p, label=code)
        if run["status"] != "computed":
            ctx.log(f"{code}: primary test not feasible ({run['status']}); no controls needed")
            archive.write_json_atomic(vdir(code, sha) / f"{scope}.json",
                                      {"code": code, "scope": scope, "protocol_sha": sha, "status": "insufficient data", "created_utc": _utc()})
            out[code] = "insufficient data"
            continue
        protocol.mark_unblinded(sha, f"job{ctx.job_id}", WHICH)
        ctx.log(f"{code}: Δ = {run['delta']:+.3f} (same sections as the primary protocol)")
        r = evaluate(code, sha, p, scope, run, units, all_nights, ctx)
        ctx.log(f"{code}: {r['n_kept']} controls kept of {r['n_downloaded']} downloaded (pool {r['n_pool']}); "
                f"p = {r.get('p_controls')}; exchangeable {r['exchangeable']}")
        out[code] = r["n_kept"]
    out["summary"] = summary(scope)
    return out


def load(code: str, scope: str = "standard") -> dict | None:
    try:
        sha = protocol.active(WHICH)[0]
    except RuntimeError:
        return None
    f = config.RESULTS_DIR / "controls_v2" / code / sha[:16] / f"{scope}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def summary(scope: str = "standard") -> dict:
    try:
        sha, p, _ = protocol.active(WHICH)
    except RuntimeError:
        return {"status": "not run"}
    per, pv = [], {}
    for t in targets.ordered():
        r = load(t["code"], scope) or {"status": "not run"}
        rec = {"code": t["code"], "status": r.get("status", "not run"), "delta": r.get("target_delta"),
               "n_kept": r.get("n_kept"), "n_pool": r.get("n_pool"), "p_controls": r.get("p_controls"),
               "exchangeable": r.get("exchangeable"), "interpretable": r.get("interpretable")}
        pv[t["code"]] = r["p_controls"] if r.get("p_controls") is not None and r.get("interpretable") else 1.0
        per.append(rec)
    adj = analysis.holm(pv)
    for r in per:
        r["p_holm"] = adj[r["code"]]
        r["verdict"] = _verdict(r, p)
    s = {"scope": scope, "protocol_sha": sha, "targets": per, "built_utc": _utc(),
         "multiplicity": "Holm over 3 targets; a target without an interpretable comparison keeps p = 1",
         "note": "Re-analysis (exploratory). The confirmatory record of protocol.yaml is not replaced. "
                 "Δ measures predictive information only and says nothing about life or technology."}
    archive.write_json_atomic(config.RESULTS_DIR / "controls_v2" / f"summary-{scope}.json", experiment._finite(s))
    return s


def _verdict(r: dict, p: dict) -> str:
    if r["status"] != "computed":
        return r["status"]
    if not r.get("n_kept"):
        return "no control kept"
    if not r.get("interpretable"):
        why = []
        if not r.get("exchangeable"):
            why.append("not exchangeable on a required feature")
        if (r.get("n_kept") or 0) < p["controls"]["min_controls"]:
            why.append(f"{r['n_kept']} < {p['controls']['min_controls']} controls")
        return "comparison not interpretable: " + "; ".join(why)
    if r["p_holm"] < p["inference"]["alpha"]:
        return f"Δ larger than in variability-matched controls (p = {r['p_controls']:.3f}, Holm {r['p_holm']:.3f}; retrospective)"
    return f"Δ not distinguishable from variability-matched controls (p = {r['p_controls']:.3f})"

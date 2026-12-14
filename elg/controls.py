"""Matched control stars (protocol "controls"): selection, download, identical forecasts.

Selection is deterministic: Gaia DR3 candidates in the target's field that pass the catalogue
tolerances are ranked by their distance to the target in (G, BP-RP, log parallax), ties broken
by a seeded permutation. ``candidate_factor`` x n candidates are downloaded; after download a
control must allow the primary test, be uncrowded and have a training-period optical amplitude
within the protocol ratio. The first n passing controls are kept; the sample is never filled
up with random stars, and every lost candidate is listed with its reason.
"""
from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd

from . import archive, config, experiment, forecast, prepare, sources, targets

GAIA_CTRL_COLS = ("source_id, ra, dec, ref_epoch, pmra, pmdec, parallax, phot_g_mean_mag, phot_bp_mean_mag, "
                  "phot_rp_mean_mag, bp_rp, ruwe, phot_variable_flag")


def cdir(sid: str):
    d = config.TABLES_DIR / "controls" / sid
    d.mkdir(parents=True, exist_ok=True)
    return d


def candidates(target: dict, gaia_match: dict, p: dict, refresh=False) -> pd.DataFrame:
    c = p["controls"]
    m = c["match"]
    g, col, plx = gaia_match["phot_g_mean_mag"], gaia_match["bp_rp"], gaia_match["parallax"]
    q = (f"SELECT {GAIA_CTRL_COLS} FROM gaia_dr3_source WHERE "
         f"CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{target['ra']},{target['dec']},{c['field_radius_deg']}))=1 "
         f"AND phot_g_mean_mag BETWEEN {g - m['g_mag_tolerance']:.3f} AND {g + m['g_mag_tolerance']:.3f} "
         f"AND bp_rp BETWEEN {col - m['bp_rp_tolerance']:.3f} AND {col + m['bp_rp_tolerance']:.3f} "
         f"AND parallax >= {m['min_parallax_over_target'] * plx:.4f} AND ruwe < {m['max_ruwe']}")
    df, e = sources.tap("gaia_controls", sources.IRSA_TAP, q, target["code"], release="IRSA DR3 (controls pool)", refresh=refresh)
    df["source_id"] = df["source_id"].astype(str)
    for t in targets.TARGETS.values():  # exclude targets and their duplicates
        df = df[sources.sep_arcsec(t["ra"], t["dec"], df["ra"], df["dec"]) > 5.0]
    df = df[df["source_id"] != gaia_match["source_id"]]
    z = np.column_stack([(df["phot_g_mean_mag"] - g) / m["g_mag_tolerance"], (df["bp_rp"] - col) / m["bp_rp_tolerance"],
                         np.log(df["parallax"] / plx)])
    df = df.assign(match_distance=np.sqrt((z ** 2).sum(axis=1)),
                   sep_deg=sources.sep_arcsec(target["ra"], target["dec"], df["ra"], df["dec"]) / 3600)
    rng = np.random.default_rng(c["seed"])
    df = df.iloc[rng.permutation(len(df))].sort_values("match_distance", kind="stable").reset_index(drop=True)
    df.attrs["manifest"] = e
    return df


def fetch_control(row: dict) -> dict:
    """Download one control's Gaia 6" crowding cone and ZTF light curve (cached; safe to repeat).
    NEOWISE comes from ``neowise_batches``."""
    sid = row["source_id"]
    code = f"C{sid}"
    out = {"source_id": sid}
    q = (f"SELECT source_id, ra, dec, phot_g_mean_mag FROM gaia_dr3_source WHERE "
         f"CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{row['ra']},{row['dec']},{6 / 3600}))=1")
    nb, _ = sources.tap("gaia_controls", sources.IRSA_TAP, q, code, release="IRSA DR3")
    nb = nb[nb["source_id"].astype(str) != sid]
    out["crowded"] = bool(((nb["phot_g_mean_mag"] - row["phot_g_mean_mag"]) < 4.0).any())
    r2, d2 = _at(row, experiment.SURVEY_EPOCH["ztf"])
    out["ztf"], _ = sources.ztf(code, r2, d2, experiment.QUERY_RADIUS)
    return out


def _at(row: dict, epoch: float) -> tuple[float, float]:
    r, d = sources.propagate(row["ra"], row["dec"], row["pmra"] or 0, row["pmdec"] or 0, row["ref_epoch"], epoch)
    return float(r), float(d)


def neowise_batches(code: str, rows: list[dict], size: int = 25, ctx=None) -> tuple[dict, dict]:
    """NEOWISE exposures of all candidates, ``size`` positions per TAP upload query.
    Returns ({source_id: DataFrame}, {source_id: error})."""
    out, failed = {}, {}
    for k in range(0, len(rows), size):
        chunk = rows[k:k + size]
        pos = [(i, *_at(r, experiment.SURVEY_EPOCH["neowise"])) for i, r in enumerate(chunk)]
        try:
            df, _ = sources.neowise_batch(f"{code}-controls", pos, experiment.QUERY_RADIUS)
        except archive.ArchiveError as exc:
            for r in chunk:
                failed[r["source_id"]] = "NEOWISE batch: " + str(exc)[:180]
            continue
        for i, r in enumerate(chunk):
            out[r["source_id"]] = df[df["cntr_u"] == i].drop(columns=["cntr_u"]).reset_index(drop=True)
        if ctx:
            ctx.checkpoint()
            ctx.progress(0.05 + 0.25 * min(k + size, len(rows)) / len(rows), f"{code} controls: NEOWISE {min(k + size, len(rows))}/{len(rows)}", force=True)
    return out, failed


def control_units(row: dict, fetched: dict, p: dict, settings: dict):
    """Identical preparation as for the targets; returns (units, nights, info)."""
    t = {"code": f"C{row['source_id']}", "ra": row["ra"], "dec": row["dec"]}
    gaia = {"match": {"ra": row["ra"], "dec": row["dec"], "pmra": row["pmra"], "pmdec": row["pmdec"]},
            "ref_epoch": row["ref_epoch"]}
    jd0 = prepare.conjunction_jd0(row["ra"], row["dec"])
    radius = float(settings["match_radius_arcsec"])
    z = fetched["ztf"]
    w = fetched["neowise"]
    if len(z):
        _, zc, _ = prepare.prepare_ztf(z, t, gaia, radius, jd0)
        nights = prepare.ztf_nights(zc)
    else:
        nights = prepare.ztf_nights(pd.DataFrame())
    if len(w):
        _, wc, _ = prepare.prepare_neowise(w, t, gaia, radius, jd0)
    else:
        wc = pd.DataFrame(columns=["t", "instrument"])
    units = forecast.units_from_tables(wc, nights, p)
    return units, nights


def training_amplitude(units: pd.DataFrame, nights: pd.DataFrame, p: dict) -> float | None:
    """Robust relative sd of the ZTF r nights before the first forecast unit (training period only)."""
    use = units[np.isfinite(units["x"])].sort_values("t_start")
    n = p["design"]["min_train_units"]
    if len(use) <= n or nights.empty:
        return None
    cut = float(use.iloc[n]["t_start"])
    r = nights[(nights["band"] == p["data"]["optical_band"]) & (nights["t"] < cut)]
    vals = []
    for _, g in r.groupby("oid"):
        if len(g) >= p["data"]["optical_min_reference_nights"]:
            vals += list(g["flux"] / np.median(g["flux"]) - 1)
    if len(vals) < 5:
        return None
    v = np.asarray(vals)
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def evaluate(code: str, sha: str, p: dict, ctx=None, threads: int = 4) -> dict:
    """Select, download, prepare and forecast the controls of one target."""
    t = targets.get(code)
    s = config.load_settings()
    mode = s.get("mode", "quick")
    n_want = int(p["controls"]["n"][mode])
    g = experiment.gaia_info(code)
    if not g or g.get("status") != "ok":
        raise RuntimeError(f"{code}: no Gaia match, controls cannot be matched")
    cand = candidates(t, g["match"], p)
    n_cand = int(math.ceil(n_want * p["controls"]["candidate_factor"]))
    pool_size = len(cand)
    cand = cand.head(n_cand)
    if ctx:
        ctx.log(f"{code}: {pool_size} Gaia candidates pass the catalogue tolerances; downloading the best {len(cand)}")
    rows = cand.to_dict("records")   # downloads are cached, so a resumed job re-reads them locally
    wise, failed = neowise_batches(code, rows, ctx=ctx)
    fetched = {}
    with ThreadPoolExecutor(threads) as ex:
        futs = {ex.submit(fetch_control, r): r["source_id"] for r in rows}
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
                ctx.progress(0.3 + 0.6 * (i + 1) / len(rows), f"{code} controls: ZTF {i + 1}/{len(rows)}")
    # target's own matched features (training period only)
    tu = pd.read_parquet(experiment.tdir(code) / "wise_clean.parquet")
    tn = pd.read_parquet(experiment.tdir(code) / "ztf_nights.parquet")
    t_units = forecast.units_from_tables(tu, tn, p)
    t_amp = training_amplitude(t_units, tn, p)
    kept, lost = [], []
    m = p["controls"]["match"]
    for r in rows:
        sid = r["source_id"]
        if sid in failed or "neowise" not in fetched.get(sid, {}):
            lost.append({"source_id": sid, "reason": "archive error: " + failed.get(sid, "NEOWISE missing")})
            continue
        fx = fetched[sid]
        if fx["crowded"]:
            lost.append({"source_id": sid, "reason": "crowded: Gaia source within 6\" and < 4 mag fainter"})
            continue
        units, nights = control_units(r, fx, p, s)
        run = forecast.run(units, p, label=sid)
        if run["status"] != "computed":
            lost.append({"source_id": sid, "reason": "primary test not feasible (optical coverage)", "feasibility": run["feasibility"]})
            continue
        amp = training_amplitude(units, nights, p)
        if t_amp and amp and not (1 / m["optical_amplitude_ratio_max"] <= amp / t_amp <= m["optical_amplitude_ratio_max"]):
            lost.append({"source_id": sid, "reason": f"training optical amplitude ratio {amp / t_amp:.2f} outside 1/{m['optical_amplitude_ratio_max']}-{m['optical_amplitude_ratio_max']}",
                         "delta_descriptive": run["delta"], "opt_amp_train": amp})
            continue
        if len(kept) >= n_want:
            lost.append({"source_id": sid, "reason": "not needed (n reached)"})
            continue
        snr = float(np.median(units["y"] / units["err"])) if len(units) else None
        kept.append({"source_id": sid, "ra": r["ra"], "dec": r["dec"], "sep_deg": r["sep_deg"], "g": r["phot_g_mean_mag"],
                     "bp_rp": r["bp_rp"], "parallax": r["parallax"], "match_distance": r["match_distance"],
                     "opt_amp_train": amp, "w2_snr": snr, "n_test": run["n_test"], "delta": run["delta"],
                     "mae_difference": run["mae_difference"], "synthetic": False})
    t_snr = float(np.median(t_units["y"] / t_units["err"])) if len(t_units) else None
    tm = g["match"]
    target_feat = {"g": tm["phot_g_mean_mag"], "bp_rp": tm["bp_rp"], "parallax": tm["parallax"], "opt_amp_train": t_amp,
                   "w2_snr": t_snr, "sep_deg": 0.0}
    balance = balance_table(target_feat, pd.DataFrame(kept))
    out = {"code": code, "protocol_sha": sha, "mode": mode, "n_wanted": n_want, "n_pool": pool_size,
           "n_downloaded": len(fetched), "n_kept": len(kept), "controls": kept, "lost": lost, "balance": balance,
           "exchangeable": bool(kept) and all(b["inside_5_95"] for b in balance if b["feature"] != "sep_deg"),
           "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "note": "Controls were forecast with the frozen protocol; no parameter was calibrated on them."}
    archive.write_json_atomic(results_path(code, sha), experiment._finite(out))
    return out


def balance_table(target: dict, kept: pd.DataFrame) -> list[dict]:
    rows = []
    for f in ("g", "bp_rp", "parallax", "opt_amp_train", "w2_snr", "sep_deg"):
        if kept.empty or f not in kept or target.get(f) is None:
            rows.append({"feature": f, "target": target.get(f), "inside_5_95": False, "note": "no data"})
            continue
        v = kept[f].dropna().to_numpy()
        lo, hi = (float(np.quantile(v, 0.05)), float(np.quantile(v, 0.95))) if len(v) else (None, None)
        rows.append({"feature": f, "target": target[f], "controls_median": float(np.median(v)) if len(v) else None,
                     "controls_q05": lo, "controls_q95": hi, "target_percentile": float(np.mean(v <= target[f])) if len(v) else None,
                     "inside_5_95": bool(len(v) and lo <= target[f] <= hi)})
    return rows


def results_path(code: str, sha: str):
    return config.RESULTS_DIR / "controls" / code / f"{sha}.json"


def load(code: str, sha: str) -> dict | None:
    p = results_path(code, sha)
    return json.loads(p.read_text()) if p.exists() else None

"""Job types of version 0.1.0: audit sync, archive ingestion, offline preparation.

Ingestion is split into resumable units per target and archive; a failing archive is logged
and the other paths continue (re-running the job retries only what is missing, and repeated
requests are served from the local cache).
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from . import archive, audit, config, db, prepare, sources, targets
from .jobs import job_type

QUERY_RADIUS = 5.0           # arcsec, cone around the epoch-propagated position (neighbours kept)
SURVEY_EPOCH = {"ztf": 2021.5, "neowise": 2019.0, "allwise_mep": 2010.5, "allwise": 2010.5}
SOURCES = ("gaia", "ztf", "neowise", "allwise_mep", "allwise")
# rough transfer per target (bytes) for the estimate shown before a run; replaced by the
# measured value from the manifest afterwards
EST_BYTES = {"gaia": 4e3, "ztf": 3.5e5, "neowise": 1.2e5, "allwise_mep": 5e3, "allwise": 3e3, "audit": 1.5e6}


def tdir(code: str):
    d = config.TABLES_DIR / code
    d.mkdir(parents=True, exist_ok=True)
    return d


def rdir(code: str):
    d = config.RESULTS_DIR / code
    d.mkdir(parents=True, exist_ok=True)
    return d


def _read_json(p, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def sources_state(code: str) -> dict:
    return _read_json(rdir(code) / "sources.json", {})


def _set_source(code: str, name: str, entry: dict) -> None:
    s = sources_state(code)
    s[name] = entry
    archive.write_json_atomic(rdir(code) / "sources.json", s)


def gaia_info(code: str) -> dict | None:
    return _read_json(rdir(code) / "gaia.json")


def estimate(codes: list[str]) -> dict:
    per = sum(v for k, v in EST_BYTES.items() if k != "audit")
    return {"targets": codes, "bytes_estimate": int(per * len(codes) + EST_BYTES["audit"]),
            "note": "rough estimate before the first run; the manifest records the measured transfer"}


# --------------------------------------------------------------------- units -----------
def fetch_unit(code: str, name: str, refresh: bool = False) -> dict:
    t = targets.get(code)
    if name == "gaia":
        g = sources.gaia_cone(t, radius_arcsec=15.0, refresh=refresh)
        archive.write_json_atomic(rdir(code) / "gaia.json", g)
        if g["status"] != "ok":
            raise archive.ArchiveError("Gaia unavailable: " + "; ".join(a.get("error", "") for a in g["attempts"]))
        return {"status": "ok", "release": g["release"], "manifest": g["manifest"]}
    g = gaia_info(code) or {}
    ra0, dec0, pmra, pmdec, ep = prepare._gaia_pos(g if g.get("status") == "ok" else None, t)
    ra, dec = sources.propagate(ra0, dec0, pmra, pmdec, ep, SURVEY_EPOCH[name])
    fn = {"ztf": sources.ztf, "neowise": sources.neowise, "allwise_mep": sources.allwise_mep,
          "allwise": sources.allwise_psd}[name]
    df, e = fn(code, float(ra), float(dec), QUERY_RADIUS, refresh=refresh)
    return {"status": "ok", "manifest": e, "n_rows": int(len(df)), "query_center": [float(ra), float(dec)],
            "query_radius_arcsec": QUERY_RADIUS, "position_epoch": SURVEY_EPOCH[name],
            "position_source": "Gaia (proper motion propagated)" if g.get("status") == "ok" else "declared position"}


def _load(entry: dict | None) -> pd.DataFrame | None:
    if not entry or entry.get("status") != "ok":
        return None
    return sources._read(entry["manifest"])


def prepare_target(code: str) -> dict:
    """Build every derived table of a target from the local raw files (works offline)."""
    t = targets.get(code)
    s = config.load_settings()
    radius, gap = float(s["match_radius_arcsec"]), float(s["wise_visit_gap_days"])
    st = sources_state(code)
    g = gaia_info(code)
    gaia_ok = g if (g and g.get("status") == "ok") else None
    ra0, dec0, *_ = prepare._gaia_pos(gaia_ok, t)
    jd0 = prepare.conjunction_jd0(ra0, dec0)
    cuts, blocks = [], []
    out_dir = tdir(code)

    z = _load(st.get("ztf"))
    if z is not None and len(z):
        z_raw, z_clean, c = prepare.prepare_ztf(z, t, gaia_ok, radius, jd0)
        cuts += c
    else:
        z_raw = z_clean = pd.DataFrame(columns=["t", "band", "oid", "night", "flux", "flux_err", "mag", "magerr",
                                                "season", "catflags"])
        blocks.append("no ZTF data")
    nights = prepare.ztf_nights(z_clean)
    nights_raw = prepare.ztf_nights(z_raw) if len(z_raw) else nights

    wr, wc = [], []
    for name, inst in (("allwise_mep", "WISE (AllWISE)"), ("neowise", "NEOWISE")):
        w = _load(st.get(name))
        if w is not None and len(w):
            a, b, c = prepare.prepare_neowise(w, t, gaia_ok, radius, jd0, instrument=inst)
            wr.append(a)
            wc.append(b)
            cuts += c
    w_raw = pd.concat(wr, ignore_index=True).sort_values("t") if wr else pd.DataFrame(columns=["t", "season"])
    w_clean = pd.concat(wc, ignore_index=True).sort_values("t") if wc else pd.DataFrame(columns=["t", "season"])
    if not wr:
        blocks.append("no WISE data")
    visits = pd.concat([prepare.wise_visits(x, gap) for x in wc], ignore_index=True) if wc else prepare.wise_visits(w_clean)
    visits_raw = pd.concat([prepare.wise_visits(x, gap) for x in wr], ignore_index=True) if wr else visits
    def _finish(v):
        if not len(v):
            return v
        v = v.sort_values("t").reset_index(drop=True)
        v["visit"] = np.arange(len(v))
        v["ztf_r_nights_30d_before"] = [prepare.optical_nights_before(nights, ts) for ts in v["t_start"]]
        return v
    visits, visits_raw = _finish(visits), _finish(visits_raw)

    for name, df in (("ztf_raw", z_raw), ("ztf_clean", z_clean), ("ztf_nights", nights), ("ztf_nights_raw", nights_raw),
                     ("wise_raw", w_raw), ("wise_clean", w_clean), ("wise_visits", visits), ("wise_visits_raw", visits_raw)):
        df.reset_index(drop=True).to_parquet(out_dir / f"{name}.parquet", index=False)

    psd = _load(st.get("allwise"))
    sed = sed_points(psd, gaia_ok, t, ra0, dec0)
    ident = identification(gaia_ok, z_raw, w_raw, psd, ra0, dec0, radius)
    if ident["blocks_interpretation"]:
        blocks.append("flux assignment uncertain: " + "; ".join(ident["issues"]))
    counts = prepare.summary_counts(z_raw, z_clean, nights, w_raw, w_clean, visits)
    feas = feasibility(visits)
    if not feas["technical_minimum_met"]:
        blocks.append("insufficient optical coverage for the primary test: " + feas["reason"])
    summary = {"code": code, "built_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "version": config.VERSION, "time_system": "t = BJD_TDB - 2400000.5 (days)",
               "flux_unit": "mJy (ZTF AB 3631 Jy; WISE Vega zero points)",
               "settings": {"match_radius_arcsec": radius, "wise_visit_gap_days": gap,
                            "season_rule": "seasons separated at the target's solar conjunction",
                            "conjunction_jd0": jd0},
               "counts": counts, "feasibility": feas, "cuts": cuts, "gaia": g, "identification": ident, "sed": sed,
               "data_blocks": blocks, "sources": {k: _source_brief(v) for k, v in st.items()}}
    archive.write_json_atomic(rdir(code) / "summary.json", _finite(summary))
    return {"code": code, "ztf_rows": counts["ztf_rows_clean"], "wise_visits": counts["wise_visits"]}


MIN_NIGHTS, MIN_TRAIN, MIN_TEST, MIN_TEST_SEASONS = 3, 6, 4, 2


def feasibility(visits: pd.DataFrame) -> dict:
    """Coverage check of the primary test (brief §3B), on coverage only — no flux value is used.
    A visit is usable when >= 3 distinct ZTF r nights fall in the 30 d before it starts. The
    expanding window needs 6 usable training visits followed by >= 4 forecasts in >= 2 seasons.
    This is the technical minimum; interpretability is decided separately by the power test."""
    nv = visits[visits["instrument"] == "NEOWISE"] if len(visits) else visits
    use = nv[nv["ztf_r_nights_30d_before"] >= MIN_NIGHTS] if len(nv) else nv
    test = use.iloc[MIN_TRAIN:] if len(use) else use
    n_seasons = int(test["season"].nunique()) if len(test) else 0
    ok = len(use) >= MIN_TRAIN + MIN_TEST and len(test) >= MIN_TEST and n_seasons >= MIN_TEST_SEASONS
    reason = "" if ok else (f"{len(use)} of {len(nv)} NEOWISE visits have >= {MIN_NIGHTS} ZTF r nights in the "
                            f"30 d before; {MIN_TRAIN} training + {MIN_TEST} forecasts in >= {MIN_TEST_SEASONS} "
                            f"seasons are required")
    return {"n_visits": int(len(nv)), "n_usable": int(len(use)), "n_forecastable": int(len(test)),
            "forecast_seasons": n_seasons, "technical_minimum_met": bool(ok), "reason": reason,
            "usable_visits": [int(v) for v in use["visit"]] if len(use) else [],
            "rule": f">= {MIN_NIGHTS} distinct ZTF r nights in the 30 d before the visit start; first {MIN_TRAIN} usable "
                    f"visits train, the rest are forecast (>= {MIN_TEST} in >= {MIN_TEST_SEASONS} seasons)",
            "status": "preliminary coverage check; the protocol is frozen in 0.2.0"}


def _source_brief(v):
    m = (v or {}).get("manifest") or {}
    return {"status": (v or {}).get("status"), "error": (v or {}).get("error"), "release": m.get("release"),
            "retrieved_utc": m.get("retrieved_utc"), "sha256": m.get("sha256"), "bytes": m.get("bytes"),
            "n_records": m.get("n_records"), "url": m.get("url"), "query": m.get("query")}


def _finite(o):
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def identification(gaia, z_raw, w_raw, psd, ra0, dec0, radius) -> dict:
    """Cross-match diagnostics. Neighbours inside the WISE beam (~6") or a large match offset
    block the physical interpretation of the flux (recorded, not hidden)."""
    issues = []
    n_nb_6 = 0
    if gaia:
        nb = [n for n in gaia.get("neighbours", []) if n.get("sep_declared_arcsec") is not None]
        n_nb_6 = sum(1 for n in nb if n["sep_declared_arcsec"] <= 6.0)
        bright = [n for n in nb if n["sep_declared_arcsec"] <= 6.0 and n.get("phot_g_mean_mag") is not None
                  and gaia["match"].get("phot_g_mean_mag") is not None
                  and n["phot_g_mean_mag"] - gaia["match"]["phot_g_mean_mag"] < 4.0]
        if bright:
            issues.append(f"{len(bright)} Gaia source(s) within 6\" and < 4 mag fainter (WISE blending)")
        if gaia["match"]["sep_declared_arcsec"] > 1.0:
            issues.append(f"Gaia match {gaia['match']['sep_declared_arcsec']:.2f}\" from the declared position")
    else:
        issues.append("no Gaia astrometry: positions not propagated")
    oids = sorted(z_raw["oid"].unique().tolist()) if len(z_raw) else []
    wsep = float(np.median(w_raw["sep_arcsec"])) if len(w_raw) and "sep_arcsec" in w_raw else None
    nb_flag = None
    if psd is not None and len(psd):
        nb_flag = int(psd.iloc[0]["nb"]) if "nb" in psd else None
        if nb_flag and nb_flag > 1:
            issues.append(f"AllWISE profile fit used {nb_flag} blended components (nb > 1)")
    return {"gaia_neighbours_within_6arcsec": n_nb_6, "ztf_oids": oids, "wise_median_sep_arcsec": wsep,
            "allwise_nb": nb_flag, "issues": issues, "blocks_interpretation": bool(issues and gaia is not None
                                                                                and any("blend" in i or "match" in i for i in issues))}


SED_BANDS = [  # band, wavelength (um), zero point Jy, system
    ("G", 0.622, 3228.75, "Gaia Vega"), ("BP", 0.511, 3552.01, "Gaia Vega"), ("RP", 0.777, 2554.95, "Gaia Vega"),
    ("J", 1.235, 1594.0, "2MASS Vega"), ("H", 1.662, 1024.0, "2MASS Vega"), ("Ks", 2.159, 666.8, "2MASS Vega"),
    ("W1", 3.353, 309.540, "WISE Vega"), ("W2", 4.603, 171.787, "WISE Vega"),
    ("W3", 11.561, 31.674, "WISE Vega"), ("W4", 22.088, 8.363, "WISE Vega"),
]


def sed_points(psd, gaia, t, ra0, dec0) -> list[dict]:
    """Catalogue SED (single-epoch averages): kept apart from the light curves. W3/W4 points
    with ph_qual 'U' are upper limits."""
    vals = {}
    if gaia and gaia.get("match"):
        m = gaia["match"]
        vals.update({"G": (m.get("phot_g_mean_mag"), None, "A"), "BP": (m.get("phot_bp_mean_mag"), None, "A"),
                     "RP": (m.get("phot_rp_mean_mag"), None, "A")})
    if psd is not None and len(psd):
        psd = psd.copy()
        psd["sep"] = sources.sep_arcsec(ra0, dec0, psd["ra"], psd["dec"])
        r = psd.sort_values("sep").iloc[0]
        q = str(r.get("ph_qual", "XXXX"))
        for i, b in enumerate(("w1", "w2", "w3", "w4")):
            vals[b.upper()] = (r[f"{b}mpro"], r[f"{b}sigmpro"], q[i] if i < len(q) else "X")
        for b, col in (("J", "j"), ("H", "h"), ("Ks", "k")):
            vals[b] = (r.get(f"{col}_m_2mass"), r.get(f"{col}_msig_2mass"), "A")
    out = []
    for band, lam, zp, system in SED_BANDS:
        if band not in vals or vals[band][0] is None or not np.isfinite(float(vals[band][0])):
            continue
        mag, err, q = vals[band]
        f = zp * 1e3 * 10 ** (-0.4 * float(mag))
        fe = None if err is None or not np.isfinite(float(err)) else f * prepare.LN10_04 * float(err)
        out.append({"band": band, "wavelength_um": lam, "mag": float(mag), "mag_err": None if fe is None else float(err),
                    "flux_mjy": f, "flux_err_mjy": fe, "nu_fnu_W_m2": f * 1e-29 * 2.998e8 / (lam * 1e-6),
                    "upper_limit": q == "U", "ph_qual": q, "system": system})
    return out


# --------------------------------------------------------------------- jobs ------------
@job_type("audit_sync", "Sync hypothesis source (audit)",
          "Pin the author's repository to a commit SHA and fetch the target folders as data (no code is executed).")
def job_audit(ctx, params):
    r = audit.sync(ctx)
    for ch in r["status_changes"]:
        ctx.log(f"Author status of {ch['code']} changed: {ch['previous']} -> {ch['current']}", "warning")
    ctx.log(f"Audit pinned at {r['sha'][:12]}")
    return r


@job_type("ingest", "Download archives (Gaia, ZTF, WISE)",
          "Gaia astrometry and neighbours, ZTF PSF light curves, NEOWISE and AllWISE single exposures, AllWISE "
          "catalogue photometry; then build the analysis tables. Resumable; failed archives are retried on re-run.")
def job_ingest(ctx, params):
    codes = params.get("targets") or config.load_settings()["targets"]
    refresh = bool(params.get("refresh"))
    est = estimate(codes)
    ctx.log(f"Ingestion of {', '.join(codes)}; estimated transfer {est['bytes_estimate'] / 1e6:.1f} MB")
    done = ctx.done_units()
    steps = [(c, s) for c in codes for s in SOURCES + ("prepare",)]
    failures = []
    if "audit" not in done:
        try:
            audit.sync(ctx)
            ctx.mark_done("audit")
        except archive.ArchiveError as exc:
            ctx.log(f"audit sync failed: {exc}", "warning")
            failures.append("audit")
    for i, (code, name) in enumerate(steps):
        ctx.checkpoint()
        ctx.progress(i / len(steps), f"{code} {name}", force=True)
        key = f"{code}:{name}"
        if key in done:
            continue
        try:
            if name == "prepare":
                r = prepare_target(code)
                ctx.log(f"{code}: {r['ztf_rows']} clean ZTF rows, {r['wise_visits']} WISE visits")
            else:
                entry = fetch_unit(code, name, refresh=refresh)
                _set_source(code, name, entry)
                m = entry.get("manifest") or {}
                ctx.log(f"{code} {name}: {m.get('n_records')} records, {m.get('bytes', 0) / 1e3:.0f} kB"
                        f"{' (' + m['release'] + ')' if m.get('release') else ''}")
            ctx.mark_done(key)
        except archive.ArchiveError as exc:
            _set_source(code, name, {"status": "error", "error": str(exc)[:500],
                                     "time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            ctx.log(f"{code} {name}: archive unavailable ({exc}); continuing with the other paths", "warning")
            failures.append(key)
    with db.conn() as c:
        b = c.execute("SELECT COALESCE(SUM(bytes),0) b FROM archive_requests WHERE from_cache=0 AND status='ok'").fetchone()["b"]
    return {"targets": codes, "failures": failures, "bytes_transferred_total": int(b), "estimate": est}


@job_type("prepare", "Rebuild tables from local data (offline)",
          "Re-run cleaning, nights, visits and seasons from the stored raw archive files; no network access.")
def job_prepare(ctx, params):
    codes = params.get("targets") or config.load_settings()["targets"]
    out = []
    for i, code in enumerate(codes):
        ctx.checkpoint()
        ctx.progress(i / len(codes), f"prepare {code}", force=True)
        out.append(prepare_target(code))
    return {"prepared": out}

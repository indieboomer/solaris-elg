"""SOLARIS-ELG web application: REST API + static observatory front-end.

System/job endpoints adapted from SOLARIS backend/main.py (rev 761754f).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import plotly
import psutil
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from . import analysis, archive, audit, config, controls, controls_v2, db, evidence, experiment, exploratory_jobs, information_jobs, jobs, protocol, sky, targets  # register job types


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    mig = db.init_db()
    db.log(f"SOLARIS-ELG {config.VERSION} started; schema v{mig['from']} -> v{mig['to']}"
           + (f"; backup {mig['backup']}" if mig["backup"] else "") + f"; data dir {config.DATA_DIR}")
    jobs.runner().start()
    yield
    jobs.runner().stop()


app = FastAPI(title="SOLARIS-ELG", version=config.VERSION, lifespan=lifespan)


def _code(code: str) -> dict:
    try:
        return targets.get(code)
    except KeyError:
        raise HTTPException(404, f"unknown target {code}")


# ------------------------------------------------------------------ system ------------
@app.get("/health")
@app.get("/api/health")
def health():
    with db.conn() as c:
        v = db.schema_version(c)
    return {"status": "ok", "version": config.VERSION, "schema_version": v, "time": time.time()}


@app.get("/api/system")
def system():
    du = shutil.disk_usage(config.DATA_DIR)
    s = config.load_settings()
    with db.conn() as c:
        counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
        net = c.execute("SELECT COALESCE(SUM(bytes),0) b, COUNT(*) n FROM archive_requests "
                        "WHERE from_cache=0 AND status='ok'").fetchone()
    return {"version": config.VERSION, "cpu_count": config.cpu_count(), "max_workers": s["max_workers"],
            "cpu_percent": psutil.cpu_percent(interval=None), "memory_percent": psutil.virtual_memory().percent,
            "disk_total": du.total, "disk_free": du.free, "jobs": counts, "current_job": jobs.runner().current,
            "bytes_downloaded": net["b"], "archive_requests": net["n"]}


@app.get("/api/settings")
def get_settings():
    return config.load_settings()


@app.post("/api/settings")
def post_settings(update: dict = Body(...)):
    allowed = {"max_workers", "mode", "targets", "match_radius_arcsec", "wise_visit_gap_days"}
    bad = set(update) - allowed
    if bad:
        raise HTTPException(400, f"not editable: {sorted(bad)}")
    if "targets" in update and not set(update["targets"]) <= set(targets.TARGETS):
        raise HTTPException(400, "unknown target")
    s = config.save_settings(update)
    db.log(f"Settings changed: {update}")
    return s


# ------------------------------------------------------------------ jobs --------------
@app.get("/api/job-types")
def job_types():
    return [{"type": k, "title": v["title"], "description": v["description"]} for k, v in jobs.JOB_TYPES.items()]


@app.get("/api/jobs")
def list_jobs(limit: int = 100):
    return jobs.list_jobs(limit)


@app.post("/api/jobs")
def submit_job(body: dict = Body(...)):
    try:
        jid = jobs.submit(body["type"], body.get("params") or {}, body.get("workers"))
    except KeyError as exc:
        raise HTTPException(400, str(exc))
    return jobs.get(jid)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404)
    return j


@app.post("/api/jobs/{job_id}/{action}")
def job_action(job_id: int, action: str):
    if action not in ("pause", "resume", "cancel", "retry"):
        raise HTTPException(400, "unknown action")
    j = jobs.set_status(job_id, action)
    if not j:
        raise HTTPException(404)
    return j


@app.get("/api/log")
def research_log(limit: int = 200, job_id: int | None = None):
    q, a = "SELECT * FROM research_log", []
    if job_id is not None:
        q, a = q + " WHERE job_id=?", [job_id]
    with db.conn() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY id DESC LIMIT ?", (*a, limit))]


@app.get("/api/estimate")
def transfer_estimate():
    return experiment.estimate(config.load_settings()["targets"])


# ------------------------------------------------------------------ targets -----------
def _summary(code: str) -> dict | None:
    return experiment._read_json(experiment.rdir(code) / "summary.json")


def _card(t: dict, verdicts: dict | None = None) -> dict:
    s = _summary(t["code"])
    st = experiment.sources_state(t["code"])
    c = (s or {}).get("counts") or {}
    a = audit.latest()
    if s is None:
        sci = "no data"
    elif any(b.startswith(("no ", "insufficient")) for b in s.get("data_blocks", [])):
        sci = "insufficient data"
    elif s.get("data_blocks"):
        sci = "identification uncertain"
    else:
        fc = (verdicts or {}).get(t["code"])
        sci = (f"forecast test computed: {fc['verdict']}" if fc and fc.get("status") == "computed"
               else "data ready; forecast test not run yet (Controls & Models)")
    return {"code": t["code"], "gaia_id_declared": t["gaia_id_declared"], "wisea": t["wisea"], "reason": t["reason"],
            "ra": t["ra"], "dec": t["dec"], "has_data": s is not None, "built_utc": (s or {}).get("built_utc"),
            "counts": c, "feasibility": (s or {}).get("feasibility"), "data_blocks": (s or {}).get("data_blocks", []), "scientific_status": sci,
            "sources": {k: {"status": v.get("status"), "error": v.get("error")} for k, v in st.items()},
            "author_status": ((a or {}).get("objects", {}).get(t["code"]) or {}).get("status_author"),
            "independence": "retrospective"}


@app.get("/api/targets")
def list_targets():
    a = audit.latest()
    verdicts = {r["code"]: r for r in analysis.build_summary().get("targets", [])}
    return {"targets": [_card(t, verdicts) for t in targets.ordered()],
            "withdrawn": [{**w, "author_status": ((a or {}).get("objects", {}).get(k) or {}).get("status_author")}
                          for k, w in targets.WITHDRAWN.items()],
            "audit": {"sha": (a or {}).get("sha"), "commit_date": (a or {}).get("commit_date"),
                      "synced_utc": (a or {}).get("synced_utc"), "repo": (a or {}).get("repo"),
                      "status_changes": (a or {}).get("status_changes", [])}}


@app.get("/api/objects/{code}")
def object_detail(code: str):
    t = _code(code)
    s = _summary(t["code"])
    if s is None:
        return {"target": t, "has_data": False}
    try:
        v = pd.read_parquet(experiment.tdir(t["code"]) / "wise_visits.parquet")
        visits = _records(v)
    except (OSError, ValueError):
        visits = []
    return {"target": t, "has_data": True, "summary": s, "visits": visits}


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.replace([np.inf, -np.inf], np.nan).astype(object).where(pd.notna(df), None)
    return df.to_dict("records")


def _cols(df, cols):
    return {c: [None if (isinstance(x, float) and not np.isfinite(x)) else (x.item() if hasattr(x, "item") else x)
                for x in df[c].tolist()] for c in cols if c in df}


@app.get("/api/objects/{code}/lightcurve")
def lightcurve(code: str, version: str = "clean"):
    t = _code(code)
    if version not in ("raw", "clean"):
        raise HTTPException(400, "version must be raw or clean")
    d = experiment.tdir(t["code"])
    try:
        z = pd.read_parquet(d / f"ztf_{version}.parquet")
        n = pd.read_parquet(d / ("ztf_nights.parquet" if version == "clean" else "ztf_nights_raw.parquet"))
        w = pd.read_parquet(d / f"wise_{version}.parquet")
        v = pd.read_parquet(d / ("wise_visits.parquet" if version == "clean" else "wise_visits_raw.parquet"))
    except (OSError, ValueError):
        raise HTTPException(404, "no data for this target yet: run the ingestion")
    ztf = {}
    for (band, oid), g in z.groupby(["band", "oid"]) if len(z) else []:
        ztf[f"{band}|{oid}"] = {"band": band, "oid": str(oid), **_cols(g, ["t", "mag", "magerr", "flux", "flux_err",
                                                                         "catflags", "season", "night"])}
    nights = {}
    for (band, oid), g in n.groupby(["band", "oid"]) if len(n) else []:
        nights[f"{band}|{oid}"] = {"band": band, "oid": str(oid), **_cols(g, ["t", "flux", "flux_err", "n_exp", "night"])}
    wise = {inst: _cols(g, ["t", "w1mpro", "w1sigmpro", "w2mpro", "w2sigmpro", "w1_flux", "w1_flux_err", "w2_flux",
                            "w2_flux_err", "season"]) for inst, g in (w.groupby("instrument") if len(w) else [])}
    s = _summary(t["code"]) or {}
    return {"code": t["code"], "version": version, "time": "BJD_TDB - 2400000.5", "flux_unit": "mJy",
            "ztf": ztf, "ztf_nights": nights, "wise": wise, "visits": _records(v),
            "conjunction_jd0": (s.get("settings") or {}).get("conjunction_jd0")}


@app.get("/api/objects/{code}/visits.csv", response_class=PlainTextResponse)
def visits_csv(code: str):
    t = _code(code)
    try:
        v = pd.read_parquet(experiment.tdir(t["code"]) / "wise_visits.parquet")
    except (OSError, ValueError):
        raise HTTPException(404)
    buf = io.StringIO()
    buf.write(f"# SOLARIS-ELG {config.VERSION} {t['code']} WISE visits (clean); t = BJD_TDB - 2400000.5; flux in mJy\n")
    v.to_csv(buf, index=False)
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={t['code']}_visits.csv"})


@app.get("/api/objects/{code}/evidence")
def object_evidence(code: str):
    return evidence.build(_code(code)["code"])


@app.get("/api/audit")
def audit_latest():
    a = audit.latest()
    if not a:
        return {"synced": False, "history": []}
    slim = {k: v for k, v in a.items() if k != "objects"}
    slim["objects"] = {k: {kk: vv for kk, vv in o.items() if kk != "claims"} for k, o in a["objects"].items()}
    return {"synced": True, **slim, "history": audit.history()}


@app.get("/api/manifest")
def manifest(target: str | None = None, limit: int = 500):
    q, a = "SELECT * FROM archive_requests", []
    if target:
        q, a = q + " WHERE target=?", [target.upper()]
    with db.conn() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY id DESC LIMIT ?", (*a, limit))]


@app.post("/api/import/{code}/{source}")
async def import_file(code: str, source: str, request: Request, release: str = "user import", origin: str = ""):
    """Import an archive export (CSV) when the archive itself is unavailable. The file gets the
    same treatment as a download: read-only raw copy, SHA-256, manifest entry marked 'import'."""
    t = _code(code)
    if source not in ("ztf", "neowise", "allwise_mep", "allwise"):
        raise HTTPException(400, "source must be one of ztf, neowise, allwise_mep, allwise")
    raw = await request.body()
    if not raw:
        raise HTTPException(400, "empty body")
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(400, f"not a CSV table: {exc}")
    need = {"ztf": {"mjd", "mag", "magerr", "filtercode", "oid", "catflags", "ra", "dec", "expid", "limitmag"},
            "neowise": {"mjd", "ra", "dec", "w1mpro", "w1sigmpro", "w2mpro", "w2sigmpro", "qi_fact", "saa_sep",
                        "moon_masked", "cc_flags", "scan_id", "frame_num"},
            "allwise_mep": {"mjd", "ra", "dec", "w1mpro_ep", "w1sigmpro_ep", "w2mpro_ep", "w2sigmpro_ep", "qi_fact",
                            "saa_sep", "moon_masked", "cc_flags", "frame_id"},
            "allwise": {"ra", "dec", "w1mpro", "w2mpro", "w3mpro", "w4mpro", "ph_qual"}}[source]
    missing = need - set(df.columns)
    if missing:
        raise HTTPException(400, f"missing columns: {sorted(missing)}")
    sha = hashlib.sha256(raw).hexdigest()
    path = config.RAW_DIR / source / f"{sha}.csv"
    archive._write_readonly(path, raw)
    entry = {"target": t["code"], "source": source, "release": release, "url": origin or "user upload",
             "query": None, "retrieved_utc": archive._utc(), "sha256": sha, "bytes": len(raw),
             "n_records": int(len(df)), "path": str(path), "status": "ok", "import": True}
    archive._log_request(entry)
    experiment._set_source(t["code"], source, {"status": "ok", "manifest": entry, "n_rows": int(len(df)),
                                               "imported": True})
    db.log(f"{t['code']} {source}: imported {len(df)} rows from a file ({sha[:12]})")
    return {"ok": True, "sha256": sha, "n_rows": int(len(df))}


@app.get("/api/protocol")
def protocol_info():
    text = protocol.current_text()
    sha = protocol.sha_of(text)
    st = protocol.state()
    return {"sha": sha, "text": text, "frozen": any(f["sha"] == sha for f in st["frozen"]),
            "confirmatory": sha == st["confirmatory_sha"] if st["confirmatory_sha"] else None, "state": st,
            "code_sha": protocol.code_sha()}


@app.get("/api/analysis")
def analysis_summary():
    return analysis.build_summary()


@app.get("/api/analysis/{code}")
def analysis_detail(code: str):
    if code not in targets.TARGETS:
        raise HTTPException(404, "unknown target")
    try:
        sha, p, kind = protocol.active()
    except RuntimeError as exc:
        return {"code": code, "status": str(exc)}
    d = analysis.adir(code, sha)
    sim = experiment._read_json(d / "simulations.json")
    fc = experiment._read_json(d / "forecast.json")
    ctl = controls.load(code, sha)
    rows = []
    jl = d / "simulations.jsonl"
    if jl.exists():
        for line in jl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rows.append([r["scenario"], r["f"], r["lag"], r["delta"]])
    return {"code": code, "protocol_sha": sha, "protocol_kind": kind, "simulations": sim, "forecast": fc,
            "controls": ctl, "sim_rows": rows, "sim_rows_columns": ["scenario", "f", "lag", "delta"]}


@app.get("/api/information")
def information_summary():
    s = information_jobs.summary()
    try:
        sha = protocol.active("secondary")[0]
        st = protocol.state("secondary")
    except RuntimeError:
        sha, st = None, protocol.state("secondary")
    return {**s, "secondary_protocol": {"sha": protocol.sha_of(protocol.current_text("secondary")), "frozen_sha": sha,
                                        "state": st, "text": protocol.current_text("secondary")}}


@app.get("/api/information/{code}")
def information_detail(code: str):
    t = _code(code)
    r = information_jobs.load(t["code"])
    return r or {"code": t["code"], "status": "not run"}


@app.get("/api/exploratory")
def exploratory_summary():
    s = exploratory_jobs.summary()
    try:
        sha = protocol.active("exploratory")[0]
    except RuntimeError:
        sha = None
    return {**s, "exploratory_protocol": {"sha": protocol.sha_of(protocol.current_text("exploratory")), "frozen_sha": sha,
                                          "state": protocol.state("exploratory"), "text": protocol.current_text("exploratory")}}


@app.get("/api/controls_v2")
def controls_v2_summary(scope: str = "standard"):
    s = controls_v2.summary(scope)
    try:
        sha = protocol.active("controls_v2")[0]
    except RuntimeError:
        sha = None
    return {**s, "controls_v2_protocol": {"sha": protocol.sha_of(protocol.current_text("controls_v2")), "frozen_sha": sha,
                                          "state": protocol.state("controls_v2"), "text": protocol.current_text("controls_v2")}}


@app.get("/api/controls_v2/{code}")
def controls_v2_detail(code: str, scope: str = "standard"):
    t = _code(code)
    return controls_v2.load(t["code"], scope) or {"code": t["code"], "scope": scope, "status": "not run"}


@app.get("/api/exploratory/{code}")
def exploratory_detail(code: str):
    t = _code(code)
    return exploratory_jobs.load(t["code"]) or {"code": t["code"], "status": "not run"}


@app.get("/api/sky")
def sky_overview():
    return sky.overview()


@app.get("/api/sky/{code}")
def sky_field(code: str):
    return sky.field(_code(code)["code"])


@app.get("/api/docs/{name}", response_class=PlainTextResponse)
def docs(name: str):
    allowed = {"README", "SCIENCE", "RESULTS", "EXPERIMENT_LOG", "PLAN", "PROVENANCE"}
    if name not in allowed:
        raise HTTPException(404)
    p = config.DOCS_DIR / f"{name}.md"
    return PlainTextResponse(p.read_text(encoding="utf-8") if p.exists() else "", media_type="text/markdown")


@app.get("/vendor/plotly.min.js")
def plotly_js():
    return FileResponse(Path(plotly.__file__).parent / "package_data" / "plotly.min.js",
                        media_type="application/javascript")


@app.exception_handler(500)
async def internal_error(request, exc):
    return JSONResponse({"detail": f"internal error: {exc!r}"}, status_code=500)


app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")


def run():
    import uvicorn
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level=os.environ.get("ELG_LOG_LEVEL", "info"))


if __name__ == "__main__":
    run()

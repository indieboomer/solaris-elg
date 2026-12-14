"""Sky map data: the three targets, the withdrawn objects and each target's field.

Everything here is read from local files (target declarations, Gaia results, the controls pool
already downloaded by the controls step); the endpoint never queries an archive. Positions are
real catalogue values; nothing synthetic is ever placed on the map.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
from astropy import units as u
from astropy.coordinates import BarycentricTrueEcliptic, SkyCoord, get_constellation

from . import analysis, config, controls, db, experiment, protocol, sources, targets

# North and south ecliptic poles (ICRS, deg): NEOWISE scans along ecliptic longitude, so the
# number of exposures per visit and per year rises towards the poles.
NEP = (270.0, 66.560708)


def frames(ra: float, dec: float) -> dict:
    c = SkyCoord(ra * u.deg, dec * u.deg, frame="icrs")
    g = c.galactic
    e = c.transform_to(BarycentricTrueEcliptic(equinox="J2000"))
    return {"l": float(g.l.deg), "b": float(g.b.deg), "ecl_lon": float(e.lon.deg), "ecl_lat": float(e.lat.deg),
            "constellation": str(get_constellation(c))}   # IAU boundaries (astropy, offline)


def designation_position(name: str) -> tuple[float, float] | None:
    """Approximate position from an IAU-style designation such as SDSS_J141627+355511
    (hhmmss+ddmmss, truncated: accurate to about 15'' in RA and 1'' in Dec)."""
    m = re.search(r"J(\d{2})(\d{2})(\d{2}(?:\.\d+)?)([+-])(\d{2})(\d{2})(\d{2}(?:\.\d+)?)", name)
    if not m:
        return None
    h, mi, s, sg, d, dm, ds = m.groups()
    ra = 15 * (int(h) + int(mi) / 60 + float(s) / 3600)
    dec = (int(d) + int(dm) / 60 + float(ds) / 3600) * (1 if sg == "+" else -1)
    return ra, dec


def _verdicts() -> dict:
    s = analysis.build_summary()
    return {r["code"]: r for r in s.get("targets", [])}, s.get("protocol_sha")


def pool_table(code: str) -> pd.DataFrame | None:
    """The controls candidate pool exactly as downloaded (latest Gaia pool request for this
    target in the manifest), or None when the controls step has not run."""
    with db.conn() as c:
        r = c.execute("SELECT raw_path FROM archive_requests WHERE source='gaia_controls' AND target=? AND status='ok' "
                      "AND raw_path IS NOT NULL ORDER BY id DESC LIMIT 1", (code,)).fetchone()
    if not r or not Path(r["raw_path"]).exists():
        return None
    try:
        df = pd.read_csv(r["raw_path"], dtype={"source_id": str})
    except (OSError, ValueError):
        return None
    for t in targets.TARGETS.values():   # the raw pool contains the targets themselves; candidates() drops them
        df = df[sources.sep_arcsec(t["ra"], t["dec"], df["ra"], df["dec"]) > 5.0]
    return df[["source_id", "ra", "dec", "phot_g_mean_mag", "bp_rp", "parallax"]]


def _latest_controls(code: str, sha: str | None) -> dict | None:
    if sha:
        c = controls.load(code, sha)
        if c:
            return c
    d = config.RESULTS_DIR / "controls" / code
    files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime) if d.exists() else []
    return controls.load(code, files[-1].stem) if files else None


def _reason_class(reason: str) -> str:
    for key, cls in (("amplitude", "amplitude"), ("feasible", "infeasible"), ("crowded", "crowded"),
                     ("archive", "archive error"), ("not needed", "not needed")):
        if key in reason:
            return cls
    return "other"


def field(code: str) -> dict:
    t = targets.get(code)
    sha = None
    try:
        sha = protocol.active()[0]
    except RuntimeError:
        pass
    g = experiment.gaia_info(code) or {}
    out = {"code": code, "ra": t["ra"], "dec": t["dec"], "gaia_match": None, "neighbours": [], "pool": [],
           "controls_protocol_sha": None, "radius_deg": None}
    if g.get("status") == "ok":
        m = g["match"]
        out["gaia_match"] = {k: m.get(k) for k in ("source_id", "ra", "dec", "ref_epoch", "pmra", "pmdec",
                                                     "phot_g_mean_mag", "bp_rp", "parallax", "sep_declared_arcsec")}
        out["neighbours"] = [{k: n.get(k) for k in ("source_id", "ra", "dec", "phot_g_mean_mag", "bp_rp",
                                                    "sep_declared_arcsec")} for n in g.get("neighbours", [])]
    ctl = _latest_controls(code, sha)
    pool = pool_table(code)
    status = {}
    if ctl:
        out["controls_protocol_sha"] = ctl.get("protocol_sha")
        for c in ctl.get("controls", []):
            status[str(c["source_id"])] = ("kept", "kept", c.get("delta"))
        for c in ctl.get("lost", []):
            status[str(c["source_id"])] = ("lost", _reason_class(c.get("reason", "")), c.get("delta_descriptive"))
        out["n_kept"], out["n_wanted"] = ctl.get("n_kept"), ctl.get("n_wanted")
    if pool is not None:
        try:
            p = protocol.load(out["controls_protocol_sha"]) if out["controls_protocol_sha"] else protocol.load()
        except (OSError, ValueError):
            p = None
        out["radius_deg"] = (p or {}).get("controls", {}).get("field_radius_deg", 5.0)
        for r in pool.itertuples(index=False):
            st = status.get(r.source_id, ("pool", "not downloaded", None))
            out["pool"].append({"source_id": r.source_id, "ra": float(r.ra), "dec": float(r.dec), "g": float(r.phot_g_mean_mag),
                                "bp_rp": float(r.bp_rp), "parallax": float(r.parallax), "state": st[0], "reason": st[1],
                                "delta": st[2]})
    return experiment._finite(out)


def overview() -> dict:
    verdicts, sha = _verdicts()
    rows = []
    for t in targets.ordered():
        s = experiment._read_json(experiment.rdir(t["code"]) / "summary.json") or {}
        g = experiment.gaia_info(t["code"]) or {}
        f = s.get("feasibility") or {}
        v = verdicts.get(t["code"], {})
        rows.append({"code": t["code"], "ra": t["ra"], "dec": t["dec"], **frames(t["ra"], t["dec"]),
                     "wisea": t["wisea"], "reason": t["reason"], "has_data": bool(s),
                     "gaia_g": (g.get("match") or {}).get("phot_g_mean_mag"), "bp_rp": (g.get("match") or {}).get("bp_rp"),
                     "parallax": (g.get("match") or {}).get("parallax"),
                     "n_wise_visits": f.get("n_visits"), "n_forecastable": f.get("n_forecastable"),
                     "status": v.get("status", "not run" if s else "no data"), "verdict": v.get("verdict"),
                     "delta": v.get("delta"), "delta_se": v.get("delta_se")})
    withdrawn = []
    for k, w in targets.WITHDRAWN.items():
        pos = designation_position(w["audit_dir"])
        withdrawn.append({"code": k, "status": w["status_brief"], "designation": w["audit_dir"],
                          **({"ra": pos[0], "dec": pos[1], **frames(*pos), "position_note":
                              "approximate, from the designation (truncated sexagesimal)"} if pos else {})})
    return experiment._finite({"targets": rows, "withdrawn": withdrawn, "protocol_sha": sha,
                               "survey_limits": {"ztf_dec_min": -30.0, "nep": NEP},
                               "note": "Real catalogue positions only. Declared target positions (J2000) are the author's; "
                                       "the Gaia match is shown in each field."})

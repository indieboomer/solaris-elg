"""Evidence table: author's claim / reproduction on frozen author tables / re-download from the
primary archives / independent data. Version 0.1.0 fills the first three columns for the
counting and identification claims; forecasts (0.2.0) and independent data come later.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import audit, experiment, targets


def _row(claim, author, reproduction, archive_value, independent, status, note=""):
    return {"claim": claim, "author": author, "reproduction": reproduction, "archive": archive_value,
            "independent": independent, "status": status, "note": note}


def compare_visits(author: pd.DataFrame | None, ours: pd.DataFrame) -> dict | None:
    """Match the author's NEOWISE visit table with ours by time (|dt| < 2 d)."""
    if author is None or author.empty or ours.empty:
        return None
    o = ours[ours["instrument"] == "NEOWISE"].copy()
    if o.empty:
        return None
    o_mjd = o["t"].to_numpy()  # BJD_TDB-2400000.5; differs from the author's MJD(UTC) by < 0.01 d
    rows = []
    for _, a in author.iterrows():
        j = int(np.argmin(np.abs(o_mjd - a["mjd"])))
        dt = float(o_mjd[j] - a["mjd"])
        if abs(dt) < 2:
            rows.append({"author_mjd": float(a["mjd"]), "dt_days": dt,
                         "author_n": int(a.get("n_obs", 0)), "ours_n": int(o["n_exp"].iloc[j]),
                         "author_w1": float(a["w1_med"]), "ours_w1": float(o["w1_mag"].iloc[j]),
                         "author_w2": float(a["w2_med"]), "ours_w2": float(o["w2_mag"].iloc[j])})
    if not rows:
        return {"n_author": int(len(author)), "n_ours": int(len(o)), "n_matched": 0}
    d = pd.DataFrame(rows)
    return {"n_author": int(len(author)), "n_ours": int(len(o)), "n_matched": int(len(d)),
            "median_abs_dt_days": float(d["dt_days"].abs().median()),
            "median_dw1_mag": float((d["ours_w1"] - d["author_w1"]).median()),
            "median_dw2_mag": float((d["ours_w2"] - d["author_w2"]).median()),
            "max_abs_dw2_mag": float((d["ours_w2"] - d["author_w2"]).abs().max()),
            "n_exposures_author": int(d["author_n"].sum()), "n_exposures_ours_matched": int(d["ours_n"].sum()),
            "note": "author: median magnitude per visit; ours: inverse-variance mean flux per visit after the "
                    "documented cuts, converted to magnitude", "rows": rows}


def ztf_count_definitions(code: str) -> dict:
    try:
        raw = pd.read_parquet(experiment.tdir(code) / "ztf_raw.parquet")
        clean = pd.read_parquet(experiment.tdir(code) / "ztf_clean.parquet")
    except (OSError, ValueError):
        return {}
    if raw.empty:
        return {}
    ok = raw[raw["catflags"] == 0]
    return {"all rows within 2\"": int(len(raw)),
            "catflags = 0, all filters, all object ids": int(len(ok)),
            "catflags = 0, g + r": int(ok["band"].isin(["g", "r"]).sum()),
            "catflags = 0, r only": int((ok["band"] == "r").sum()),
            "all documented cuts (clean)": int(len(clean))}


def neowise_count_definitions(summary: dict) -> dict:
    """NEOWISE exposure counts after each successive cut (from the recorded cut log)."""
    out, on = {}, False
    for r in summary.get("cuts") or []:
        if r["step"].startswith("NEOWISE:"):
            on = True
            out["returned within 5\" cone"] = r["n_after"]
            continue
        if on and r["step"].endswith("rows returned by the archive"):
            break
        if on:
            out["after: " + r["step"].split(" (")[0]] = r["n_after"]
    return out


def visit_count_sensitivity(code: str, gaps=(1, 5, 30)) -> dict:
    try:
        w = pd.read_parquet(experiment.tdir(code) / "wise_clean.parquet")
    except (OSError, ValueError):
        return {}
    t = np.sort(w.loc[w["instrument"] == "NEOWISE", "t"].to_numpy())
    return {g: int(1 + np.sum(np.diff(t) > g)) if len(t) else 0 for g in gaps}


def build(code: str) -> dict:
    t = targets.get(code)
    a = audit.latest()
    obj = (a or {}).get("objects", {}).get(code, {})
    claims = obj.get("claims") or {}
    p2, nw = claims.get("phase2_verified", {}), claims.get("neowise", {})
    s = experiment._read_json(experiment.rdir(code) / "summary.json") or {}
    c = s.get("counts") or {}
    g = s.get("gaia") or {}
    rows = []

    m = (g or {}).get("match") or {}
    rows.append(_row(
        "Gaia identifier", f"{t['gaia_release_declared']} {t['gaia_id_declared']}", "—",
        (f"{g.get('release')}: nearest source {m.get('source_id')} at {m.get('sep_declared_arcsec', float('nan')):.2f}\""
         if g.get("status") == "ok" else "Gaia unavailable"),
        "—",
        "checked" if g.get("status") == "ok" else "no data",
        ("Same number in the release used" if g.get("declared_id_equals_match") else
         "Declared number not matched in the release used") + "; identifiers are not assumed equal across releases"
        if g.get("status") == "ok" else ""))

    n_ztf_author = p2.get("n_ztf_pts")
    z_alerts = audit.author_table(code, "ztf_alerce_detections.csv")
    defs = ztf_count_definitions(code)
    if n_ztf_author is not None or defs:
        hits = [k for k, v in defs.items() if v == n_ztf_author]
        rows.append(_row(
            "ZTF photometric points", n_ztf_author,
            (f"frozen repository holds only {len(z_alerts)} ALeRCE difference-image alerts, not the PSF light curve"
             if z_alerts is not None else "no ZTF table in the frozen repository"),
            "; ".join(f"{k}: {v}" for k, v in defs.items()) or "no data", "—",
            ("reproduced" if hits else "differs") if n_ztf_author is not None else "—",
            (f"Matches the pre-listed definition '{hits[0]}'. " if hits else "No pre-listed definition matches. ")
            + "Definitions are listed before comparison; none is tuned to the author's number."))

    nw_defs = neowise_count_definitions(s)
    if nw or nw_defs:
        hits = [k for k, v in nw_defs.items() if v == nw.get("n_epochs")]
        rows.append(_row("NEOWISE single exposures", nw.get("n_epochs"), "—",
                         "; ".join(f"{k}: {v}" for k, v in nw_defs.items()) or "no data", "—",
                         ("reproduced" if hits else "differs") if nw.get("n_epochs") is not None else "—",
                         f"Matches '{hits[0]}'." if hits else ""))
        gaps = visit_count_sensitivity(code)
        nv = (c.get("wise_visits_by_instrument") or {}).get("NEOWISE")
        rows.append(_row("NEOWISE visits", nw.get("n_visits"), "—",
                         f"{nv} with the frozen rule (gap > 1 d); sensitivity: " +
                         ", ".join(f"gap > {g} d: {n}" for g, n in gaps.items()) if nv is not None else "no data", "—",
                         ("matches" if nv == nw.get("n_visits") else "differs: visit definition")
                         if nv is not None and nw.get("n_visits") is not None else "—",
                         "The 1-day rule of the brief is kept for the analysis; the sensitivity row only describes "
                         "how the count depends on the definition."))

    r_author = p2.get("r_ztf_neowise_mag")
    if r_author is not None:
        rows.append(_row(
            "Optical–IR correlation r(ZTF, NEOWISE)", r_author,
            "not reproduced: filter, band, visit definition, pairing window and correlation method are not documented",
            "pending (0.2.0, frozen protocol: forecast test, not a correlation)", "—", "method unknown",
            "The value is not targeted; the primary test is the out-of-sample W2 forecast gain Δ."))

    vis = None
    try:
        ours = pd.read_parquet(experiment.tdir(code) / "wise_visits.parquet")
        vis = compare_visits(audit.author_table(code, "neowise_visits.csv"), ours)
    except (OSError, ValueError):
        pass
    if vis:
        rows.append(_row("NEOWISE visit table (author vs re-download)", f"{vis['n_author']} visits",
                         "—", f"{vis['n_matched']} matched of {vis['n_ours']} ours; median ΔW2 = "
                              f"{vis.get('median_dw2_mag', float('nan')):+.3f} mag", "—",
                         "compared", vis["note"]))
    return {"code": code, "audit_sha": (a or {}).get("sha"), "author_status": obj.get("status_author"),
            "rows": rows, "visit_comparison": vis,
            "independence": "retrospective: the author selected these targets with access to the same ZTF and "
                            "NEOWISE data; no independent observations are available in 0.1.0"}

"""Primary archives: Gaia (astrometry, neighbours), ZTF (IRSA light-curve service),
WISE/NEOWISE single exposures and AllWISE (IRSA TAP).

Each function stores the raw archive response through ``archive.fetch`` (cached, checksummed,
logged) and returns a pandas DataFrame plus the manifest entry. Positions are propagated with
the Gaia proper motion to the epoch of each survey before a cone search, and every returned
row gets its separation from the position propagated to *its own* epoch.
"""
from __future__ import annotations

import io
import math

import numpy as np
import pandas as pd

from . import archive

IRSA_TAP = "https://irsa.ipac.caltech.edu/TAP/sync"
GAIA_ESA_TAP = "https://gea.esac.esa.int/tap-server/tap/sync"
ZTF_LC = "https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves"

MJD_J2000 = 51544.5


def mjd_to_jyear(mjd):
    return 2000.0 + (np.asarray(mjd, dtype=float) - MJD_J2000) / 365.25


def propagate(ra: float, dec: float, pmra: float, pmdec: float, ref_epoch: float, epoch) -> tuple:
    """Linear proper-motion propagation (mas/yr, pmra includes cos dec). Adequate for the
    few-arcsec, decade-scale offsets here; parallax and RV terms are ignored (< 0.01")."""
    dt = np.asarray(epoch, dtype=float) - ref_epoch
    dec2 = dec + (pmdec or 0.0) * dt / 3.6e6
    ra2 = ra + (pmra or 0.0) * dt / 3.6e6 / math.cos(math.radians(dec))
    return ra2, dec2


def sep_arcsec(ra1, dec1, ra2, dec2):
    ra1, dec1, ra2, dec2 = map(lambda a: np.radians(np.asarray(a, dtype=float)), (ra1, dec1, ra2, dec2))
    s = np.sin((dec2 - dec1) / 2) ** 2 + np.cos(dec1) * np.cos(dec2) * np.sin((ra2 - ra1) / 2) ** 2
    return np.degrees(2 * np.arcsin(np.sqrt(s))) * 3600


def _csv(raw: bytes) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(raw), dtype={"source_id": str, "oid": str, "cntr": str, "cc_flags": str,
                                                "moon_masked": str, "ph_qual": str, "source_id_mf": str})


def _read(entry: dict) -> pd.DataFrame:
    with open(entry["path"], "rb") as f:
        return _csv(f.read())


def tap(source: str, url: str, query: str, target: str, release: str, esa: bool = False, refresh=False, timeout: float = 300):
    data = {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": query} if esa else \
        {"QUERY": query, "FORMAT": "csv"}
    e = archive.fetch(source, url, data, target=target, release=release, count=archive.csv_rows, refresh=refresh, timeout=timeout)
    return _read(e), e


# ------------------------------------------------------------------ Gaia ---------------
GAIA_COLS = ("source_id, ra, dec, ref_epoch, pmra, pmdec, parallax, parallax_error, phot_g_mean_mag, "
             "phot_bp_mean_mag, phot_rp_mean_mag, bp_rp, ruwe, phot_variable_flag, "
             "ipd_frac_multi_peak, ipd_gof_harmonic_amplitude, astrometric_excess_noise")


def gaia_cone(target: dict, radius_arcsec: float = 15.0, refresh=False) -> dict:
    """Gaia sources around the declared position. Tries the ESA archive (DR4 when it is served,
    else DR3), falls back to the IRSA copy of DR3. The declared identifier is *looked up*, the
    match is decided by position, and identifiers are never assumed equal across releases."""
    ra, dec, r = target["ra"], target["dec"], radius_arcsec / 3600
    cone = f"1=CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra},{dec},{r}))"
    attempts = []
    for label, url, table, esa in (("ESA DR4", GAIA_ESA_TAP, "gaiadr4.gaia_source", True),
                                   ("ESA DR3", GAIA_ESA_TAP, "gaiadr3.gaia_source", True),
                                   ("IRSA DR3", IRSA_TAP, "gaia_dr3_source", False)):
        try:
            df, e = tap("gaia", url, f"SELECT {GAIA_COLS} FROM {table} WHERE {cone}", target["code"],
                        release=label, esa=esa, refresh=refresh)
            attempts.append({"service": label, "status": "ok", "n": len(df)})
            break
        except archive.ArchiveError as exc:
            attempts.append({"service": label, "status": "error", "error": str(exc)[:300]})
    else:
        return {"status": "unavailable", "attempts": attempts}
    df["source_id"] = df["source_id"].astype(str)
    ep = float(df["ref_epoch"].iloc[0]) if len(df) else 2016.0
    df["sep_declared_arcsec"] = sep_arcsec(ra, dec, df["ra"], df["dec"])
    df = df.sort_values("sep_declared_arcsec").reset_index(drop=True)
    best = df.iloc[0].to_dict() if len(df) else None
    declared_present = bool((df["source_id"] == target["gaia_id_declared"]).any())
    return {"status": "ok", "release": e["release"], "ref_epoch": ep, "attempts": attempts,
            "manifest": e, "match": _clean(best), "declared_id_in_release": declared_present,
            "declared_id_equals_match": bool(best and best["source_id"] == target["gaia_id_declared"]),
            "neighbours": [_clean(r) for r in df.iloc[1:].to_dict("records")]}


def _clean(d):
    if d is None:
        return None
    out = {}
    for k, v in d.items():
        if isinstance(v, (float, np.floating)):
            out[k] = None if not np.isfinite(v) else float(v)
        elif isinstance(v, (np.integer,)):
            out[k] = int(v)
        else:
            out[k] = v
    return out


# ------------------------------------------------------------------ ZTF ----------------
def ztf(target: str, ra: float, dec: float, radius_arcsec: float, refresh=False):
    """All ZTF PSF-photometry rows (every object id, every filter) in the cone. No flag
    filtering here: catflags and the other columns are kept for the cleaning step."""
    data = {"POS": f"CIRCLE {ra:.7f} {dec:.7f} {radius_arcsec / 3600:.7f}", "FORMAT": "csv"}
    url = ZTF_LC + "?" + "&".join(f"{k}={v.replace(' ', '%20')}" for k, v in data.items())
    e = archive.fetch("ztf", url, None, target=target, release="ZTF public DR (current at IRSA)",
                      count=archive.csv_rows, refresh=refresh)
    return _read(e), e


# ------------------------------------------------------------------ WISE ---------------
NEOWISE_COLS = ("source_id, ra, dec, mjd, w1mpro, w1sigmpro, w1snr, w1rchi2, w2mpro, w2sigmpro, w2snr, w2rchi2, "
                "nb, na, w1sat, w2sat, cc_flags, ph_qual, sso_flg, qual_frame, qi_fact, saa_sep, moon_masked, "
                "scan_id, frame_num, allwise_cntr, r_allwise")
MEP_COLS = ("cntr, source_id_mf, ra, dec, mjd, frame_id, nb, na, cc_flags, w1mpro_ep, w1sigmpro_ep, w2mpro_ep, "
            "w2sigmpro_ep, w3mpro_ep, w3sigmpro_ep, w4mpro_ep, w4sigmpro_ep, qi_fact, saa_sep, moon_masked")
PSD_COLS = ("designation, ra, dec, w1mpro, w1sigmpro, w1snr, w2mpro, w2sigmpro, w2snr, w3mpro, w3sigmpro, w3snr, "
            "w4mpro, w4sigmpro, w4snr, cc_flags, ext_flg, var_flg, ph_qual, nb, na, w1sat, w2sat, w3sat, w4sat, "
            "j_m_2mass, j_msig_2mass, h_m_2mass, h_msig_2mass, k_m_2mass, k_msig_2mass")


def _cone(ra, dec, radius_arcsec):
    return f"CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra:.7f},{dec:.7f},{radius_arcsec / 3600:.7f}))=1"


def neowise_batch(label: str, positions: list[tuple[int, float, float]], radius_arcsec: float, refresh=False):
    """NEOWISE single exposures around many positions in one TAP query (uploaded VOTable).
    Returns rows with ``cntr_u`` = the caller's integer id of the position."""
    rows = "".join(f"<TR><TD>{i}</TD><TD>{a:.8f}</TD><TD>{d:.8f}</TD></TR>" for i, a, d in positions)
    vot = ('<?xml version="1.0"?><VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3"><RESOURCE>'
           '<TABLE name="elgpos"><FIELD name="cntr_u" datatype="int"/><FIELD name="ra_u" datatype="double" unit="deg"/>'
           '<FIELD name="dec_u" datatype="double" unit="deg"/><DATA><TABLEDATA>' + rows +
           "</TABLEDATA></DATA></TABLE></RESOURCE></VOTABLE>")
    cols = ", ".join("n." + c.strip() for c in NEOWISE_COLS.split(","))
    q = (f"SELECT u.cntr_u, {cols} FROM TAP_UPLOAD.elgpos AS u, neowiser_p1bs_psd AS n WHERE "
         f"CONTAINS(POINT('ICRS',n.ra,n.dec),CIRCLE('ICRS',u.ra_u,u.dec_u,{radius_arcsec / 3600:.7f}))=1")
    data = {"QUERY": q, "FORMAT": "csv", "LANG": "ADQL", "REQUEST": "doQuery", "UPLOAD": "elgpos,param:elgpos",
            "__files__": {"elgpos": vot}}
    e = archive.fetch("neowise", IRSA_TAP, data, target=label, release="NEOWISE-R single exposures (batch)",
                      count=archive.csv_rows, refresh=refresh, timeout=1800)
    return _read(e), e


def neowise(target: str, ra, dec, radius_arcsec, refresh=False):
    return tap("neowise", IRSA_TAP, f"SELECT {NEOWISE_COLS} FROM neowiser_p1bs_psd WHERE {_cone(ra, dec, radius_arcsec)}",
               target, release="NEOWISE-R single exposure (L1b) source table", refresh=refresh)


def allwise_mep(target: str, ra, dec, radius_arcsec, refresh=False):
    return tap("allwise_mep", IRSA_TAP, f"SELECT {MEP_COLS} FROM allwise_p3as_mep WHERE {_cone(ra, dec, radius_arcsec)}",
               target, release="AllWISE multi-epoch photometry (2010-2011)", refresh=refresh)


def allwise_psd(target: str, ra, dec, radius_arcsec, refresh=False):
    return tap("allwise", IRSA_TAP, f"SELECT {PSD_COLS} FROM allwise_p3as_psd WHERE {_cone(ra, dec, radius_arcsec)}",
               target, release="AllWISE source catalog", refresh=refresh)

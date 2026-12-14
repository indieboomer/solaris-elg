"""From raw archive rows to analysis tables: time, flux, flags, nights, visits, seasons.

* Time: archive MJD (UTC) -> barycentric BJD_TDB, stored as ``t`` = BJD_TDB - 2400000.5 (days).
* Magnitudes are kept; flux is added (ZTF: AB, 3631 Jy; WISE: Vega zero points of
  Wright et al. 2010 / Jarrett et al. 2011) with propagated uncertainty, in mJy.
* Two versions of every table: ``raw`` (only rows outside the match radius removed) and
  ``clean`` (documented flag cuts). Every cut records rows before/after and its reason;
  the cuts are identical for targets and, later, controls.
* ZTF is aggregated per night (Palomar local noon to noon) and per object id (``oid``):
  different oids are different fields/CCDs with their own zero points and are never mixed.
* WISE exposures are grouped into visits (gap > ``wise_visit_gap_days``); exposures within a
  visit are not independent and are never counted as independent forecasts.
* Seasons are delimited by the target's solar conjunction (same rule for all instruments).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .series import Series
from .sources import mjd_to_jyear, propagate, sep_arcsec

WISE_ZP_JY = {"W1": 309.540, "W2": 171.787, "W3": 31.674, "W4": 8.363}
AB_ZP_JY = 3631.0
LN10_04 = 0.4 * math.log(10)
PALOMAR = dict(lon=-116.8650, lat=33.3563, height=1712.0)


def _astropy_offline():
    """Never let astropy reach the network (IERS tables): offline replay must give the same
    numbers. The barycentric correction needs only the leap-second table bundled with ERFA."""
    from astropy.utils import iers
    iers.conf.auto_download = False
    iers.conf.auto_max_age = None


def bjd_tdb(mjd_utc, ra, dec, site: str = "geocenter") -> np.ndarray:
    _astropy_offline()
    from astropy import units as u
    from astropy.coordinates import EarthLocation, SkyCoord
    from astropy.time import Time
    loc = EarthLocation.from_geodetic(PALOMAR["lon"] * u.deg, PALOMAR["lat"] * u.deg, PALOMAR["height"] * u.m) \
        if site == "palomar" else EarthLocation.from_geocentric(0, 0, 0, unit=u.m)
    t = Time(np.asarray(mjd_utc, dtype=float), format="mjd", scale="utc", location=loc)
    ltt = t.light_travel_time(SkyCoord(ra * u.deg, dec * u.deg), kind="barycentric", ephemeris="builtin")
    return (t.tdb + ltt).mjd


def mag_to_mjy(mag, err, zp_jy):
    f = zp_jy * 1e3 * 10 ** (-0.4 * np.asarray(mag, dtype=float))
    return f, f * LN10_04 * np.asarray(err, dtype=float)


def conjunction_jd0(ra: float, dec: float) -> float:
    """A Julian date of solar conjunction with the target (season boundary)."""
    from astropy import units as u
    from astropy.coordinates import BarycentricTrueEcliptic, SkyCoord
    lam = SkyCoord(ra * u.deg, dec * u.deg).transform_to(BarycentricTrueEcliptic()).lon.deg
    d = ((lam - 280.460) % 360.0) / 0.9856474   # mean solar longitude L = 280.46 + 0.9856474 (JD - 2451545)
    return 2451545.0 + d


def season_of(t_mjd, jd0: float) -> np.ndarray:
    """Season label = calendar year (decimal-year floor) of the opposition inside the season."""
    k = np.floor((np.asarray(t_mjd, dtype=float) + 2400000.5 - jd0) / 365.2422)
    mid_jd = jd0 + (k + 0.5) * 365.2422
    return np.floor(2000.0 + (mid_jd - 2451545.0) / 365.25).astype(int)


class CutLog:
    def __init__(self, n0: int, what: str):
        self.rows = [{"step": f"{what}: rows returned by the archive", "n_before": n0, "n_after": n0, "removed": 0}]

    def cut(self, df: pd.DataFrame, mask, reason: str) -> pd.DataFrame:
        n0 = len(df)
        out = df[np.asarray(mask, dtype=bool)]
        self.rows.append({"step": reason, "n_before": n0, "n_after": len(out), "removed": n0 - len(out)})
        return out


def _gaia_pos(gaia: dict | None, target: dict):
    m = (gaia or {}).get("match")
    if m and m.get("ra") is not None:
        return m["ra"], m["dec"], m.get("pmra") or 0.0, m.get("pmdec") or 0.0, (gaia.get("ref_epoch") or 2016.0)
    return target["ra"], target["dec"], 0.0, 0.0, 2016.0


# --------------------------------------------------------------------- ZTF -------------
def prepare_ztf(df: pd.DataFrame, target: dict, gaia: dict | None, radius: float, jd0: float):
    ra0, dec0, pmra, pmdec, ep = _gaia_pos(gaia, target)
    log = CutLog(len(df), "ZTF")
    df = df.copy()
    df["oid"] = df["oid"].astype(str)
    df["band"] = df["filtercode"].str.replace("z", "", regex=False)
    pra, pdec = propagate(ra0, dec0, pmra, pmdec, ep, mjd_to_jyear(df["mjd"]))
    df["sep_arcsec"] = sep_arcsec(pra, pdec, df["ra"], df["dec"])
    df = log.cut(df, df["sep_arcsec"] <= radius, f"separation from proper-motion-propagated Gaia position <= {radius}\"")
    df = log.cut(df, ~df.duplicated(["oid", "expid"]), "duplicate (oid, expid) rows removed")
    df["t"] = bjd_tdb(df["mjd"], ra0, dec0, site="palomar")
    df["flux"], df["flux_err"] = mag_to_mjy(df["mag"], df["magerr"], AB_ZP_JY)
    df["night"] = np.floor(df["mjd"] - 0.8333).astype(int)  # Palomar local noon ~ 20:00 UTC
    df["season"] = season_of(df["t"], jd0)
    df["instrument"] = "ZTF"
    raw = df.sort_values("t").reset_index(drop=True)
    clean = log.cut(raw, raw["catflags"] == 0, "catflags != 0 (bad photometry/image flags)")
    clean = log.cut(clean, np.isfinite(clean["magerr"]) & (clean["magerr"] > 0), "missing magnitude error")
    clean = log.cut(clean, clean["mag"] < clean["limitmag"], "fainter than the image limiting magnitude")
    return raw, clean.reset_index(drop=True), log.rows


def ztf_nights(df: pd.DataFrame) -> pd.DataFrame:
    """Nightly aggregates per band and oid (inverse-variance weighted flux)."""
    if df.empty:
        return pd.DataFrame(columns=["band", "oid", "night", "t", "flux", "flux_err", "n_exp", "season"])
    w = 1.0 / df["flux_err"] ** 2
    g = df.assign(w=w, wf=w * df["flux"], wt=w * df["t"]).groupby(["band", "oid", "night"])
    out = g.agg(n_exp=("flux", "size"), sw=("w", "sum"), swf=("wf", "sum"), swt=("wt", "sum"),
                season=("season", "first"), mag_med=("mag", "median")).reset_index()
    out["flux"] = out["swf"] / out["sw"]
    out["flux_err"] = 1.0 / np.sqrt(out["sw"])
    out["t"] = out["swt"] / out["sw"]
    return out.drop(columns=["sw", "swf", "swt"]).sort_values("t").reset_index(drop=True)


# --------------------------------------------------------------------- WISE ------------
def prepare_neowise(df: pd.DataFrame, target: dict, gaia: dict | None, radius: float, jd0: float,
                    instrument: str = "NEOWISE"):
    ra0, dec0, pmra, pmdec, ep = _gaia_pos(gaia, target)
    log = CutLog(len(df), instrument)
    df = df.copy()
    if "w1mpro_ep" in df:  # AllWISE multi-epoch table -> same column names
        df = df.rename(columns={"w1mpro_ep": "w1mpro", "w1sigmpro_ep": "w1sigmpro",
                                "w2mpro_ep": "w2mpro", "w2sigmpro_ep": "w2sigmpro"})
    pra, pdec = propagate(ra0, dec0, pmra, pmdec, ep, mjd_to_jyear(df["mjd"]))
    df["sep_arcsec"] = sep_arcsec(pra, pdec, df["ra"], df["dec"])
    df = log.cut(df, df["sep_arcsec"] <= radius, f"separation from proper-motion-propagated Gaia position <= {radius}\"")
    key = ["scan_id", "frame_num"] if "scan_id" in df else ["frame_id"]
    df = log.cut(df, ~df.duplicated(key + ["mjd"]), "duplicate exposure rows removed")
    df["t"] = bjd_tdb(df["mjd"], ra0, dec0)
    df["season"] = season_of(df["t"], jd0)
    df["instrument"] = instrument
    for b in ("w1", "w2"):
        df[f"{b}_flux"], df[f"{b}_flux_err"] = mag_to_mjy(df[f"{b}mpro"], df[f"{b}sigmpro"], WISE_ZP_JY[b.upper()])
    raw = df.sort_values("t").reset_index(drop=True)
    c = raw
    if "qual_frame" in c:
        c = log.cut(c, c["qual_frame"] > 0, "qual_frame == 0 (poor frame quality)")
    c = log.cut(c, c["qi_fact"] > 0, "qi_fact == 0 (poor image quality)")
    c = log.cut(c, c["saa_sep"] > 0, "saa_sep <= 0 (inside the South Atlantic Anomaly)")
    c = log.cut(c, c["moon_masked"].astype(str).str.zfill(2).str[:2] == "00", "moon_masked (W1/W2 moon contamination)")
    cc = c["cc_flags"].astype(str).str.ljust(2, "0")
    c = log.cut(c, (cc.str[0] == "0") & (cc.str[1] == "0"), "cc_flags W1/W2 != 0 (artefact: diffraction, ghost, halo, latent)")
    c = log.cut(c, np.isfinite(c["w1sigmpro"]) & np.isfinite(c["w2sigmpro"]), "W1 or W2 without uncertainty (upper limit / non-detection)")
    return raw, c.reset_index(drop=True), log.rows


def wise_visits(df: pd.DataFrame, gap_days: float = 1.0) -> pd.DataFrame:
    """Group exposures into visits; per visit mean flux (inverse variance), standard error
    from the scatter and from the formal errors (the larger is used), exposures, duration."""
    cols = ["visit", "instrument", "t_start", "t_end", "t", "n_exp", "season"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    d = df.sort_values("t").reset_index(drop=True)
    vid = np.concatenate([[0], np.cumsum(np.diff(d["t"].to_numpy()) > gap_days)])
    d["visit"] = vid
    rows = []
    for v, g in d.groupby("visit"):
        r = {"visit": int(v), "instrument": g["instrument"].iloc[0], "t_start": g["t"].min(), "t_end": g["t"].max(),
             "t": g["t"].mean(), "n_exp": len(g), "season": int(g["season"].iloc[0])}
        for b in ("w1", "w2"):
            f, e = g[f"{b}_flux"].to_numpy(), g[f"{b}_flux_err"].to_numpy()
            ok = np.isfinite(f) & np.isfinite(e) & (e > 0)
            f, e = f[ok], e[ok]
            if len(f) == 0:
                r.update({f"{b}_flux": np.nan, f"{b}_flux_err": np.nan, f"{b}_mag": np.nan, f"{b}_n": 0})
                continue
            w = 1 / e ** 2
            mean = float(np.sum(w * f) / np.sum(w))
            se_formal = float(1 / np.sqrt(np.sum(w)))
            se_scatter = float(np.std(f, ddof=1) / np.sqrt(len(f))) if len(f) > 1 else np.nan
            se = np.nanmax([se_formal, se_scatter])
            r.update({f"{b}_flux": mean, f"{b}_flux_err": se, f"{b}_flux_err_formal": se_formal,
                      f"{b}_flux_err_scatter": se_scatter, f"{b}_n": int(len(f)),
                      f"{b}_mag": float(-2.5 * np.log10(mean / (WISE_ZP_JY[b.upper()] * 1e3))),
                      f"{b}_chi2r": float(np.sum(((f - mean) / e) ** 2) / max(1, len(f) - 1))})
        rows.append(r)
    out = pd.DataFrame(rows)
    out["visit"] = np.arange(len(out))
    return out


def optical_nights_before(nights: pd.DataFrame, t_start: float, window: float = 30.0, band: str = "r") -> int:
    """Number of distinct ZTF nights in ``band`` in the ``window`` days before a visit starts
    (coverage diagnostic for the 0.2.0 forecast; nothing is computed from the values here)."""
    if nights.empty:
        return 0
    m = (nights["band"] == band) & (nights["t"] < t_start) & (nights["t"] >= t_start - window)
    return int(nights.loc[m, "night"].nunique())


def summary_counts(ztf_raw, ztf_clean, nights, wise_raw, wise_clean, visits) -> dict:
    def per(df, col):
        return {str(k): int(v) for k, v in df[col].value_counts().sort_index().items()} if len(df) else {}
    return {
        "ztf_rows_raw": int(len(ztf_raw)), "ztf_rows_clean": int(len(ztf_clean)),
        "ztf_rows_raw_by_band": per(ztf_raw, "band"), "ztf_rows_clean_by_band": per(ztf_clean, "band"),
        "ztf_oids": sorted(ztf_raw["oid"].unique().tolist()) if len(ztf_raw) else [],
        "ztf_rows_raw_by_oid": per(ztf_raw, "oid"),
        "ztf_nights_clean_by_band": {str(b): int(g["night"].nunique()) for b, g in nights.groupby("band")} if len(nights) else {},
        "wise_exposures_raw": int(len(wise_raw)), "wise_exposures_clean": int(len(wise_clean)),
        "wise_visits": int(len(visits)),
        "wise_visits_by_instrument": per(visits, "instrument"),
        "seasons_ztf": sorted({int(s) for s in ztf_clean["season"]}) if len(ztf_clean) else [],
        "seasons_wise": sorted({int(s) for s in visits["season"]}) if len(visits) else [],
        "common_span": _common_span(ztf_clean, visits),
    }


def _common_span(z, v):
    if not len(z) or not len(v):
        return None
    a, b = max(z["t"].min(), v["t_start"].min()), min(z["t"].max(), v["t_end"].max())
    return None if a >= b else {"t_start": float(a), "t_end": float(b), "years": float((b - a) / 365.25)}


def to_series(df: pd.DataFrame, target: dict, band: str, flux_col: str, err_col: str, instrument: str,
              version: str) -> Series:
    """SOLARIS Series contract for real data (synthetic=False, process_class='real')."""
    return Series(t=df["t"].to_numpy(), x=df[flux_col].to_numpy(), err=df[err_col].to_numpy(),
                  quality=np.zeros(len(df), dtype=np.int32), name=f"{target['code']} {instrument} {band}",
                  process_class="real", synthetic=False, params={}, seed=None, events=[],
                  meta={"object": target["code"], "band": band, "instrument": instrument, "version": version,
                        "time": "BJD_TDB - 2400000.5 (d)", "unit": "mJy",
                        "season": df["season"].astype(int).tolist() if "season" in df else None})

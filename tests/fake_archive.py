"""Offline stand-in for the archives used in tests. TEST FIXTURE DATA — synthetic, never stored
outside the temporary test volume and never shown as observations."""
from __future__ import annotations

import io
import json
import urllib.parse

import numpy as np
import pandas as pd

from elg import archive, targets

SHA1 = "a" * 40
SHA2 = "b" * 40


class FakeArchive:
    def __init__(self):
        self.calls: list[str] = []
        self.down: set[str] = set()       # services that fail: "ztf", "neowise", "gaia_irsa", "all"
        self.sha = SHA1
        self.status = {"ELG-4": "CANDIDATE (TEST)", "ELG-1": "CANDIDATE (TEST)", "ELG-5": "REVISED (TEST)",
                       "ELG-2": "WITHDRAWN", "ELG-3": "WITHDRAWN"}

    # ---------------------------------------------------------------- dispatch ----
    def __call__(self, url, data=None, timeout=300, tries=4, wait=3.0):
        self.calls.append(url + ("?" + json.dumps(data, sort_keys=True) if data else ""))
        if "all" in self.down:
            raise archive.ArchiveError("network down (test)")
        if "gea.esac.esa.int" in url:
            raise archive.ArchiveError("archive returned an HTML page instead of data: Gaia ESA Archive — Temporarily unavailable")
        if "api.github.com" in url:
            return json.dumps(self.github(url)).encode()
        if "raw.githubusercontent.com" in url:
            return self.raw(url)
        if "nph_light_curves" in url:
            if "ztf" in self.down:
                raise archive.ArchiveError("ZTF service down (test)")
            return self.ztf(url)
        if "irsa.ipac.caltech.edu/TAP" in url:
            q = data["QUERY"]
            if "gaia_dr3_source" in q:
                if "gaia_irsa" in self.down:
                    raise archive.ArchiveError("down (test)")
                return self.gaia(q)
            if "neowiser_p1bs_psd" in q:
                if "neowise" in self.down:
                    raise archive.ArchiveError("NEOWISE down (test)")
                return self.neowise(q)
            if "allwise_p3as_mep" in q:
                return self.mep(q)
            if "allwise_p3as_psd" in q:
                return self.psd(q)
        raise archive.ArchiveError(f"unexpected URL in test: {url}")

    def n_calls(self, needle):
        return sum(needle in c for c in self.calls)

    # ---------------------------------------------------------------- helpers -----
    @staticmethod
    def _target_from_cone(q):
        ra = float(q.split("CIRCLE('ICRS',")[1].split(",")[0])
        return min(targets.TARGETS.values(), key=lambda t: abs(t["ra"] - ra))

    @staticmethod
    def _csv(df):
        b = io.StringIO()
        df.to_csv(b, index=False)
        return b.getvalue().encode()

    # ---------------------------------------------------------------- GitHub ------
    def github(self, url):
        if "/commits/" in url:
            return {"sha": self.sha, "commit": {"committer": {"date": "2026-12-14T05:00:00Z"}, "message": "test commit"}}
        if "/commits?" in url:
            return [{"sha": self.sha, "commit": {"committer": {"date": "2026-12-13T10:00:00Z"}, "message": "audit"}}]
        path = urllib.parse.urlparse(url).path.split("/contents/")[1]
        if path.endswith("/data"):
            return [{"type": "file", "name": n, "path": f"{path}/{n}"} for n in
                    ("summary.json", "neowise_visits.csv", "ztf_alerce_detections.csv")]
        return [{"type": "file", "name": "README.md", "path": f"{path}/README.md"},
                {"type": "file", "name": "cutout.webp", "path": f"{path}/cutout.webp"},
                {"type": "dir", "name": "data", "path": f"{path}/data"}]

    def raw(self, url):
        path = url.split(self.sha + "/")[1]
        code = next((c for c, t in {**targets.TARGETS, **targets.WITHDRAWN}.items() if path.startswith(t["audit_dir"])), None)
        if path.endswith("README.md") and code:
            return f"# {code}\n\n> **[{self.status[code]}]** — test banner\n".encode()
        if path.endswith("summary.json"):
            return json.dumps({"phase2_verified": {"n_ztf_pts": 1470, "r_ztf_neowise_mag": 0.81, "nw_visits": 22},
                               "neowise": {"n_epochs": 306, "n_visits": 22}}).encode()
        if path.endswith("neowise_visits.csv"):
            v = self._visit_times()
            return self._csv(pd.DataFrame({"mjd": v + 0.7, "w1_med": 10.02, "w2_med": 10.0, "n_obs": 12}))
        if path.endswith("ztf_alerce_detections.csv"):
            return b"mjd,year,band,magpsf,sigmapsf,isdiffpos\n58300.1,2018.5,zr,16.3,0.15,-1\n"
        return b"top-level test file\n"

    # ---------------------------------------------------------------- archives ----
    def gaia(self, q):
        t = self._target_from_cone(q)
        return self._csv(pd.DataFrame([
            {"source_id": t["gaia_id_declared"], "ra": t["ra"], "dec": t["dec"], "ref_epoch": 2016.0, "pmra": 36.0,
             "pmdec": -27.7, "parallax": 9.4, "parallax_error": 0.01, "phot_g_mean_mag": 13.4, "phot_bp_mean_mag": 14.2,
             "phot_rp_mean_mag": 12.4, "bp_rp": 1.86, "ruwe": 0.99, "phot_variable_flag": "NOT_AVAILABLE",
             "ipd_frac_multi_peak": 0, "ipd_gof_harmonic_amplitude": 0.01, "astrometric_excess_noise": 0.0},
            {"source_id": "9" * 18, "ra": t["ra"] + 10 / 3600, "dec": t["dec"], "ref_epoch": 2016.0, "pmra": 1.0,
             "pmdec": 1.0, "parallax": 0.2, "parallax_error": 0.1, "phot_g_mean_mag": 20.1, "phot_bp_mean_mag": 20.9,
             "phot_rp_mean_mag": 19.3, "bp_rp": 1.6, "ruwe": 1.0, "phot_variable_flag": "NOT_AVAILABLE",
             "ipd_frac_multi_peak": 0, "ipd_gof_harmonic_amplitude": 0.01, "astrometric_excess_noise": 0.0}]))

    def ztf(self, url):
        pos = urllib.parse.unquote(url.split("POS=")[1].split("&")[0]).split()
        ra, dec = float(pos[1]), float(pos[2])
        rng = np.random.default_rng(1)
        rows = []
        nights = np.concatenate([58300 + np.arange(0, 120, 2), 58665 + np.arange(0, 120, 2), 59030 + np.arange(0, 120, 2)])
        for oid, fc, m0 in (("529215300005110", "zr", 14.10), ("529115300003248", "zg", 14.70)):
            for k, n in enumerate(nights):
                for e in range(2):
                    mjd = n + 0.25 + 0.01 * e
                    rows.append({"oid": oid, "expid": int(n * 10 + e), "hjd": mjd + 2400000.5, "mjd": mjd,
                                 "mag": m0 + 0.01 * rng.standard_normal(), "magerr": 0.011, "catflags": 0,
                                 "filtercode": fc, "ra": ra, "dec": dec, "chi": 1.0, "sharp": 0.0, "filefracday": 0,
                                 "field": 529, "ccdid": 15, "qid": 3, "limitmag": 20.5, "magzp": 26.3, "magzprms": 0.03,
                                 "clrcoeff": -0.03, "clrcounc": 1e-5, "exptime": 30, "airmass": 1.2, "programid": 1})
        rows[5]["catflags"] = 32768           # flagged exposure
        rows.append(dict(rows[7]))            # exact duplicate (oid, expid)
        far = dict(rows[9]); far["ra"] = ra + 4 / 3600; far["expid"] = 1  # outside the 2" match radius
        rows.append(far)
        return self._csv(pd.DataFrame(rows))

    @staticmethod
    def _visit_times():
        return 56700 + 182.6 * np.arange(20)

    def neowise(self, q):
        t = self._target_from_cone(q)
        rows = []
        for v, t0 in enumerate(self._visit_times()):
            for e in range(12):
                rows.append({"source_id": f"{v}x{e}", "ra": t["ra"], "dec": t["dec"], "mjd": t0 + 0.13 * e,
                             "w1mpro": 10.02, "w1sigmpro": 0.02, "w1snr": 50, "w1rchi2": 1, "w2mpro": 10.0, "w2sigmpro": 0.02,
                             "w2snr": 50, "w2rchi2": 1, "nb": 1, "na": 0, "w1sat": 0, "w2sat": 0, "cc_flags": "0000",
                             "ph_qual": "AA", "sso_flg": 0, "qual_frame": 10, "qi_fact": 1.0, "saa_sep": 80,
                             "moon_masked": "00", "scan_id": f"{v:05d}a", "frame_num": e, "allwise_cntr": 1, "r_allwise": 0.1})
        rows[3]["qi_fact"] = 0.0
        rows[4]["moon_masked"] = "11"
        return self._csv(pd.DataFrame(rows))

    def mep(self, q):
        t = self._target_from_cone(q)
        return self._csv(pd.DataFrame([{"cntr": 1, "source_id_mf": "x", "ra": t["ra"], "dec": t["dec"], "mjd": 55350 + 0.13 * e,
                                        "frame_id": f"f{e}", "nb": 1, "na": 0, "cc_flags": "0000", "w1mpro_ep": 10.03,
                                        "w1sigmpro_ep": 0.02, "w2mpro_ep": 10.01, "w2sigmpro_ep": 0.02, "w3mpro_ep": 8.8,
                                        "w3sigmpro_ep": 0.05, "w4mpro_ep": 6.5, "w4sigmpro_ep": 0.1, "qi_fact": 1.0,
                                        "saa_sep": 80, "moon_masked": "0000"} for e in range(12)]))

    def psd(self, q):
        t = self._target_from_cone(q)
        return self._csv(pd.DataFrame([{"designation": "JTEST", "ra": t["ra"], "dec": t["dec"], "w1mpro": 10.03, "w1sigmpro": 0.02,
                                        "w1snr": 50, "w2mpro": 10.0, "w2sigmpro": 0.02, "w2snr": 50, "w3mpro": 8.84,
                                        "w3sigmpro": 0.02, "w3snr": 45, "w4mpro": 8.9, "w4sigmpro": None, "w4snr": 1.2,
                                        "cc_flags": "0000", "ext_flg": 0, "var_flg": "nnnn", "ph_qual": "AAAU", "nb": 1,
                                        "na": 0, "w1sat": 0, "w2sat": 0, "w3sat": 0, "w4sat": 0, "j_m_2mass": 11.07,
                                        "j_msig_2mass": 0.02, "h_m_2mass": 10.39, "h_msig_2mass": 0.03, "k_m_2mass": 10.2,
                                        "k_msig_2mass": 0.02}]))

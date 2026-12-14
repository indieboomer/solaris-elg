"""SOLARIS-ELG 0.1.0 tests. All archive traffic goes to tests/fake_archive.py (offline)."""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import threading
import time

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from elg import archive, audit, config, db, experiment, jobs, prepare, sources, targets
from elg.main import app

from .fake_archive import SHA2, FakeArchive

_REAL_HTTP = archive.http   # captured before the fake replaces it


# a slow, resumable test job for pause / resume / cancel
@jobs.job_type("test_sleep", "test only")
def _sleep_job(ctx, params):
    done = ctx.done_units()
    for i in range(params.get("n", 40)):
        if f"u{i}" in done:
            continue
        ctx.checkpoint()
        time.sleep(0.1)
        ctx.mark_done(f"u{i}")
        ctx.progress((i + 1) / params.get("n", 40), "sleeping")
    return {"ok": True}


@pytest.fixture(scope="module")
def fake():
    f = FakeArchive()
    db.init_db()
    orig = archive.http
    archive.http = f
    yield f
    archive.http = orig


@pytest.fixture(scope="module")
def client(fake):
    with TestClient(app) as c:
        yield c


def wait_for(client, jid, states=("done", "failed", "cancelled"), timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] in states:
            return j
        time.sleep(0.2)
    raise TimeoutError(j)


# ------------------------------------------------------------------ units ------------
def test_proper_motion_propagation():
    ra, dec = sources.propagate(214.14846, 13.99301, 36.0, -27.7, 2016.0, 2026.0)
    dra = (ra - 214.14846) * 3600 * np.cos(np.radians(13.99301))
    ddec = (dec - 13.99301) * 3600
    assert abs(dra - 0.360) < 1e-3 and abs(ddec + 0.277) < 1e-3
    assert abs(sources.sep_arcsec(214.14846, 13.99301, ra, dec) - np.hypot(0.360, 0.277)) < 2e-3


def test_time_system_bjd_tdb():
    mjd = np.array([58300.25, 58483.25])
    t = prepare.bjd_tdb(mjd, 214.14846, 13.99301, site="palomar")
    d = (t - mjd) * 86400
    # TT-UTC = 69.184 s; barycentric light time within +-500 s; values differ half a year apart
    assert np.all(np.abs(d - 69.184) < 505) and abs(d[0] - d[1]) > 100


def test_flux_units():
    f, e = prepare.mag_to_mjy([0.0], [0.1], 309.540)
    assert abs(f[0] - 309540.0) < 1e-6 and abs(e[0] / f[0] - 0.0921) < 1e-3


def test_visits_split_at_gap():
    t = np.concatenate([1000 + 0.13 * np.arange(12), 1182 + 0.13 * np.arange(12), 1184.0 + 0.1 * np.arange(3)])
    df = pd.DataFrame({"t": t, "season": 0, "instrument": "NEOWISE", "w1_flux": 30.0, "w1_flux_err": 0.5,
                       "w2_flux": 20.0, "w2_flux_err": 0.4})
    v = prepare.wise_visits(df, gap_days=1.0)
    assert list(v["n_exp"]) == [12, 15]       # 1183.43 -> 1184.0 is a 0.57 d gap: same visit
    v2 = prepare.wise_visits(df, gap_days=0.5)
    assert list(v2["n_exp"]) == [12, 12, 3]
    assert np.all(v["w1_flux_err"] >= v["w1_flux_err_formal"] - 1e-12)


def test_feasibility_rule():
    def vis(nights):
        return pd.DataFrame({"instrument": "NEOWISE", "visit": range(len(nights)), "ztf_r_nights_30d_before": nights,
                             "season": [2019 + i // 2 for i in range(len(nights))]})
    assert experiment.feasibility(vis([3] * 10))["technical_minimum_met"]
    f = experiment.feasibility(vis([3] * 9 + [2]))
    assert not f["technical_minimum_met"] and f["n_usable"] == 9 and "9 of 10" in f["reason"]
    one_season = vis([3] * 10).assign(season=[2019] * 6 + [2020] * 4)
    assert not experiment.feasibility(one_season)["technical_minimum_met"]


def test_seasons_split_at_conjunction():
    jd0 = prepare.conjunction_jd0(214.14846, 13.99301)
    c = jd0 - 2400000.5
    s = prepare.season_of(np.array([c - 1, c + 1, c + 364, c + 366]), jd0)
    assert s[0] != s[1] and s[1] == s[2] and s[3] == s[2] + 1
    # the conjunction of a target at RA 14h falls in October-November
    month = pd.Timestamp(jd0 - 2440587.5, unit="D").month
    assert month in (10, 11)


def test_archive_cache_checksum_and_errors(fake):
    fake.calls.clear()
    e1 = archive.fetch("unit", "https://irsa.ipac.caltech.edu/TAP/sync",
                       {"QUERY": "SELECT * FROM allwise_p3as_psd WHERE CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',214.14846,13.99301,0.001))=1",
                        "FORMAT": "csv"}, target="ELG-4", count=archive.csv_rows)
    e2 = archive.fetch("unit", "https://irsa.ipac.caltech.edu/TAP/sync", e1["request"], target="ELG-4", count=archive.csv_rows)
    assert len(fake.calls) == 1 and e1["sha256"] == e2["sha256"] and archive.verify(e2)
    assert not os.stat(e1["path"]).st_mode & stat.S_IWUSR          # raw file is read-only
    assert e1["n_records"] == 1
    with pytest.raises(archive.ArchiveError, match="Temporarily unavailable"):
        archive.fetch("unit", "https://gea.esac.esa.int/tap-server/tap/sync", {"QUERY": "x"})


def test_http_rejects_html_and_query_errors(monkeypatch):
    import urllib.request
    calls = []

    class R:
        def __init__(self, body):
            self.body = body

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    bodies = {"html": b"<!doctype html><html><head><title>Down</title></head></html>",
              "qerr": b'<VOTABLE><INFO name="QUERY_STATUS" value="ERROR">ORA-00904 bad column</INFO></VOTABLE>'}

    def fake_open(req, timeout=0, context=None):
        calls.append(req.full_url)
        return R(bodies[req.full_url.rsplit("/", 1)[1]])

    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(archive.time, "sleep", lambda s: None)
    with pytest.raises(archive.ArchiveError, match="HTML page"):
        _REAL_HTTP("https://x/html", tries=3)
    assert len(calls) == 3
    calls.clear()
    with pytest.raises(archive.QueryError, match="ORA-00904"):
        _REAL_HTTP("https://x/qerr", tries=3)
    assert len(calls) == 1                                            # query errors are not retried


def test_migration_keeps_data_and_backs_up(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "old.sqlite")
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    (tmp_path / "backups").mkdir()
    con = sqlite3.connect(config.DB_PATH)
    con.executescript(db.MIGRATIONS[0])
    con.execute("INSERT INTO meta VALUES('schema_version','1')")
    con.execute("INSERT INTO jobs(type, params, status, created) VALUES('ingest','{}','done',1)")
    con.commit(); con.close()
    r = db.init_db()
    assert r["from"] == 1 and r["to"] == db.SCHEMA_VERSION and r["backup"]
    with db.conn() as c:
        assert c.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"] == 1
        assert db.schema_version(c) == db.SCHEMA_VERSION
        c.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    with pytest.raises(RuntimeError, match="newer"):
        db.init_db()


# ------------------------------------------------------------------ end to end -------
def test_empty_state(client):
    d = client.get("/api/targets").json()
    assert not any(t["has_data"] for t in d["targets"])
    assert [t["code"] for t in d["targets"]] == ["ELG-4", "ELG-1", "ELG-5"]
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/objects/ELG-4/lightcurve").status_code == 404


def test_ingest_resumes_after_archive_failure(client, fake):
    fake.down = {"ztf"}
    jid = client.post("/api/jobs", json={"type": "ingest", "params": {"targets": ["ELG-4"]}}).json()["id"]
    j = wait_for(client, jid)
    assert j["status"] == "done", j.get("error")
    assert "ELG-4:ztf" in j["result"]["failures"]
    card = client.get("/api/targets").json()["targets"][0]
    assert card["sources"]["ztf"]["status"] == "error" and "no ZTF data" in card["data_blocks"]
    # archive back: a new run fetches only what is missing (everything else from cache)
    fake.down = set()
    fake.calls.clear()
    jid = client.post("/api/jobs", json={"type": "ingest", "params": {"targets": ["ELG-4"]}}).json()["id"]
    j = wait_for(client, jid)
    assert j["status"] == "done" and j["result"]["failures"] == []
    assert fake.n_calls("nph_light_curves") == 1 and fake.n_calls("neowiser_p1bs_psd") == 0
    assert fake.n_calls("api.github.com/repos/pharaouk/elg-discoveries/commits/main") == 1   # ref re-resolved


def test_ids_stay_strings_and_tables(client):
    d = client.get("/api/targets").json()
    t = d["targets"][0]
    assert t["gaia_id_declared"] == "1227155036451758208" and isinstance(t["gaia_id_declared"], str)
    det = client.get("/api/objects/ELG-4").json()
    g = det["summary"]["gaia"]
    assert g["match"]["source_id"] == "1227155036451758208" and g["release"] == "IRSA DR3"
    assert g["declared_id_equals_match"] is True
    assert any(a["service"] == "ESA DR4" and a["status"] == "error" for a in g["attempts"])
    raw = client.get("/api/objects/ELG-4").text
    assert '"1227155036451758208"' in raw                                    # never a JSON number
    c = det["summary"]["counts"]
    # 2 oids x 180 nights x 2 exposures + duplicate + far row = 722 rows; duplicate and far row removed
    assert c["ztf_rows_raw"] == 720 and c["ztf_rows_clean"] == 719
    assert c["ztf_nights_clean_by_band"] == {"g": 180, "r": 180}
    assert c["wise_visits_by_instrument"] == {"NEOWISE": 20, "WISE (AllWISE)": 1}
    assert c["wise_exposures_clean"] == 240 + 12 - 2
    steps = {s["step"]: s for s in det["summary"]["cuts"]}
    assert steps["catflags != 0 (bad photometry/image flags)"]["removed"] == 1
    assert steps["qi_fact == 0 (poor image quality)"]["removed"] == 1
    assert det["visits"][0]["instrument"] == "WISE (AllWISE)" and det["visits"][1]["n_exp"] == 10
    sed = {p["band"]: p for p in det["summary"]["sed"]}
    assert sed["W4"]["upper_limit"] and not sed["W3"]["upper_limit"]


def test_lightcurve_raw_clean_and_csv(client):
    lc = client.get("/api/objects/ELG-4/lightcurve?version=clean").json()
    raw = client.get("/api/objects/ELG-4/lightcurve?version=raw").json()
    n = lambda d: sum(len(s["t"]) for s in d["ztf"].values())
    assert n(raw) == 720 and n(lc) == 719
    assert set(lc["wise"]) == {"NEOWISE", "WISE (AllWISE)"}
    assert lc["time"] == "BJD_TDB - 2400000.5"
    csv = client.get("/api/objects/ELG-4/visits.csv").text
    assert csv.startswith("# SOLARIS-ELG") and "ztf_r_nights_30d_before" in csv


def test_evidence_and_audit(client):
    ev = client.get("/api/objects/ELG-4/evidence").json()
    rows = {r["claim"]: r for r in ev["rows"]}
    assert rows["ZTF photometric points"]["author"] == 1470
    assert "only 1 ALeRCE" in rows["ZTF photometric points"]["reproduction"]
    assert rows["ZTF photometric points"]["status"] == "differs"           # fixture has 719 / 720 rows
    assert "gap > 30 d: 20" in rows["NEOWISE visits"]["archive"]
    assert rows["Optical–IR correlation r(ZTF, NEOWISE)"]["status"] == "method unknown"
    assert ev["visit_comparison"]["n_matched"] == 20
    a = client.get("/api/audit").json()
    assert a["synced"] and a["sha"] == "a" * 40
    files = [f["path"] for f in a["objects"]["ELG-4"]["files"]]
    assert not any(p.endswith(".webp") for p in files)                       # images not fetched
    assert a["objects"]["ELG-2"]["status_author"] == "WITHDRAWN"
    m = client.get("/api/manifest?target=ELG-4").json()
    assert all(r["retrieved_utc"] for r in m) and any(r["source"] == "ztf" for r in m)


def test_status_change_keeps_both_versions(client, fake):
    fake.sha = SHA2
    fake.status["ELG-5"] = "WITHDRAWN (TEST)"
    jid = client.post("/api/jobs", json={"type": "audit_sync", "params": {}}).json()["id"]
    j = wait_for(client, jid)
    assert j["status"] == "done"
    ch = j["result"]["status_changes"]
    assert ch == [{"code": "ELG-5", "previous": "REVISED (TEST)", "previous_sha": "a" * 40,
                   "current": "WITHDRAWN (TEST)", "current_sha": SHA2}]
    assert [h["sha"] for h in audit.history()] == ["a" * 40, SHA2]
    assert (config.RESULTS_DIR / "audit" / ("a" * 40) / "audit.json").exists()
    assert client.get("/api/targets").json()["audit"]["status_changes"][0]["code"] == "ELG-5"
    fake.sha = "a" * 40


def test_offline_rebuild_is_identical(client, fake):
    before = pd.read_parquet(config.TABLES_DIR / "ELG-4" / "wise_visits.parquet")
    fake.down = {"all"}
    jid = client.post("/api/jobs", json={"type": "prepare", "params": {"targets": ["ELG-4"]}}).json()["id"]
    j = wait_for(client, jid)
    fake.down = set()
    assert j["status"] == "done", j.get("error")
    after = pd.read_parquet(config.TABLES_DIR / "ELG-4" / "wise_visits.parquet")
    pd.testing.assert_frame_equal(before, after)


def test_future_data_do_not_change_past_visits(client):
    """Visits and the optical-coverage feature depend only on data before each visit."""
    z = pd.read_parquet(config.TABLES_DIR / "ELG-4" / "ztf_nights.parquet")
    v = pd.read_parquet(config.TABLES_DIR / "ELG-4" / "wise_visits.parquet")
    cut = v["t_start"].iloc[8]
    a = [prepare.optical_nights_before(z, ts) for ts in v["t_start"].iloc[:9]]
    b = [prepare.optical_nights_before(z[z["t"] < cut], ts) for ts in v["t_start"].iloc[:9]]
    assert a == b


def test_import_file(client):
    csv = ("mjd,mag,magerr,filtercode,oid,catflags,ra,dec,expid,limitmag\n"
           "58300.3,14.1,0.01,zr,1,0,238.40762,40.47922,5,20.5\n")
    r = client.post("/api/import/ELG-1/ztf?origin=test", content=csv, headers={"Content-Type": "text/csv"})
    assert r.status_code == 200 and r.json()["n_rows"] == 1
    bad = client.post("/api/import/ELG-1/ztf", content="a,b\n1,2\n", headers={"Content-Type": "text/csv"})
    assert bad.status_code == 400 and "missing columns" in bad.text
    m = client.get("/api/manifest?target=ELG-1").json()
    assert m[0]["url"] == "test"


def test_pause_resume_cancel(client):
    jid = client.post("/api/jobs", json={"type": "test_sleep", "params": {"n": 60}}).json()["id"]
    wait_for(client, jid, states=("running",), timeout=60)
    assert client.post(f"/api/jobs/{jid}/pause").json()["status"] == "paused"
    time.sleep(1.5)
    p1 = client.get(f"/api/jobs/{jid}").json()["progress"]
    time.sleep(1.5)
    assert client.get(f"/api/jobs/{jid}").json()["progress"] - p1 < 0.05
    assert client.post(f"/api/jobs/{jid}/resume").json()["status"] in ("running", "queued")
    time.sleep(0.8)
    assert client.post(f"/api/jobs/{jid}/cancel").json()["status"] == "cancelled"
    assert wait_for(client, jid, states=("cancelled",))["status"] == "cancelled"
    logs = client.get("/api/log", params={"job_id": jid}).json()
    assert any("paused" in l["message"] for l in logs)


def test_restart_resumes_running_job(client):
    """A job that was 'running' when the container stopped is re-queued and skips done units."""
    jid = client.post("/api/jobs", json={"type": "test_sleep", "params": {"n": 30}}).json()["id"]
    wait_for(client, jid, states=("running",), timeout=60)
    time.sleep(1.0)
    jobs.runner().stop()                                  # simulated container stop
    with db.conn() as c:
        n_done = c.execute("SELECT COUNT(*) n FROM job_units WHERE job_id=?", (jid,)).fetchone()["n"]
        assert c.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()["status"] == "running"
    assert 0 < n_done < 30
    jobs.runner().start()
    j = wait_for(client, jid)
    assert j["status"] == "done"
    logs = [l["message"] for l in client.get("/api/log", params={"job_id": jid}).json()]
    assert sum("started" in m for m in logs) == 2


def test_sky_map(client):
    """0.2.1: the sky map shows real positions only and never queries an archive."""
    from elg import sky
    ra, dec = sky.designation_position("ELG-2_SDSS_J141627+355511")
    assert abs(ra - 214.1125) < 1e-6 and abs(dec - (35 + 55 / 60 + 11 / 3600)) < 1e-6
    assert sky.designation_position("no designation") is None
    f = sky.frames(266.40499, -28.93617)            # galactic centre (ICRS): l = 0, b = 0
    assert abs((f["l"] + 180) % 360 - 180) < 1e-3 and abs(f["b"]) < 1e-3
    f = sky.frames(192.85948, 27.12825)             # north galactic pole: b = 90
    assert abs(f["b"] - 90) < 1e-3
    d = client.get("/api/sky").json()
    assert [t["code"] for t in d["targets"]] == ["ELG-4", "ELG-1", "ELG-5"]
    assert all(-90 <= t["b"] <= 90 and t["status"] for t in d["targets"])
    assert [t["constellation"] for t in d["targets"]] == ["Boötes", "Hercules", "Camelopardalis"]   # IAU boundaries
    assert {w["code"] for w in d["withdrawn"]} == {"ELG-2", "ELG-3"}
    fld = client.get("/api/sky/ELG-4").json()
    assert fld["code"] == "ELG-4" and isinstance(fld["pool"], list) and isinstance(fld["neighbours"], list)
    assert all(p["state"] in ("kept", "lost", "pool") for p in fld["pool"])
    assert client.get("/api/sky/ELG-9").status_code == 404


def test_constellation_figures():
    """0.4.1: every stick-figure star lies inside its own constellation (IAU boundaries)."""
    import json
    from astropy.coordinates import SkyCoord, get_constellation
    import astropy.units as u
    from elg import config
    d = json.loads((config.FRONTEND_DIR / "data" / "constellations.json").read_text(encoding="utf-8"))
    assert len(d["constellations"]) >= 10
    for c in d["constellations"]:
        pts = [p for line in c["lines"] for p in line]
        names = get_constellation(SkyCoord([p[0] for p in pts] * u.deg, [p[1] for p in pts] * u.deg), short_name=True)
        assert set(names) == {c["abbr"]}, (c["name"], set(names))

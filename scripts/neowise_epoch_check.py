"""Jan 2024 NEOWISE pass of ELG-4 vs field stars (0.2.0 controls pool, cached data only).
Run inside the container: python scripts/neowise_epoch_check.py out.json  (RESULTS R-E10)"""
import json, sys
import numpy as np, pandas as pd
from elg import config, controls, experiment, prepare, protocol, targets

def passes(wc):
    """per pass (gap > 1 d): median time, median W1, W2 flux, robust error of the median, n."""
    wc = wc.sort_values("t")
    k = (wc["t"].diff() > 1).cumsum()
    out = []
    for _, g in wc.groupby(k):
        row = {"t": float(g["t"].median()), "n": len(g)}
        for b in ("w1", "w2"):
            f = g[f"{b}_flux"].dropna()
            row[b] = float(f.median()) if len(f) else np.nan
            row[b + "_e"] = float(1.2533 * 1.4826 * np.median(np.abs(f - f.median())) / np.sqrt(len(f))) if len(f) > 2 else np.nan
        out.append(row)
    return pd.DataFrame(out)

def deviation(ps, t0, win=15):
    """relative deviation of the pass nearest t0 from the median of all other passes, in % and in
    units of the pass-to-pass robust scatter."""
    i = (ps["t"] - t0).abs().idxmin()
    if abs(ps.loc[i, "t"] - t0) > win:
        return None
    o = ps.drop(index=i)
    res = {"t": ps.loc[i, "t"], "n_exp": int(ps.loc[i, "n"]), "n_passes": len(ps)}
    for b in ("w1", "w2"):
        ref = o[b].median()
        rel = o[b] / ref - 1
        sc = 1.4826 * np.median(np.abs(rel - rel.median()))
        res[b + "_pct"] = 100 * (ps.loc[i, b] / ref - 1)
        res[b + "_z"] = (ps.loc[i, b] / ref - 1) / sc if sc > 0 else np.nan
    return res

p = protocol.load()
s = config.load_settings()
t = targets.get("ELG-4")
g = experiment.gaia_info("ELG-4")
tw = pd.read_parquet(experiment.tdir("ELG-4") / "wise_clean.parquet")
tps = passes(tw)
t0 = float(tps.iloc[(tps["t"] - 60327).abs().argmin()]["t"])
tgt = deviation(tps, t0)
cand = controls.candidates(t, g["match"], p).head(75)
rows = cand.to_dict("records")
wise, failed = controls.neowise_batches("ELG-4", rows)
field = []
for r in rows:
    w = wise.get(r["source_id"])
    if w is None or not len(w):
        continue
    tt = {"code": f"C{r['source_id']}", "ra": r["ra"], "dec": r["dec"]}
    gg = {"match": {"ra": r["ra"], "dec": r["dec"], "pmra": r["pmra"], "pmdec": r["pmdec"]}, "ref_epoch": r["ref_epoch"]}
    _, wc, _ = prepare.prepare_neowise(w, tt, gg, float(s["match_radius_arcsec"]), prepare.conjunction_jd0(r["ra"], r["dec"]))
    if len(wc) < 20:
        continue
    d = deviation(passes(wc), t0)
    if d:
        d.update(source_id=r["source_id"], sep_deg=r["sep_deg"], g=r["phot_g_mean_mag"])
        field.append(d)
f = pd.DataFrame(field)
out = {"target_pass": tgt, "target_passes": tps.round(3).to_dict("records"), "n_field": len(f),
       "field_summary": {b: {"median": float(f[b].median()), "q05": float(f[b].quantile(.05)), "q95": float(f[b].quantile(.95))}
                         for b in ("w1_pct", "w2_pct", "w1_z", "w2_z")},
       "target_rank_w1_pct": float((f["w1_pct"] >= tgt["w1_pct"]).mean()),
       "target_rank_w2_pct": float((f["w2_pct"] >= tgt["w2_pct"]).mean()),
       "field": f.round(4).to_dict("records")}
json.dump(out, open(sys.argv[1], "w"), indent=1, default=float)
print(json.dumps({k: v for k, v in out.items() if k not in ("field", "target_passes")}, indent=1, default=float))
print(tps.round(3).to_string())

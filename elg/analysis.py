"""0.2.0 analysis jobs: freeze → simulations → target forecasts (+ leakage check) → controls → summary.

Order is enforced: a target forecast needs a frozen protocol and finished simulations of that
target for the same protocol SHA, so power and the detection threshold exist before any
target result. Every result file carries protocol, code and input-data SHAs.
"""
from __future__ import annotations

import hashlib
import json
import time

import numpy as np
import pandas as pd

from . import archive, config, controls, experiment, forecast, protocol, simulate, targets
from .jobs import job_type


def adir(code: str, sha: str):
    d = config.RESULTS_DIR / "analysis" / code / sha[:16]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def target_inputs(code: str, p: dict):
    td = experiment.tdir(code)
    wc, nights = td / "wise_clean.parquet", td / "ztf_nights.parquet"
    if not wc.exists() or not nights.exists():
        raise RuntimeError(f"{code}: tables missing, run the download first")
    h = hashlib.sha256(wc.read_bytes() + nights.read_bytes()).hexdigest()
    w = pd.read_parquet(wc)
    n = pd.read_parquet(nights)
    units = forecast.units_from_tables(w, n, p)
    r = n[n["band"] == p["data"]["optical_band"]] if len(n) else n
    return units, r, h


def provenance(sha: str, kind: str, data_sha: str | None = None) -> dict:
    return {"protocol_sha": sha, "protocol_kind": kind, "code_sha": protocol.code_sha(), "data_sha": data_sha,
            "version": config.VERSION, "utc": _utc()}


# --------------------------------------------------------------------- leakage ---------
def leakage_check(units: pd.DataFrame, p: dict, seed: int = 7) -> dict:
    """Change every unit after a cut-off (W2 and optical feature) and verify that forecasts
    and fitted hyper-parameters of units up to the cut-off are bit-identical."""
    use = units[np.isfinite(units["x"])].sort_values("t_start").reset_index(drop=True)
    n_train = p["design"]["min_train_units"]
    if len(use) < n_train + 2:
        return {"status": "not applicable", "reason": "fewer than min_train + 2 usable units"}
    cut = n_train + (len(use) - n_train) // 2
    rng = np.random.default_rng(seed)
    alt = use.copy()
    k = alt.index >= cut
    alt.loc[k, "y"] = alt.loc[k, "y"] * (1 + rng.normal(0, 0.5, k.sum()))
    alt.loc[k, "x"] = rng.normal(0, 1, k.sum())
    diffs = []
    for i in range(n_train, cut):
        a = forecast.forecast_one(use.iloc[:i], use.iloc[i], p)
        b = forecast.forecast_one(alt.iloc[:i], alt.iloc[i], p)
        same = all(a[m][q] == b[m][q] for m in ("m0", "m1") for q in ("mean", "sd", "logp")) and a["weights"] == b["weights"] \
            and all(a[m]["families"][f]["theta"] == b[m]["families"][f]["theta"] for m in ("m0", "m1") for f in a[m]["families"])
        diffs.append({"unit": int(use.iloc[i]["unit"]), "identical": bool(same)})
    return {"status": "passed" if all(d["identical"] for d in diffs) else "FAILED", "cutoff_index": int(cut),
            "n_units_checked": len(diffs), "units": diffs,
            "changed": "W2 flux and optical feature of every unit after the cut-off"}


def coverage(units: pd.DataFrame, p: dict) -> dict:
    return _coverage(units, p)


def _coverage(units: pd.DataFrame, p: dict) -> dict:
    """Feasibility from the optical coverage only (no flux values are used)."""
    dz = p["design"]
    use = units[np.isfinite(units["x"])].sort_values("t_start")
    test = use.iloc[dz["min_train_units"]:]
    f = {"n_units": int(len(units)), "n_usable": int(len(use)), "n_test": int(len(test)),
         "test_seasons": int(test["season"].nunique())}
    f["ok"] = bool(f["n_test"] >= dz["min_test_units"] and f["test_seasons"] >= dz["min_test_seasons"])
    return f


# --------------------------------------------------------------------- jobs ------------
@job_type("freeze_protocol", "Freeze analysis protocol",
          "Record the SHA-256 of protocol.yaml before any target forecast. The first frozen protocol is the confirmatory one.")
def job_freeze(ctx, params):
    r = protocol.freeze()
    ctx.log(f"Protocol frozen: {r['sha'][:12]} ({'confirmatory' if r['confirmatory'] else 'exploratory'})")
    return {"sha": r["sha"], "confirmatory": r["confirmatory"]}


def _sim_worker(args):
    return simulate.one(args)


@job_type("simulate", "Simulations in the real sampling (synthetic)",
          "Natural-variability scenarios and a positive control with known optical->IR coupling, at the unit times, "
          "errors and ZTF nights of each target. Fixes the detection threshold and power before any target forecast.")
def job_simulate(ctx, params):
    sha, p, kind = protocol.active()
    mode = config.load_settings().get("mode", "quick")
    M = p["simulation"]["m_quick"] if mode == "quick" else p["simulation"]["m_standard"]
    codes = params.get("targets") or config.load_settings()["targets"]
    out = {}
    for code in codes:
        ctx.checkpoint()
        units, nights, dsha = target_inputs(code, p)
        feas_units = units[np.isfinite(units["x"])]
        d = adir(code, sha)
        sim_feas = _coverage(units, p)  # coverage only, no flux relation
        if not sim_feas["ok"]:
            res = {"code": code, "status": "not applicable", "reason": "primary test not feasible with this sampling",
                   "feasibility": sim_feas, **provenance(sha, kind, dsha), "synthetic": True}
            archive.write_json_atomic(d / "simulations.json", experiment._finite(res))
            ctx.log(f"{code}: simulations not applicable (insufficient optical coverage)")
            out[code] = "not applicable"
            continue
        m = simulate.marginals(feas_units, nights)
        rows_path = d / "simulations.jsonl"
        seed0 = int(p["controls"]["seed"])
        items = []
        for ci, (sc, f, lag) in enumerate(simulate.configs(p)):
            for j in range(M):
                seed = seed0 + 100000 * ci + j
                items.append((f"sim:{code}:{sha[:12]}:{sc}:{f}:{lag}:{j}", (units, nights, sc, p, m, seed, f, lag)))
        ctx.log(f"{code}: {len(items)} synthetic realizations (M = {M} per configuration)")

        def on_result(key, r):
            with open(rows_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(r) + "\n")
        ctx.map(_sim_worker, items, on_result, label=f"{code} simulations")
        rows = [json.loads(line) for line in rows_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        seen, uniq = set(), []
        for r in rows:  # a resumed job may have appended a unit twice
            k = (r["scenario"], r["f"], r["lag"], r["seed"])
            if k not in seen:
                seen.add(k)
                uniq.append(r)
        summ = simulate.summarise(uniq, p)
        res = {"code": code, "status": "computed", "M": M, "marginals": m, **summ, **provenance(sha, kind, dsha)}
        archive.write_json_atomic(d / "simulations.json", experiment._finite(res))
        ctx.log(f"{code}: threshold Δ95(red noise) = {summ['threshold']:.3f} nats, power at the minimal effect = "
                f"{summ['power_at_minimal_effect']}")
        out[code] = "computed"
    return out


@job_type("forecast", "Primary test: forecasts M0 / M1",
          "Expanding-window out-of-sample W2 forecasts without (M0) and with (M1) the ZTF r feature; Δ in nats per unit. "
          "Requires a frozen protocol and finished simulations.")
def job_forecast(ctx, params):
    sha, p, kind = protocol.active()
    codes = params.get("targets") or config.load_settings()["targets"]
    out = {}
    for i, code in enumerate(codes):
        ctx.checkpoint()
        ctx.progress(i / len(codes), f"forecast {code}", force=True)
        d = adir(code, sha)
        sim = experiment._read_json(d / "simulations.json")
        if not sim:
            raise RuntimeError(f"{code}: simulations for protocol {sha[:12]} are missing; run them first")
        units, nights, dsha = target_inputs(code, p)
        res = forecast.run(units, p, label=code)
        res["units"] = units.to_dict("records")
        if res["status"] == "computed":
            protocol.mark_unblinded(sha, f"job{ctx.job_id}")
            res["leakage"] = leakage_check(units, p)
            if sim.get("status") == "computed":
                res["threshold"] = sim["threshold"]
                res["above_threshold"] = bool(res["delta"] > sim["threshold"])
                rows = [json.loads(x) for x in (d / "simulations.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
                tp = simulate.summarise(rows, p, target_delta=res["delta"])
                res["scenario_percentiles"] = {r["scenario"]: r["target_percentile"] for r in tp["scenarios"]}
            ctx.log(f"{code}: Δ = {res['delta']:+.3f} nats/unit over {res['n_test']} units; leakage check {res['leakage']['status']}")
        else:
            ctx.log(f"{code}: {res['status']} ({res['feasibility']})")
        res.update(provenance(sha, kind, dsha))
        archive.write_json_atomic(d / "forecast.json", experiment._finite(res))
        out[code] = res["status"]
    return out


@job_type("controls", "Matched control stars",
          "Select matched Gaia DR3 stars from each target's field, download ZTF/NEOWISE and run the identical frozen test.")
def job_controls(ctx, params):
    sha, p, kind = protocol.active()
    codes = params.get("targets") or config.load_settings()["targets"]
    out = {}
    for code in codes:
        ctx.checkpoint()
        fc = experiment._read_json(adir(code, sha) / "forecast.json")
        if not fc or fc.get("status") != "computed":
            ctx.log(f"{code}: no target test, controls not needed")
            out[code] = "not applicable"
            continue
        r = controls.evaluate(code, sha, p, ctx, threads=4)
        ctx.log(f"{code}: {r['n_kept']} of {r['n_wanted']} controls kept from {r['n_downloaded']} downloaded")
        out[code] = r["n_kept"]
    return out


@job_type("analysis", "Run analysis (freeze, simulate, forecast, controls)",
          "The whole 0.2.0 pipeline in the protocol order; resumable.")
def job_analysis(ctx, params):
    steps = (("freeze", job_freeze), ("simulate", job_simulate), ("forecast", job_forecast), ("controls", job_controls))
    done = ctx.done_units()
    out = {}
    for name, fn in steps:
        if f"step:{name}" in done:
            continue
        ctx.log(f"Step: {name}")
        ctx.unit_prefix = f"{name}/"
        out[name] = fn(ctx, params)
        ctx.unit_prefix = ""
        ctx.mark_done(f"step:{name}")
    out["summary"] = build_summary()
    return out


# --------------------------------------------------------------------- summary ---------
def holm(pvals: dict) -> dict:
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, adj, run = len(items), {}, 0.0
    for i, (k, pv) in enumerate(items):
        run = max(run, min(1.0, (m - i) * pv))
        adj[k] = run
    return adj


def build_summary() -> dict:
    try:
        sha, p, kind = protocol.active()
    except RuntimeError:
        return {"status": "protocol not frozen"}
    per, pv = [], {}
    for t in targets.ordered():
        code = t["code"]
        d = adir(code, sha)
        fc = experiment._read_json(d / "forecast.json") or {}
        sim = experiment._read_json(d / "simulations.json") or {}
        ctl = controls.load(code, sha) or {}
        rec = {"code": code, "status": fc.get("status", "not run"), "delta": fc.get("delta"), "delta_se": fc.get("delta_se"),
               "n_test": fc.get("n_test"), "mae_difference": fc.get("mae_difference"),
               "threshold": sim.get("threshold"), "power_at_minimal_effect": sim.get("power_at_minimal_effect"),
               "power_ok": sim.get("power_ok"), "detection_limit_f_lag0": sim.get("detection_limit_f_lag0"),
               "leakage": (fc.get("leakage") or {}).get("status"), "n_controls": ctl.get("n_kept"),
               "exchangeable": ctl.get("exchangeable"), "p_controls": None, "p_controls_resolution": None}
        if fc.get("status") == "computed" and ctl.get("controls"):
            cd = np.array([c["delta"] for c in ctl["controls"]])
            rec["p_controls"] = float((1 + np.sum(cd >= fc["delta"])) / (1 + len(cd)))
            rec["p_controls_resolution"] = 1 / (1 + len(cd))
            rec["controls_q95"] = float(np.quantile(cd, 0.95))
        pv[code] = rec["p_controls"] if rec["p_controls"] is not None else 1.0
        rec["verdict"] = verdict(rec, p)
        per.append(rec)
    adj = holm(pv)
    for r in per:
        r["p_holm"] = adj[r["code"]]
    s = {"protocol_sha": sha, "protocol_kind": kind, "unblinded": protocol.state().get("unblinded"), "targets": per,
         "multiplicity": "Holm over 3 primary tests; a target without a test keeps p = 1", "built_utc": _utc(),
         "interpretation": "Δ measures predictive information only. It does not identify a cause and says nothing "
                           "about life or technology."}
    archive.write_json_atomic(config.RESULTS_DIR / "analysis" / "summary.json", experiment._finite(s))
    return s


def verdict(r: dict, p: dict) -> str:
    if r["status"] == "not run":
        return "not run"
    if r["status"] != "computed":
        return "insufficient data"
    if r.get("leakage") not in ("passed", "not applicable"):
        return "invalid: leakage check failed"
    power = "adequately powered" if r.get("power_ok") else         "underpowered: a null result cannot exclude the minimal effect of interest"
    n_want = p["controls"]["n"][config.load_settings().get("mode", "quick")]
    if r["p_controls"] is None:
        ctl = "controls pending"
    elif not r.get("exchangeable") or (r.get("n_controls") or 0) < n_want / 2:
        ctl = f"control comparison not interpretable ({r.get('n_controls')} of {n_want} controls kept, not exchangeable)"
    else:
        ctl = f"p(controls) = {r['p_controls']:.3f}"
    thr = r.get("threshold")
    if thr is None or r["delta"] <= thr:
        head = "no predictive gain above the simulated red-noise threshold"
    elif "not interpretable" in ctl or r["p_controls"] is None:
        head = "Δ above the simulated threshold; not yet compared with exchangeable controls"
    elif r["p_controls"] < p["inference"]["alpha"]:
        head = "optical history adds predictive information beyond the controls (retrospective)"
    else:
        head = "Δ above the simulated threshold but not distinguishable from the controls"
    return f"{head}; {power}; {ctl}"

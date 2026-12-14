"""Audit of the hypothesis source (the author's repository), pinned to a commit SHA.

Only text/data files are downloaded (README, data tables, summaries, the author's scripts as
text). Nothing from the repository is ever executed. Each sync is stored under
results/audit/<sha>/ so that a changed status is shown next to the previous one instead of
silently replacing the sample.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import archive, config, targets

GITHUB_API = "https://api.github.com/repos"
RAW = "https://raw.githubusercontent.com"
DATA_EXT = (".csv", ".json", ".md", ".py", ".txt")
TOP_FILES = ("README.md", "LICENSE", "master_discoveries_summary.json", "zero_error_catalog_audit.json")


def audit_root() -> Path:
    return config.RESULTS_DIR / "audit"


def _json(source: str, url: str, refresh=False, target=None):
    e = archive.fetch(source, url, None, target=target, release="GitHub REST API", ext="json", refresh=refresh)
    return json.loads(Path(e["path"]).read_text(encoding="utf-8")), e


def _file(repo: str, sha: str, path: str, target=None) -> dict:
    url = f"{RAW}/{repo}/{sha}/{path}"
    ext = path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else "txt"
    e = archive.fetch("audit", url, None, target=target, release=f"{repo}@{sha[:12]}", ext=ext)
    return {"path": path, "url": url, "sha256": e["sha256"], "bytes": e["bytes"], "raw": e["path"]}


def _list(repo: str, sha: str, path: str) -> list[dict]:
    items, _ = _json("github", f"{GITHUB_API}/{repo}/contents/{path}?ref={sha}")
    out = []
    for it in items:
        if it["type"] == "dir" and it["name"] == "data":
            out += _list(repo, sha, it["path"])
        elif it["type"] == "file" and it["name"].lower().endswith(DATA_EXT):
            out.append(it)
    return out


STATUS_RE = re.compile(r"\*\*\[([^\]]+)\]\*\*")


def parse_status(readme: str) -> str | None:
    """The status banner at the top of an object README, e.g. '[CANDIDATE (...)]' or '[WITHDRAWN]'."""
    for line in readme.splitlines()[:15]:
        m = STATUS_RE.search(line)
        if m:
            return m.group(1).strip()
    return None


def extract_claims(summary: dict) -> dict:
    """The quantitative claims that the brief asks us to check (author's declarations)."""
    p2 = summary.get("phase2_verified") or {}
    nw = summary.get("neowise") or {}
    keep = {k: v for k, v in p2.items() if k.startswith(("n_ztf", "r_ztf", "ztf", "nw_", "w1", "w2", "w3", "w4",
                                                          "T_", "gamma", "sid", "ra", "dec"))}
    return {"phase2_verified": keep, "neowise": nw, "ztf": summary.get("ztf") or {},
            "gaia_declared": summary.get("gaia_dr4") or {}, "allwise_declared": summary.get("allwise") or {},
            "sed_fit": summary.get("sed_fit_2bb") or {}}


def sync(ctx=None, repo: str | None = None, ref: str | None = None) -> dict:
    s = config.load_settings()
    repo, ref = repo or s["audit_repo"], ref or s["audit_ref"]
    commit, _ = _json("github", f"{GITHUB_API}/{repo}/commits/{ref}", refresh=True)  # ref moves: always ask
    sha = commit["sha"]
    out = {"repo": repo, "ref": ref, "sha": sha, "commit_date": commit["commit"]["committer"]["date"],
           "commit_message": commit["commit"]["message"].splitlines()[0][:200],
           "synced_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "note": "Files fetched as text at the pinned SHA; the author's code is never executed.",
           "top_files": [], "objects": {}}
    for f in TOP_FILES:
        try:
            out["top_files"].append(_file(repo, sha, f))
        except archive.ArchiveError as exc:
            out["top_files"].append({"path": f, "error": str(exc)})
    every = {**{k: {**v, "role": "target"} for k, v in targets.TARGETS.items()},
             **{k: {**v, "role": "withdrawn"} for k, v in targets.WITHDRAWN.items()}}
    for i, (code, t) in enumerate(every.items()):
        if ctx:
            ctx.checkpoint()
            ctx.progress(i / len(every), f"audit {code}")
        obj = {"code": code, "role": t["role"], "dir": t["audit_dir"], "files": [], "history": []}
        try:
            for it in _list(repo, sha, t["audit_dir"]):
                obj["files"].append(_file(repo, sha, it["path"], target=code))
            hist, _ = _json("github", f"{GITHUB_API}/{repo}/commits?path={t['audit_dir']}&sha={sha}&per_page=100",
                            target=code)
            obj["history"] = [{"sha": h["sha"], "date": h["commit"]["committer"]["date"],
                               "message": h["commit"]["message"].splitlines()[0][:240]} for h in hist]
            readme = next((f for f in obj["files"] if f["path"].endswith("/README.md")), None)
            if readme:
                obj["status_author"] = parse_status(Path(readme["raw"]).read_text(encoding="utf-8", errors="replace"))
            summ = next((f for f in obj["files"] if f["path"].endswith("data/summary.json")), None)
            if summ:
                obj["claims"] = extract_claims(json.loads(Path(summ["raw"]).read_text(encoding="utf-8")))
        except archive.ArchiveError as exc:
            obj["error"] = str(exc)
        out["objects"][code] = obj
    prev = latest()
    d = audit_root() / sha
    archive.write_json_atomic(d / "audit.json", out)
    hist_path = audit_root() / "history.json"
    hist = json.loads(hist_path.read_text()) if hist_path.exists() else []
    if not hist or hist[-1]["sha"] != sha:
        hist.append({"sha": sha, "commit_date": out["commit_date"], "synced_utc": out["synced_utc"]})
    archive.write_json_atomic(hist_path, hist)
    out["status_changes"] = status_changes(prev, out)
    archive.write_json_atomic(d / "audit.json", out)
    return {"sha": sha, "n_objects": len(out["objects"]), "status_changes": out["status_changes"]}


def status_changes(prev: dict | None, cur: dict) -> list[dict]:
    if not prev or prev.get("sha") == cur.get("sha"):
        return []
    ch = []
    for code, o in cur["objects"].items():
        a = (prev.get("objects", {}).get(code) or {}).get("status_author")
        b = o.get("status_author")
        if a != b:
            ch.append({"code": code, "previous": a, "previous_sha": prev["sha"], "current": b, "current_sha": cur["sha"]})
    return ch


def latest() -> dict | None:
    hist_path = audit_root() / "history.json"
    if not hist_path.exists():
        return None
    hist = json.loads(hist_path.read_text())
    p = audit_root() / hist[-1]["sha"] / "audit.json"
    return json.loads(p.read_text()) if p.exists() else None


def history() -> list[dict]:
    p = audit_root() / "history.json"
    return json.loads(p.read_text()) if p.exists() else []


def author_table(code: str, name: str):
    """A frozen author table (pandas) from the latest audit, or None."""
    import pandas as pd
    a = latest()
    if not a:
        return None
    for f in a["objects"].get(code, {}).get("files", []):
        if f["path"].endswith("/" + name) and "raw" in f:
            return pd.read_csv(f["raw"])
    return None

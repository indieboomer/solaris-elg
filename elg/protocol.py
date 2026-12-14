"""Versioned analysis protocol: freeze, SHA, unblinding state.

* ``protocol.yaml`` ships with the image. ``freeze`` copies it to /data/protocol/<sha>.yaml and
  records the freeze time. Target forecasts refuse to run without a frozen protocol and
  without completed simulations for it (power is fixed before any target result).
* The first target forecast marks the protocol *unblinded*. A later run with a different
  protocol SHA is an exploratory analysis; the confirmatory record is never overwritten.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import yaml

from . import archive, config

SOURCE = config.APP_DIR / "protocol.yaml"
# The secondary (exploratory) protocol of the information layer has its own file, SHA and
# freeze state; it never changes the primary (confirmatory) record.
SOURCES = {"primary": SOURCE, "secondary": config.APP_DIR / "secondary.yaml",
           "exploratory": config.APP_DIR / "exploratory.yaml", "controls_v2": config.APP_DIR / "controls_v2.yaml"}
STATE_FILES = {"primary": "state.json", "secondary": "state-secondary.json", "exploratory": "state-exploratory.json",
               "controls_v2": "state-controls_v2.json"}


def root() -> Path:
    d = config.DATA_DIR / "protocol"
    d.mkdir(parents=True, exist_ok=True)
    return d


def current_text(which: str = "primary") -> str:
    return SOURCES[which].read_text(encoding="utf-8")


def sha_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load(sha: str | None = None, which: str = "primary") -> dict:
    text = (root() / f"{sha}.yaml").read_text(encoding="utf-8") if sha else current_text(which)
    return yaml.safe_load(text)


def state(which: str = "primary") -> dict:
    p = root() / STATE_FILES[which]
    return json.loads(p.read_text()) if p.exists() else {"frozen": [], "confirmatory_sha": None, "unblinded": None}


def _save(s: dict, which: str = "primary") -> None:
    archive.write_json_atomic(root() / STATE_FILES[which], s)


def freeze(which: str = "primary") -> dict:
    text = current_text(which)
    sha = sha_of(text)
    s = state(which)
    dst = root() / f"{sha}.yaml"
    if not dst.exists():
        dst.write_text(text, encoding="utf-8")
    if not any(f["sha"] == sha for f in s["frozen"]):
        s["frozen"].append({"sha": sha, "frozen_utc": _utc(), "version": yaml.safe_load(text).get("protocol_version"),
                            "after_unblinding": s["unblinded"] is not None})
    if s["confirmatory_sha"] is None:
        s["confirmatory_sha"] = sha
    _save(s, which)
    return {"sha": sha, "confirmatory": sha == s["confirmatory_sha"], "state": s}


def active(which: str = "primary") -> tuple[str, dict, str]:
    """(sha, protocol, kind) for the protocol in the image; kind is 'confirmatory' or 'exploratory'
    (the secondary protocol is always exploratory). Raises if it has not been frozen."""
    sha = sha_of(current_text(which))
    s = state(which)
    if not any(f["sha"] == sha for f in s["frozen"]):
        raise RuntimeError(f"{which} protocol not frozen" + (": run 'Freeze protocol' first" if which == "primary" else ""))
    kind = "confirmatory" if which == "primary" and sha == s["confirmatory_sha"] else "exploratory"
    return sha, load(sha), kind


def mark_unblinded(sha: str, run_id: str, which: str = "primary") -> None:
    s = state(which)
    if s["unblinded"] is None:
        s["unblinded"] = {"sha": sha, "utc": _utc(), "run_id": run_id}
        _save(s, which)


def code_sha() -> str:
    h = hashlib.sha256()
    for p in sorted((config.APP_DIR / "elg").glob("*.py")):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def _utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

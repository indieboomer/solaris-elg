"""Runtime configuration. Everything persistent lives under ELG_DATA (the solaris-elg-data volume).

Adapted from SOLARIS backend/config.py (rev 761754f); see PROVENANCE.md.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

VERSION = "0.4.1"

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("ELG_DATA", APP_DIR / "data"))
PORT = int(os.environ.get("ELG_INTERNAL_PORT", "8000"))   # inside the container; host side is ELG_PORT
HOST = os.environ.get("ELG_HOST", "0.0.0.0")
FRONTEND_DIR = APP_DIR / "frontend"
DOCS_DIR = APP_DIR

RAW_DIR = DATA_DIR / "raw"          # archive responses, written once, then read-only
CACHE_DIR = DATA_DIR / "cache"      # query cache index (points to raw files)
TABLES_DIR = DATA_DIR / "tables"    # Parquet tables derived from raw files
RESULTS_DIR = DATA_DIR / "results"  # audit, visits, analyses
EXPORT_DIR = DATA_DIR / "exports"
BACKUP_DIR = DATA_DIR / "backups"   # database copies made before a schema migration
CONFIG_DIR = DATA_DIR / "config"
DB_PATH = DATA_DIR / "elg.sqlite"

_cpu = os.cpu_count() or 2
DEFAULTS = {
    "max_workers": int(os.environ.get("ELG_MAX_WORKERS", max(1, min(4, _cpu - 1)))),
    "mode": "quick",                    # quick | standard | extended (controls, from 0.2.0)
    "targets": ["ELG-4", "ELG-1", "ELG-5"],
    "match_radius_arcsec": 2.0,         # cone radius around the epoch-propagated Gaia position
    "wise_visit_gap_days": 1.0,         # W1/W2 exposures separated by more than this start a new visit
    "season_gap_days": 60.0,            # gaps longer than this separate observing seasons
    "audit_repo": "pharaouk/elg-discoveries",
    "audit_ref": "main",                # resolved to a commit SHA at fetch time and pinned in the manifest
}


def ensure_dirs() -> None:
    for d in (DATA_DIR, RAW_DIR, CACHE_DIR, TABLES_DIR, RESULTS_DIR, EXPORT_DIR, BACKUP_DIR, CONFIG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _settings_path() -> Path:
    return CONFIG_DIR / "settings.json"


def load_settings() -> dict:
    ensure_dirs()
    settings = json.loads(json.dumps(DEFAULTS))
    p = _settings_path()
    if p.exists():
        try:
            settings.update(json.loads(p.read_text()))
        except (OSError, ValueError):
            pass
    settings["max_workers"] = max(1, min(int(settings["max_workers"]), _cpu))
    return settings


def save_settings(update: dict) -> dict:
    ensure_dirs()
    p = _settings_path()
    current = {}
    if p.exists():
        try:
            current = json.loads(p.read_text())
        except ValueError:
            current = {}
    current.update(update)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, indent=2))
    tmp.replace(p)
    return load_settings()


def cpu_count() -> int:
    return _cpu

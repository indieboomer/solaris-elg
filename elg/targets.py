"""The three study targets and the withdrawn ones, as declared in the brief (v1.0, 2026-12-14).

All values here are the *author's declarations* and are verified by the audit and the archive
queries; nothing in this file is treated as a measurement. Identifiers are strings everywhere
(JSON and JavaScript cannot represent 19-digit integers exactly).
"""
from __future__ import annotations

TARGETS: dict[str, dict] = {
    "ELG-4": {
        "code": "ELG-4", "order": 0,
        "gaia_id_declared": "1227155036451758208", "gaia_release_declared": "DR4",
        "wisea": "J141635.61+135935.0",
        "ra": 214.14846, "dec": 13.99301,
        "reason": "Author reports 1470 ZTF points, a multi-year wave and r = +0.81 with NEOWISE",
        "audit_dir": "ELG-4_GaiaDR4_1227155036451758208",
    },
    "ELG-1": {
        "code": "ELG-1", "order": 1,
        "gaia_id_declared": "1382999264817481088", "gaia_release_declared": "DR4",
        "wisea": "J155337.86+402844.9",
        "ra": 238.40762, "dec": 40.47922,
        "reason": "Reported W2 variability and a 12 um excess",
        "audit_dir": "ELG-1_GaiaDR4_1382999264817481088",
    },
    "ELG-5": {
        "code": "ELG-5", "order": 2,
        "gaia_id_declared": "1692783985883621376", "gaia_release_declared": "DR4",
        "wisea": "J120432.28+763304.8",
        "ra": 181.13412, "dec": 76.55131,
        "reason": "Corrected object; reported W1 stability; sensitivity test",
        "audit_dir": "ELG-5_GaiaDR4_1692783985883621376",
    },
}

# Withdrawn in the author's 2026-12-13 audit: shown for transparency, never used as controls.
WITHDRAWN: dict[str, dict] = {
    "ELG-2": {"code": "ELG-2", "audit_dir": "ELG-2_SDSS_J141627+355511", "status_brief": "withdrawn (audit 2026-12-13)"},
    "ELG-3": {"code": "ELG-3", "audit_dir": "ELG-3_SDSS_J115942+674249", "status_brief": "withdrawn (audit 2026-12-13)"},
}


def get(code: str) -> dict:
    t = TARGETS.get(code.upper())
    if t is None:
        raise KeyError(code)
    return t


def ordered() -> list[dict]:
    return sorted(TARGETS.values(), key=lambda t: t["order"])

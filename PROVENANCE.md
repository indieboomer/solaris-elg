# Provenance of reused code

SOLARIS-ELG is a separate project. It does not depend on the SOLARIS repository, its API, its
volume (`solaris-data`) or its image (`solaris:latest`) at build or run time. A minimal set of
modules was copied from the SOLARIS repository (owner: the same author, Pawel) at
revision `761754f646db062064da310f0b9c9c96c57d8cc5`; nothing else is shared.

| SOLARIS file (rev 761754f) | SOLARIS-ELG file | Change |
|---|---|---|
| `backend/jobs.py` | `elg/jobs.py` | unchanged apart from the runner thread name |
| `backend/db.py` | `elg/db.py` | versioned migrations, backup before migration, archive-request table |
| `backend/config.py` | `elg/config.py` | ELG settings, `ELG_*` environment variables |
| `scientific/generators/base.py` (`Series`) | `elg/series.py` | `Series` class only |
| `backend/main.py` (system and job endpoints) | `elg/main.py` | ELG endpoints added |
| `ingestion/kepler/lightcurves.py` (HTTP retry layer) | `elg/archive.py` | cache, SHA-256, request manifest, HTML/TAP-error detection |
| `frontend/css/solaris.css` | `frontend/css/elg.css` | ELG additions at the end |
| `frontend/js/app.js`, `center.js` | `frontend/js/app.js`, `center.js` | ELG views |
| `scientific/information_metrics/estimators.py` (entropies, LZ76, ordinal patterns, irreversibility) | `elg/information.py` | pure Python LZ76 (no numba); physical-lag MI and skewness, OU/Kalman, null and recovery are new |
| `frontend/js/sky.js` (frame conversions, Aladin loader) | `frontend/js/sky.js` | Plotly Mollweide map instead of a canvas; ELG fields |

The corresponding SOLARIS tests for the job queue (pause, resume, cancel, restart) were
re-written against this code base in `tests/test_elg.py`.

Methodological findings carried over from SOLARIS (R1–R10, see SCIENCE.md §6) are applied as
design rules; no Kepler calibration is transferred to ZTF or WISE.

Hypothesis source: [ELG Astronomical Discoveries](https://github.com/pharaouk/elg-discoveries)
(author: Farouk Elghamry). It is read as data at a pinned commit; its code is never executed and
its files are not redistributed in this repository (they live on the data volume after a sync).

# EXPERIMENT LOG

## 2026-12-14 — version 0.1.0

**Set-up**
- A separate repository `solaris-elg` was created next to SOLARIS.
- Copied from SOLARIS rev 761754f (PROVENANCE.md):
  - job queue, database and configuration;
  - the `Series` contract;
  - the HTTP retry layer;
  - the visual style.
- Port 8091 (container 8000), volume `solaris-elg-data`, network `solaris-elg-net`.

**Service checks before coding**
- **IRSA ZTF light-curve service:** OK; 1617 rows for ELG-4 in 13 s.
- **IRSA TAP:**
  - NEOWISE single exposures OK (311 rows, 148 s).
  - AllWISE MEP: the first query failed because `qual_frame` does not exist in that table.
    The column list was fixed. TAP error documents are now detected and never retried or
    stored.
- **Gaia ESA archive:** returns an HTML page "Temporarily unavailable" (HTTP 200). This is
  detected and treated as an error; the IRSA copy of Gaia DR3 is the fallback.
- **CDS VizieR TAP:** connection refused from this network (not used).
- **GitHub API and raw files:** OK. The author's repository was pinned at 725449a.

**Run 1** (`ingest`, 3 targets, clean volume)
- Completed without failures: 67 requests, 1.21 MB, 10.8 min.
- ELG-1 and ELG-5 returned few ZTF rows. A 30″ check showed that both lie only in secondary ZTF
  fields (1720/1760, 1887), so this is real coverage, not a cross-match error.

**Changes after run 1** (no flux value was used to make any of them)
1. Added a feasibility block to each summary: the coverage part of the primary-test rule
   (≥ 3 r nights in 30 d, 6 + 4 visits, ≥ 2 seasons). An unmet minimum becomes a data block,
   and the scientific status becomes "insufficient data".
2. The evidence rows now list several **pre-defined** counting definitions next to the author's
   number, instead of a single comparison. Also added: NEOWISE counts after each cut, and
   visit-count sensitivity to the gap rule (1, 5 and 30 d).
3. UI: integers were shown with three decimals; a stray "null" appeared in the visit panel.

**Run 2** (`prepare`, offline): ran in a new container on the same volume (upgrade path).
Schema v2 was kept and the tables were rebuilt identically. The results are in RESULTS.md.

**UI check:** headless Chromium (Playwright) on all five screens with real data: no page errors
(only software-WebGL warnings). The visit panel, the raw/clean and flux/mag toggles, and the CSV
export work.

**Tests:** 20 passed in the container. They cover:
- IDs as strings through the API;
- proper-motion propagation;
- BJD_TDB and flux units;
- visit split at the gap;
- conjunction seasons;
- duplicates and flags;
- cache, checksums and read-only raw files;
- HTML and TAP-error detection;
- migration with backup, and refusal of a newer schema;
- resume after an archive failure;
- offline rebuild identity;
- no future leakage into earlier visits;
- file import;
- pause, resume and cancel;
- restart in the middle of a job;
- the feasibility rule;
- status changes kept across audit syncs.

**Release check (0.1.0)**
- Build from a clean clone (`scripts/build_release.sh 0.1.0`): 20 tests passed in the image;
  `docker compose config` valid.
- Image: linux/amd64; the SHA-256 values are in `dist/SHA256SUMS` and `dist/IMAGE-0.1.0.txt`.
- Trial deployment on Docker:
  - removed the image, loaded it from the `.tar`, and started the stack from
    `dist/docker-compose.portainer.yml` (host port overridden to 18092);
  - `/health` OK and Docker health `healthy`;
  - `restart: unless-stopped`, 2 CPUs and 2 GB limits, network `solaris-elg-net`, volume
    `solaris-elg-data`;
  - after the stack was taken down and re-created on the same volume, the settings were
    kept.
  - The trial stack and volume were removed afterwards. No existing service was stopped.
- **Not done:** an import in the Portainer UI itself. Portainer is not reachable from this
  session, so only the Docker equivalent above was verified.

**Deployment to Portainer (2026-12-14)**
- Target: Portainer CE 2.33.7 at 192.168.10.19:9000, environment 3 "local" (Docker 29.3.0,
  x86_64, 4 CPUs, 7.6 GB RAM).
- Through the Portainer API:
  - loaded `solaris-elg-0.1.0.tar`; image ID on the host is the config digest
    `7862a566…`, the same image;
  - created stack 16 `solaris-elg` from `dist/docker-compose.portainer.yml` (ELG_PORT 8091,
    2 workers, 2 CPUs, 2 GB).
- Result:
  - container `healthy`, `restart: unless-stopped`, network `solaris-elg-net`, volume
    `solaris-elg-data`;
  - UI and `/vendor/plotly.min.js` served; empty state shown;
  - SOLARIS on 8090 unaffected.
- No data downloaded yet (Run Quick not pressed).
- Future releases: `scripts/deploy_portainer.sh <version>` (token read from
  `~/.portainer-elg.env`, never stored in the repository).

## 2026-12-14 — version 0.2.0

**Before any target forecast**
- `protocol.yaml` was written. The forecast unit (NEOWISE pass, visits sharing the 30-day
  optical window merged) was decided on window geometry only (R-E3, R-E4).
- Simulation and forecast run times were measured on fully synthetic series (0.4 s per
  realization).
- The server's 0.1.0 Quick run (job 1, `ingest`) had finished before this work started.

**Dev run** (volume `elg-dev-data`, ELG-4 only)
1. `ingest` ELG-4.
2. `analysis`: freeze → 1782 synthetic realizations → forecast → controls.
   - Protocol `9811228f07d5` was frozen as confirmatory.
   - The first ELG-4 forecast (the unblinding) was recorded in `state.json`.
3. **Controls, first attempt:** one NEOWISE TAP query per star took about 2.3 min per star
   (3 h for 75). The job was cancelled.
   - IRSA TAP accepts uploaded position tables when the VOTable has unique column names and
     the query uses `AS` aliases.
   - Batch queries of 25 positions replaced the per-star NEOWISE queries.
   - Rerun: 16 min, of which ZTF took most.
4. **Result:** only 1 of 50 controls passed the frozen amplitude rule (R-E7).
5. **Changes after unblinding:**
   - the verdict now names the threshold, power and control state separately;
   - the Δ of excluded candidates is shown as descriptive only;
   - the axis labels of the power plot were fixed.
   - None of these changes a model, rule or threshold.

**Tests:** 30 tests pass (9 new; synthetic fixtures only). They cover:
- the protocol order;
- the past-only optical feature;
- the merging of passes;
- the leakage check;
- the positive control against red noise;
- every scenario running;
- Holm;
- the TAP upload encoding.

## 2026-12-14 · 0.2.1 · Sky screen

- New `/api/sky` and `/api/sky/{code}` read local files only (target declarations, Gaia
  results, the controls pool as downloaded); no archive is queried.
- Galactic and ecliptic coordinates with astropy. ELG-4 l = 3.7°, b = +66.2°; ELG-1
  l = 64.6°, b = +50.4°; ELG-5 l = 126.5°, b = +40.3°. Ecliptic latitudes 26°, 59°, 63°.
- ELG-4 field: 131 pool stars (1 kept, 39 amplitude, 27 infeasible, 8 crowded, 56 not
  downloaded); no other Gaia source within 15″ of ELG-4.
- Withdrawn ELG-2/3 are drawn from their designations (approximate) and labelled as such.
- Optional imagery: Aladin Lite v3 and HiPS from CDS, loaded only on a click; nothing in the
  analysis uses it.
- Overview card: the fixed text "forecast test pending (0.2.0)" replaced by the analysis verdict.
- No model, rule, threshold or protocol changed; protocol SHA unchanged. The code SHA changes
  (new module), so results of 0.2.1 runs carry a new code SHA.
- Tests: 31 pass (1 new: designations, coordinate frames, sky endpoints).

## 2026-12-14 · 0.3.0 · Information layer (development volume, ELG-4)

1. `secondary.yaml` written; `protocol.py` generalised (`which = primary | secondary`, own state
   file `state-secondary.json`). The primary state is untouched.
2. **Prototype look before freezing.** A development script printed ELG-4 metrics before the
   secondary protocol was frozen. Disclosed in `secondary.yaml` (`notes_before_freeze`).
3. Run-length check (sampling geometry only): no ZTF bin width from 2 to 10 d gives ≥ 96 bins in
   runs of ≥ 24, so equal-cadence measures are N/A for ELG-4; the 3-d / 96-bin rule was kept.
4. WISE recovery used only a sinusoid, which is time-reversible and cannot test an
   irreversibility estimator; a sawtooth was added (methodological correction).
5. Job #5 (dev): r-band skewness −11.6 at 3 d, traced to one exposure (night 59301, chi 10.9,
   sharp 0.88). PSF screen added to the secondary protocol (1 of 1470 exposures removed).
6. Job #6 (dev, final protocol): 638 synthetic realizations in < 1 min; 20 tests, none at
   q ≤ 0.05; control pool metrics for 66 stars.
7. Tests: 41 pass (10 new: separate freeze, estimator limits, physical-lag pairs, OU timescale,
   Kalman white-noise limit, dips vs null, PSF screen, admissibility, recovery N/A, BH).

## 2026-12-14 · 0.3.0 on the server; 0.4.0 · exploratory analyses (development volume)

- Server: 0.3.0 deployed (user's request); information layer job 3 (user's request) froze the
  secondary protocol `d69de89ad3e5`; 27 tests, none at q ≤ 0.05.
- 0.4.0: `exploratory.yaml` written before any variant or dip statistic was computed; known
  beforehand are listed in its `notes_before_freeze`. `forecast.py` takes `ir_band`,
  `optical_lag_days` and `design.train_window_units` with defaults that reproduce the primary
  test exactly (tested; the dev reference variant gives Δ = −0.120 as the confirmatory run).
- Dev job 7 failed: YAML reads a key named `null` as None. Renamed to `null_model` before any
  target value was computed (job 7 stopped while reading the protocol).
- Dev jobs 8–9: 1881 variant and 398 dip null realizations, about 4 min. R-E9.
- Plot layouts now merge axis styles (grid colours were lost when a view set an axis).
- Tests: 48 pass (7 new: defaults reproduce the primary, lag shift, training window, grid,
  injected dips found with fall/recovery, Kaplan–Meier and binomial, separate protocol).

## 2026-12-14 · 0.4.1 · constellations on the sky map (presentation only)

- 16 stick figures (traditional shapes) and 13 named bright stars in `frontend/data/constellations.json`.
  Positions: 124 of 127 matched to 2MASS PSC (IRSA) within 0.1°; two typed positions were wrong
  (α Com, θ¹ Tau), corrected and re-matched; ζ UMi is saturated in 2MASS and keeps its catalogue
  value (listed as `unverified`). A test checks every figure star lies in its own IAU constellation.
- Targets: ELG-4 Boötes (about 5° from Arcturus), ELG-1 Hercules, ELG-5 Camelopardalis (astropy, IAU boundaries).
- No analysis, protocol or result changed.

- Server: 0.4.1 deployed (user's request; no job was running); exploratory job 4 (user's
  request) froze `1f092a8c7dff`; results identical to the development volume.

## 2026-12-14 · 0.5.0 · controls v2 (variability first) and the January 2024 check

- User's choice: select controls by Gaia variability first. `controls_v2.yaml` copies every
  analysis section of `protocol.yaml` unchanged (tested) and adds only the control selection;
  its `notes_before_freeze` list what was known (target Δ −0.120, 0.2.0 controls 1/50).
- Gaia feasibility before freezing: within 30°, 34 matched stars within ×3 of the variability;
  the whole ZTF sky was needed.
- Dev job 10 cancelled: 25° Gaia cones near the plane timed out at IRSA with nothing returned.
  Changed before any control was evaluated: 10° tiles, centres away from the plane, 900 s
  timeout, 3 parallel queries (protocol text updated and noted before its freeze).
- Job 11 failed (one tile "ran but timed out" at IRSA): cones now split into 7 sub-cones, up to
  depth 2. Job 12 failed after the tiles (empty tiles without dtypes); columns cast to numbers.
  Job 13 failed in the forecast of a control with no NEOWISE units (empty table, object
  dtype); unit columns cast to numbers. None of these touched a control's result. Job 14: R-E11.
- `scripts/neowise_epoch_check.py`: per-pass medians of single exposures for ELG-4 and the 0.2.0
  field pool (cached data). R-E10.
- Tests: 53 pass.


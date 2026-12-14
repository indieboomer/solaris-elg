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

# RESULTS

Only real archive data appear here. Test fixtures (synthetic) never do.

## Version 0.1.0 — first real run (2026-12-14)

Run on a clean volume: `ingest` (3 targets) then `prepare` (offline rebuild).

| | |
|---|---|
| Hypothesis source | `pharaouk/elg-discoveries` pinned at `725449a18078b6e8ebd713f78a392c50adfeb6b7` (commit 2026-12-14 05:00 UTC) |
| Gaia | ESA archive answered "Temporarily unavailable" for DR4 and DR3, so the IRSA copy of **DR3** was used |
| Transfer | 1.21 MB in 67 requests (estimate 2.9 MB) |
| Duration | 10.8 min, dominated by the NEOWISE TAP queries (~2.5 min each) |

### R-E1 Identification

For all three targets, the declared source number exists in **Gaia DR3** at the declared
position (separations 0.06″, 0.10″, 0.06″). There are no other Gaia sources within 15″, and
AllWISE `nb = 1`. No blending flag is raised.

The author calls the numbers "DR4"; DR4 could not be queried in this run, so the DR4 identity is
not checked. ELG-4 has `phot_variable_flag = NOT_AVAILABLE` in DR3, while the author reports
"VARIABLE" from DR4.

### R-E2 ELG-4: the author's counts are reproduced by definitions listed in advance

| Claim (author) | Re-download | Matching definition |
|---|---|---|
| 1470 ZTF points | 1617 rows within 2″ → **1470** | `catflags = 0`, **all filters (g 575 + 27, r 782 + 56, i 177 before the cut) and all 5 ZTF object ids** |
| 306 NEOWISE exposures | 311 → **306** | `qual_frame > 0` |
| 22 NEOWISE visits | 25 (1-day rule) / 23 (5 d) / **22 (30 d)** | grouping by gaps > 30 d |
| visit W1, W2 | 22 of 22 author visits matched | median ΔW1 = +0.0006 mag, ΔW2 = −0.0002 mag, max \|ΔW2\| = 0.017 mag |
| r = +0.81 (ZTF vs NEOWISE) | not reproduced | method not documented (band, pairing, window, correlation) |

The frozen repository does not contain the ZTF light curve, only 139 ALeRCE difference-image
alerts. Level-1 reproduction of the ZTF claims is therefore impossible; the count is reproduced
at level 2 (re-download).

The 1470 points mix three filters and five object ids with their own zero points. **If** the
author's r = +0.81 was computed on such mixed points, filter and zero-point composition could
produce structure. This is a hypothesis to examine, not a finding.

The same rules reproduce the author's counts for ELG-5 (23 ZTF points; 514 NEOWISE exposures;
20 visits with the 30-day rule) and ELG-1 (529 NEOWISE exposures; 22 visits with the 30-day
rule).

### R-E3 Optical coverage decides feasibility

| Target | ZTF rows clean (raw) | ZTF fields | r nights | NEOWISE visits (1 d) | usable visits* | forecastable (seasons) | Primary test |
|---|---|---|---|---|---|---|---|
| ELG-4 | 1470 (1617) | 529 (primary) + 1575 | 467 | 25 | 12 | 6 (4) | technically feasible, at the minimum |
| ELG-1 | 89 (94) | 1720, 1760 (secondary only) | 30 | 32 | **0** | 0 | **not feasible** |
| ELG-5 | 23 (26) | 1887 (secondary only), r only | 14 | 27 | **0** | 0 | **not feasible** |

\* ≥ 3 distinct ZTF r nights in the 30 d before the visit start (coverage only, no flux used).

A 30″ check confirms this is real sky coverage, not a matching problem: ELG-1 and ELG-5 fall
only in ZTF secondary-grid fields, which are observed rarely. With the frozen feature definition
and no band substitution, ELG-1 and ELG-5 have status **insufficient data** for the primary test.

### R-E4 ELG-4 visit boundaries matter

With the 1-day rule, some NEOWISE passes split into two visits. For example, visits 25 and 26
(2023) share the same optical window. Such pairs are not independent forecasts.

0.2.0 must decide, on simulations and before seeing any forecast, between:
- the 1-day rule with a correction for shared windows; and
- a pass-level grouping (≈ the author's 30-day visits, which would leave fewer forecasts).

Whichever is chosen, the visit-definition sensitivity has to be reported.

### Status per target (0.1.0)

| Target | Scientific status | Independence |
|---|---|---|
| ELG-4 | data ready; forecast test pending (0.2.0) | retrospective |
| ELG-1 | insufficient data (optical coverage) | retrospective |
| ELG-5 | insufficient data (optical coverage) | retrospective |

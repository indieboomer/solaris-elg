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

### Status per target (0.1.0, superseded by 0.2.0 below)

| Target | Scientific status | Independence |
|---|---|---|
| ELG-4 | data ready; forecast test pending (0.2.0) | retrospective |
| ELG-1 | insufficient data (optical coverage) | retrospective |
| ELG-5 | insufficient data (optical coverage) | retrospective |

## Version 0.2.0 — frozen protocol, first forecasts (2026-12-14)

- **Run:** development volume (port 18091), ELG-4 only. The deployed instance repeats it for
  all three targets from its own volume, with its own protocol freeze.
- **Protocol:** `9811228f07d5ef6cb523d282209fb8976887a62e5720379fbb773ecec8b40088`, frozen as
  confirmatory before the first target forecast.
- **Seeds:** simulation and control seeds are fixed (20261214), so the results are
  deterministic for the same input tables.
- **Code changes after unblinding:**
  - The download path of the controls was changed (batch NEOWISE queries).
  - The wording of the verdict was changed.
  - No model, rule or threshold was changed.
  - Each result file records its own code SHA.

### R-E5 ELG-4: no predictive gain from the optical history

- **Forecast units:** 22 NEOWISE units (passes), 11 of them usable with ≥ 3 ZTF r nights.
  - This gives 5 forecasts in 4 seasons; 0.1.0 counted 6 visits.
  - The difference: visits 25 and 26 are one pass, and a usable unit now also needs
    ≥ 5 earlier nights per ZTF object id for its reference.
- **Result:** Δ = **−0.120 ± 0.149 nats per unit** (mean ± standard error, 5 units). MAE of
  M1 − M0 = +0.091 mJy, so M1 forecasts worse.
- **Per unit:** +0.099, +0.040, −0.692, +0.084, −0.133. Removing the 2023 season gives
  Δ = +0.023; every other leave-one-out value stays negative (−0.12 to −0.18).
- **Model choice:** the constant model carries ≥ 97 % of the AICc weight. W2 of ELG-4 shows
  no detectable trend or red noise over the training period.
- **Leakage check:** passed. Every W2 flux and optical feature after the cut-off was
  replaced; the earlier forecasts and hyper-parameters were bit-identical.

### R-E6 Power: the ELG-4 test cannot exclude the minimal effect

All values in this section come from synthetic data in the real ELG-4 sampling, M = 99 per
configuration.
- **Threshold:** Δ95 under red noise = 0.222 nats. Measured false-alarm rates:
  - measurement noise: 0.01;
  - spots: 0.05;
  - dust occultation: 0.09;
  - common trend: 0.10;
  - neighbour blend: **0.18**. A shared contaminating source is the natural process that
    best imitates an optical → IR link.
- **Power** (share above the threshold):
  - at lag 0: 0.23, 0.33, 0.30, 0.53 for an optical share of 25, 50, 75, 90 % of the W2
    variance;
  - at lag 90 d: ≤ 0.12.
- **At the frozen minimal effect** (50 %, lag 0), power is **0.33**, below the 0.8
  requirement. With 5 forecasts, a null result is uninformative.
- **Percentile of ELG-4's Δ in each null distribution:** 23–35 %, i.e. typical of every
  natural scenario.

### R-E7 ELG-4 is optically more variable than matched stars; controls not exchangeable

- **Pool:** 131 Gaia DR3 stars within 5° matched in G, BP−RP and parallax. The best 75 were
  downloaded.
- **Lost candidates (74):**
  - 27 had no feasible test (ZTF r coverage);
  - 8 were crowded;
  - 39 had a training-period ZTF r amplitude 3.4–5.9 times smaller than ELG-4's (ratio
    0.17–0.29; ELG-4: robust sd 4.9 %).
- **Kept:** 1 control instead of 50. The p-value is not interpretable (resolution 0.5).
- **Status:** the frozen rule did what it is for — it shows that ELG-4 is not exchangeable
  with stars of the same brightness, colour and distance.
- **Descriptive only (not used for p):** the Δ of the 39 amplitude-excluded stars has a
  median of −0.081, and 54 % of them have Δ ≥ ELG-4's. ELG-4's Δ is unremarkable even among
  them.
- **Open question for 1.0.0:** is the larger optical scatter of ELG-4 astrophysical (activity
  of a ~105 pc red dwarf) or instrumental (its ZTF fields/CCDs)? The answer needs a control
  group matched on amplitude from a wider field, defined in a new protocol version.

### Status per target (0.2.0)

| Target | Primary test | Δ (nats/unit) | Power at minimal effect | Controls | Verdict |
|---|---|---|---|---|---|
| ELG-4 | computed (5 units, 4 seasons) | −0.120 ± 0.149 | 0.33 | 1 of 50 (not exchangeable) | no gain above the simulated threshold; underpowered |
| ELG-1 | not feasible | – | – | – | insufficient data (optical coverage) |
| ELG-5 | not feasible | – | – | – | insufficient data (optical coverage) |

Holm over the three tests: every adjusted p = 1. Nothing in these results bears on life or
technology. A forecast gain would measure shared predictive information only.

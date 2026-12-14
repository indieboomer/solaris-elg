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

## Version 0.3.0 — information layer (exploratory; development volume, 2026-12-14)

Secondary protocol `secondary.yaml`, frozen separately from the primary protocol. ELG-4 only on
the development volume (the server run follows). All null and recovery series are synthetic.

### R-E8 ELG-4: no structure beyond a matched OU process once one bad exposure is removed

- **A single exposure made a "strange pattern".** In a first development run the r band showed
  increment skewness of −11.6 at 3 d (null 5–95 %: −0.45 … 0.59), a predictive gain far above
  the null and an OU timescale of 16 d. All of it came from one ZTF r exposure (night 59301,
  15.17 mag instead of 13.5; PSF fit chi 10.9, sharp 0.88; catflags 0; no counterpart in g one
  day before and three days after). Without it the skewness is −0.27 and the r timescale 250 d.
  The secondary protocol now screens PSF fits (chi ≤ 4, |sharp| ≤ 0.25): 1 of 1470 exposures
  removed. This was decided after that look and is recorded in the protocol itself.
- **Admissibility.** Measures that need an equal cadence (permutation entropy, LZ, block
  entropies, ordinal irreversibility) are N/A for ZTF: no run of 24 consecutive 3-d bins exists,
  and no bin width from 2 to 10 d gives the 96 bins required. WISE: 25 visits with 316 regular
  exposures; W1 ordinal metrics pass recovery, W2 do not (too noisy).
- **Recovery.** MI at 100 and 300 d, the most-unusual-season statistic, and (g) skewness at
  30 d do not recover injected structure at this sampling (AUC < 0.7): N/A.
- **Results (screened).** 20 tests with a defined p; smallest p: g memory gain 0.035, g
  predictive gain 0.040, W1 ordinal irreversibility 0.060; **none at q ≤ 0.05** after BH.
  Most unusual season: 2023 (MI at 3 d), not testable (N/A).
- **Control pool (descriptive).** 66 downloaded stars with ≥ 60 r nights have amplitudes 0.001–
  0.02; ELG-4 has 0.08. Their short-lag MI is near zero because their variability is below the
  noise, so the pool cannot serve as a reference for ELG-4's metrics (SOLARIS R8).
- **Reading.** ELG-4's optical variability is consistent with a linear Gaussian process with a
  timescale of months (r: 250 d, g: 207 d). Nothing here bears on life or technology.
- **Consequence for the primary test.** The confirmatory 0.2.0 record is not changed. Its optical
  feature is a median of ≥ 3 nights, so a single exposure has little leverage; a PSF-screened
  variant will be run as an exploratory analysis in 0.4.0.

### Server run of 0.3.0 (2026-12-14)

Secondary protocol `d69de89ad3e5` frozen on the server, job 3. ELG-4 as on the development
volume; ELG-1 (30/31 r/g nights) and ELG-5 (14/0) have too few ZTF nights (N/A), their WISE
ordinal metrics are computed. 27 tests, none at q ≤ 0.05.

## Version 0.4.0 — exploratory variants, memory, dips (development volume, 2026-12-14)

### R-E9 ELG-4: one simultaneous brightening, not a repeatable optical → IR relation

- **Variants.** 19 of 33 variants are feasible (lags of 90–180 d and the g band with a 30-d window
  lose optical coverage). Every W2 variant has Δ ≤ 0 (−0.44 … −0.01). The PSF-screened primary
  variant gives the same Δ (−0.120) as the confirmatory test: the one bad exposure did not enter it.
- **W1 variants** with no lag have Δ ≈ +0.9 … +1.2 nats (p 0.01–0.02 against their red-noise
  nulls), but with standard errors of ±1.1 … ±1.3. The whole effect is **one unit** (January
  2024): the optical was at its brightest (+25 % in r), W1 was 5 % above its level and M0 missed
  it by 4σ; that unit alone contributes +6.4 nats. Without the 2024 season Δ is −0.28. In W2 the
  same unit rose by 3 % but M1 predicted a fall. After BH FDR (19 tests) the smallest q is 0.063.
- **Memory.** The long W2 history forecasts better than the last 4 units (+1.5 ± 1.8 nats per
  unit, 5 units): descriptive, uncertain.
- **Dips.** r: no event (null mean 0.21). g: 3 events of about 10 % depth on 2 nights each
  (null mean 0.25, p = 0.015, q = 0.071); falls of 3–20 d, recoveries of 1–6 d (recovery faster
  than the fall, not the dust-like pattern); 2 of 3 coincide with r nights below −2σ, the third
  has no simultaneous r night.
- **Reading.** Nothing passes the FDR. The one notable episode is a joint brightening of the
  optical and the near-infrared in early 2024, the kind of change a photospheric (activity)
  episode or a calibration step would give; one event cannot separate them. Nothing here bears
  on life or technology.

### Server run of 0.4.0/0.4.1 (2026-12-14, job 4)

Exploratory protocol `1f092a8c7dff` frozen on the server. ELG-4 identical to the development
volume (reference variant Δ −0.120; W1 variants p 0.01–0.02; g dips 3 events, p 0.015);
ELG-1 and ELG-5: no feasible variant, too few nights for dips. 19 tests, none at q ≤ 0.05
(smallest q 0.063).

## Version 0.5.0 — controls v2 and the January 2024 check (development volume, 2026-12-14)

### R-E10 ELG-4 January 2024: brightening is the star's own, not a field-wide systematic

Single NEOWISE exposures (`scripts/neowise_epoch_check.py`, exploratory, no protocol). The pass at
MJD 60326.7 has 11 exposures, W1 30.8–32.4 mJy; pass median 31.10 mJy, +4.0 % over the median of
the other 28 passes (z = 2.3 against the pass's own scatter); W2 +1.6 % (z = 0.8). The 74 field
stars of the 0.2.0 pool (≤ 5°), same pass ±15 d: W1 median +0.06 % (5–95 %: −0.92 … +0.83 %),
W2 median −0.28 % (95 %: +0.72 %). ELG-4 lies above every field star in both bands, so the pass
is not a calibration offset. But it is the highest of ELG-4's 29 passes in a range of
29.2–31.1 mJy, and the next pass (MJD 60487.6) is also high (30.76). It is consistent with the
star's own variability; one high pass is not evidence for a separate event.

### R-E11 ELG-4 controls v2: enough comparable stars on variability, amplitude and coverage; not on W2 S/N

Protocol `controls_v2.yaml` (`f5fb489026e1`, frozen on dev; re-analysis, the target Δ was known).
Gaia DR3 stars within ×1.5 of ELG-4's variability index (0.081) over the ZTF sky
(dec ≥ −28°, |b| ≥ 20°; 170 tiles of 10°): 175 candidates, all downloaded.

- Lost 151: 92 primary test not feasible (optical coverage), 55 crowded, 4 ZTF training
  amplitude outside ×2. Kept **24** (minimum 19).
- Balance (target percentile among controls): variability index 79 % (yes), ZTF training
  amplitude 25 % (yes), **W2 S/N 100 % (no: 221 vs controls 34–209, 95 % 190)**; reported only:
  n_test 5 vs median 5 (71 %), G 29 %, BP−RP 83 %, parallax 96 %, |b| 100 %.
- Δ: target −0.120; controls median −0.026, 95 % 0.665. 19 of 24 controls have Δ ≥ target:
  p = 0.80 (resolution 0.04).
- Frozen rule: not interpretable (not exchangeable on W2 S/N). Descriptively, ELG-4's Δ is
  ordinary among stars of the same variability; the higher S/N of ELG-4 would make a real
  optical term easier, not harder, to see.
- Variability-first selection solved the 0.2.0 problem (amplitude: 1/50 kept, now 24/175, with
  the amplitude centred). Controls cannot add power: ELG-4 still has 5 test units.

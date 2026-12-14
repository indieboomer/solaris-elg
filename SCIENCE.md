# SCIENCE — methods of SOLARIS-ELG

Version 0.1.0. This file records what the instrument does, in the order the data flow. The
parameters of the forecast test (§5) are initial design values from the brief; they are
verified on simulations and controls and frozen in `protocol.yaml` in 0.2.0 before any forecast
of a target is computed.

## 1. Question and limits

Can the optical brightness history of ELG-1, ELG-4 or ELG-5 forecast the next mid-infrared
(W2) visit better than the infrared history alone, instrumental covariates and the behaviour of
similar stars? Does such an effect survive known natural processes?

- No object is assigned a probability of life or technology; there is no aggregate anomaly score.
- "Insufficient data" is a valid outcome and is reported as such.
- All three targets were selected by their author with access to the same ZTF and NEOWISE
  data. Every result from these archives is therefore **retrospective and exploratory**. An
  independent test needs observations the author did not use (§6).
- The direction of any predictive relation is not interpreted causally.

## 2. Hypothesis source and audit

The author's repository is read **as data** at a pinned commit SHA (`audit_sync`): object READMEs
(status banners), `data/*.csv|json` (frozen tables) and the author's scripts as text. Nothing is
executed; images are not fetched. Every sync is kept (`results/audit/<sha>/`). A changed status
is shown next to the previous one, and the sample is never replaced silently. ELG-2 and ELG-3
are listed as withdrawn (author audit of 2026-12-13) and are never used as controls.

Three levels of evidence are kept apart:
1. **Reproduction** — the author's frozen tables, recomputed with our code.
2. **Re-download** — the same observations fetched again from the primary archives. This checks
   processing, not independence.
3. **Independent verification** — only observations not used for the selection. None exist in
   0.1.0.

## 3. Archives and identification

| Source | Service | Content |
|---|---|---|
| Gaia | ESA TAP (`gaiadr4`, then `gaiadr3`), fallback IRSA `gaia_dr3_source` | astrometry, photometry, neighbours within 15″ |
| ZTF | IRSA light-curve service (PSF photometry, current public DR) | g, r, i single exposures, all object ids |
| NEOWISE | IRSA TAP `neowiser_p1bs_psd` | W1, W2 single exposures 2013–2024 |
| AllWISE | IRSA TAP `allwise_p3as_mep`, `allwise_p3as_psd` | W1–W4 epochs 2010–2011; catalogue W1–W4 and 2MASS for the SED |

- Every request is logged with its URL, query, UTC time, release label, size, SHA-256 and record
  count (`archive_requests`). Responses are written once, atomically and read-only to
  `/data/raw/<source>/<sha256>.<ext>`. Identical requests are served from the cache, so the
  analysis can be repeated offline. HTML error pages and TAP error documents are recognised and
  never stored as data.
- **Identifiers.** The declared identifiers are labelled "Gaia DR4" by the author. The release
  actually used is recorded. The match is decided by position, and a source number is never
  assumed to be the same object in another release.
- **Positions.** The Gaia position is propagated with its proper motion to the epoch of each
  survey before the cone search (5″), and again to the epoch of every row. Rows farther than
  2″ from the position at their own epoch are rejected.
- **Neighbours.** Gaia sources within 6″ (the WISE beam) and less than 4 mag fainter, a match
  offset above 1″, or an AllWISE `nb > 1` mark the flux assignment as uncertain. That blocks a
  physical interpretation of the target's flux.
- If an archive is unavailable, the run continues with the other paths. A CSV export can be
  imported with a manifest entry marked "import".

## 4. Preparation (Series contract of SOLARIS)

- **Time.** Archive MJD (UTC) is converted to barycentric BJD_TDB (Palomar site for ZTF,
  geocentre for WISE), with `t = BJD_TDB − 2400000.5`. astropy is configured never to
  download IERS tables, so offline replays give identical numbers.
- **Flux.** Magnitudes are kept. Flux in mJy is added with propagated errors: ZTF on the AB
  scale (3631 Jy); WISE with the Vega zero points W1 309.540, W2 171.787, W3 31.674 and
  W4 8.363 Jy. Filters and zero points are never mixed. ZTF object ids (fields/CCDs) stay
  separate series.
- **Cuts** are identical for targets and later for controls, and each is logged with rows
  before and after.
  - ZTF: `catflags = 0`, an existing error, brighter than the image limit.
  - WISE: `qual_frame > 0` (NEOWISE), `qi_fact > 0`, `saa_sep > 0`, no W1/W2 moon masking,
    W1/W2 `cc_flags = 0`, W1 and W2 uncertainties present.
  - Both versions (raw = only the match cut; clean) are kept and shown.
- **ZTF nights.** Nights run from Palomar local noon to noon. Flux is inverse-variance
  weighted per night, band and object id.
- **WISE visits.** A new visit starts after a gap of more than 1 d (brief default). Per visit:
  the weighted mean flux and a standard error equal to the larger of the formal and the scatter
  error; the number of exposures; the reduced χ² inside the visit. Exposures within a visit are
  never counted as independent forecasts.
- **Seasons** are separated at the target's solar conjunction, with the same rule for every
  instrument. Nothing is interpolated across seasonal gaps.
- **SED.** Catalogue photometry (Gaia, 2MASS, AllWISE) is kept apart from the light curves.
  W3/W4 values with `ph_qual = U` are upper limits. No multi-year W3/W4 curve is built from
  catalogue averages. A W2 forecast says nothing about the cool component seen in W3/W4.

## 5. Primary test (0.2.0, initial values)

For each NEOWISE visit *j*, the mean W2 flux is forecast from data available **before the visit
starts**. The optical feature is the median relative ZTF r flux in the previous 30 days, from at
least 3 distinct nights.
- **M0:** earlier W2 visits, time gaps and instrumental covariates known in advance (constant,
  trend, Ornstein–Uhlenbeck with measurement errors).
- **M1:** M0 plus the regularised optical coefficient.
- **Window:** expanding training window; at least 6 complete training visits and 4 forecasts
  in 2 or more seasons (technical minimum; interpretability is decided by a separate power
  test).
- **Result Δ:** the mean over forecast visits of log p(W2 | M1) − log p(W2 | M0), in nats per
  visit, with predictive and measurement uncertainty. The MAE difference, per-visit
  contributions, leave-one-visit and leave-one-season are also reported.

The 0.1.0 coverage check (`feasibility` in each target's summary) applies only the coverage part
of this rule. No flux value is used, so it cannot leak into the test.

## 6. Independence

All ZTF and NEOWISE data up to the author's selection date may have been inspected by the
author. An independent check requires observations with known non-use, for example epochs after
the pinned audit date or survey data the author did not query. When none exist, the status is
"retrospective analysis" and forecasts are recorded for future checking.

## 7. Methodological findings carried over from SOLARIS (R1–R10)

Information metrics degrade with cadence, gaps and noise. They depend strongly on variability
amplitude and stellar type. Testing only the longest segment can miss events (Kepler: the dips
of KIC 8462852 were outside the longest quarter).

Rules applied here:
- report every season;
- match controls on amplitude and type;
- repeat any "most unusual season" selection inside the simulations;
- do not transfer any Kepler calibration to ZTF or WISE.

## 8. Podsumowanie naukowe (PL)

**Pytanie.** Czy optyczna historia jasności ELG-1, ELG-4 lub ELG-5 pozwala przewidzieć następną
wizytę w podczerwieni (W2) lepiej niż sama historia podczerwieni? Czy taki efekt przetrwa
uwzględnienie znanych procesów naturalnych?

**Wersja 0.1.0.**
- **ELG-4:**
  - Liczby autora odtwarzają się z pierwotnych archiwów:
    - 1470 punktów ZTF to wszystkie pomiary z `catflags = 0` w filtrach g, r, i, z pięciu
      identyfikatorów ZTF o różnych punktach zerowych;
    - 306 ekspozycji NEOWISE to ekspozycje z `qual_frame > 0`;
    - 22 wizyty odpowiadają grupowaniu z przerwą 30 dni.
  - Jasności wizyt zgadzają się z tabelą autora z medianą różnic około 0,001 mag.
  - Korelacji r = +0,81 nie da się odtworzyć: metoda (pasmo, parowanie, okno) nie jest opisana.
  - Test główny jest technicznie wykonalny, ale na granicy: 12 z 25 wizyt NEOWISE ma pokrycie
    optyczne, co daje 6 prognoz w 4 sezonach.
- **ELG-1 i ELG-5:** leżą wyłącznie w rzadko obserwowanych polach pomocniczych ZTF. Żadna
  wizyta NEOWISE nie ma 3 nocy ZTF r w poprzedzających 30 dniach, więc test główny w obecnej
  formie jest niewykonalny. Status: „niewystarczające dane”. Zamiana pasma nie jest dozwolona.
- **Niezależność:** wszystkie wyniki są retrospektywne, bo autor wybierał cele, mając dostęp
  do tych samych danych.
- **Ograniczenie:** żadna prognoza nie została jeszcze policzona. Protokół zostanie
  zamrożony w wersji 0.2.0, zanim jakakolwiek prognoza celu zostanie obliczona.

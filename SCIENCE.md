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

## 5. Primary test (0.2.0, frozen protocol)

The protocol is `protocol.yaml`. Its SHA-256 is recorded on the data volume
(`/data/protocol/<sha>.yaml`, `state.json`) **before** any target forecast. A target forecast
refuses to run without a frozen protocol, and without finished simulations for the same SHA:
power and the detection threshold therefore exist before any target result. The first frozen
SHA is the confirmatory protocol. A later protocol becomes an *exploratory* run and never
replaces it. Every result file records the protocol SHA, the code SHA (all `elg/*.py`) and
the SHA of the input tables.

**Forecast unit.**
- A unit is a NEOWISE pass. Visits split at gaps > 1 d are merged when they start less
  than 30 d (the optical window) after the end of the previous visit, because such visits
  would share their optical nights. This was decided on window geometry alone (RESULTS
  R-E3, R-E4), before any flux was used.
- Unit flux: the inverse-variance mean of the W2 exposures. Error: the larger of the formal
  error and scatter/√n.
- AllWISE epochs predate ZTF and are not forecast.

**Optical feature x (past only).**
- Window: the median relative ZTF r flux over the nights in the 30 d before the unit starts.
  At least 3 nights are required.
- Each ZTF object id (field/CCD) is referenced to the median of its own **earlier** nights,
  with at least 5 nights. This is the offset model between object ids: no absolute fluxes
  are mixed, and no band substitution is made.

**Models** (Gaussian processes with measurement errors; y and x standardised on the training
set only).
- *constant*: μ + white noise.
- *trend*: μ + γt + white noise.
- *OU*: μ + Ornstein–Uhlenbeck(σ, τ ∈ 30–3000 d) + white noise.
- Linear terms carry Gaussian priors (μ: sd 3; γ: sd 1 per year; β: sd 1) and are
  integrated analytically, so β is a ridge-regularised optical coefficient.
- Hyper-parameters: maximum marginal likelihood on the training units.
- Family weights: AICc on M0. M1 = the same families and weights plus β·x, so M1 differs
  from M0 only by the optical term. With fewer than 8 training units, only *constant* is
  used.

**Design.**
- Expanding window: unit *j* is forecast from all earlier usable units.
- At least 6 training units and ≥ 4 forecasts in ≥ 2 seasons. Otherwise the status is
  "insufficient data", and the target keeps p = 1 in the Holm correction.

**Result.**
- Δ = mean over forecast units of log p(W2 | M1) − log p(W2 | M0) (nats per unit, densities
  in mJy).
- Also reported: the MAE difference, the per-unit contribution, leave-one-unit and
  leave-one-season Δ.
- Δ measures predictive information only. It is not a causal statement.

**Leakage check (on every target run).** All W2 fluxes and optical features after a cut-off
are replaced by random values. The forecasts, family weights and every fitted
hyper-parameter of the units before the cut-off must stay bit-identical.

**Simulations** (synthetic, in the real sampling).
- The target's unit times, unit errors and ZTF r nights/errors/object ids are kept; only
  the fluxes are drawn.
- Amplitudes come from each series separately (noise variance removed), never from their
  joint behaviour.
- Scenarios:
  - measurement noise;
  - red noise (independent OU: optical τ = 60 d, IR τ = 300 d);
  - common trend;
  - 1-day spots (IR/optical amplitude 0.3);
  - dust occultation (≈ 2 dips per year, 20–60 d, IR/optical depth 0.1);
  - neighbour blend (a shared OU component in both bands).
- Positive control: W2 contains a fraction f ∈ {0.25, 0.5, 0.75, 0.9} of its variance from
  the optical latent process, at an IR lag of 0, 30 or 90 d.
- M = 99 per configuration (Quick). The detection threshold is the 95th percentile of Δ
  under red noise. Power is the share of positive-control realizations above it.
- Minimal effect of interest: f = 0.5 at lag 0. Required power: 0.8. Below that, a null
  result cannot exclude the effect.

**Controls** (Quick: 50 per target, seed 20261214).
- Pool: Gaia DR3 within 5° of the target with |ΔG| ≤ 0.75, |Δ(BP−RP)| ≤ 0.25,
  parallax ≥ 0.33 × the target's, RUWE < 1.4. The targets themselves are excluded.
- Candidates are ranked by their distance to the target in (G, BP−RP, log parallax), with
  ties broken by a seeded permutation. The best 1.5 n are downloaded.
- A control is kept if:
  - it is not crowded (no Gaia source within 6″ and < 4 mag fainter);
  - the primary test is feasible;
  - its training-period optical amplitude is within a factor of 3 of the target's.
- Every lost candidate is listed with its reason, and the sample is never topped up at
  random.
- p = (1 + #controls with Δ ≥ target Δ)/(1 + n). No parameter is calibrated on the
  controls.
- A balance table checks the target against the controls' 5–95 % range (G, BP−RP,
  parallax, optical amplitude, W2 S/N, distance on the sky).

**Multiplicity.** Holm over the three primary tests (ELG-1, ELG-4, ELG-5). All targets are
retrospective: they were selected from the same archives.

## 5b. Information layer (0.3.0, secondary protocol, exploratory)

`secondary.yaml` is frozen separately (own SHA and state) and never changes the primary record.
Inputs: clean ZTF exposures after a PSF-fit screen (chi ≤ 4, |sharp| ≤ 0.25), nightly means,
relative flux per object id; WISE single exposures inside visits.

- **Cadence-robust metrics** use physical time: mutual information of equiprobable symbols
  (k = 3) at lags 3, 10, 30, 100, 300 d (pairs within ±20 %, bias-corrected); skewness of
  increments at 3, 10, 30 d (zero for a time-reversible process); one-step-ahead predictive gain
  of an OU model with measurement errors (Kalman filter) over white noise and of the fitted
  timescale over a 3-d one ("memory"), trained on the first 60 % of seasons, scored on the rest.
- **Equal-cadence metrics** (permutation entropy, LZ76, ordinal irreversibility) only on runs of
  consecutive 3-d bins ≥ 24 long, ≥ 96 bins in total, regular sampling inside bins.
- **Null:** Gaussian OU matched to each band by maximum likelihood with the errors, at the real
  times and errors (199 realizations). **Recovery:** 60 realizations each of an injected periodic
  signal and of asymmetric dips; a metric with best AUC < 0.7 is N/A. WISE: null = exposures
  shuffled inside each visit; recovery with a within-visit drift and a sawtooth.
- **Seasons:** per-season metrics; the most unusual season (max robust z) is selected the same
  way in every null realization. One-season-out values show influence.
- **Inference:** two-sided empirical p against the null; BH FDR (q = 0.05) over all defined
  p-values of all targets, bands and instruments. N/A metrics are not in the family.
- **Controls:** the stars downloaded for the primary controls, same screen and metrics,
  shown against amplitude only (no p-value).

## 5c. Exploratory analyses (0.4.0, `exploratory.yaml`)

- **Forecast variants:** the frozen primary protocol with `ir_band` (W2, W1), `optical_band`
  (r, g), `optical_lag_days` (0, 30, 90, 180: the optical window ends that long before the unit)
  and `optical_window_days` (30, 90) changed, plus the primary settings on PSF-screened ZTF. Each
  variant: feasibility from coverage only, 99 red-noise realizations in its own sampling, then the
  target; p = (1 + #null Δ ≥ Δ)/(1 + M). The primary-settings variant is a reference, outside the family.
- **Memory:** M0 with the expanding window vs M0 trained on the last 4 units (descriptive).
- **Dips:** residual from a running median over ±30 d excluding ±5 d (≥ 6 nights), robust σ from
  the MAD; an event is ≥ 2 nights below −3σ joined within 10 d. Fall = minimum − last night above
  −1σ before it; recovery = first later night above −1σ, censored by a gap > 20 d or the end of
  data; Kaplan–Meier median. Confirmation: a night of the other band within 3 d below −2σ. Null:
  matched OU per band (199). Tested: number of events (one-sided) and the fraction of falls faster
  than recoveries (binomial against the pooled null fraction).
- **Inference:** BH FDR (q = 0.05) over all variant and dip p-values of all targets.

## 5d. Controls v2 (0.5.0, `controls_v2.yaml`)

- **Why:** ELG-4's Gaia DR3 variability index sqrt(n_obs)/(flux/error) is 0.081; among 4438
  stars matched on G, BP−RP and parallax within 30° only one exceeds 0.05. Controls matched on
  the catalogue alone are 2–10× quieter, so their Δ answers a different question.
- **Selection:** variability index within ×1.5 of the target; G ± 1.5 mag; BP−RP from −0.45 to
  +0.95 of the target; parallax ≥ ⅓ of the target's; RUWE < 1.4. Sky: Dec ≥ −28° and |b| ≥ 20°
  ("standard") or ≥ 10° ("extended"), queried as 25° cones on a deterministic grid. Ranked by
  a distance in (log variability ratio, G, colour, log parallax); seeded tie-break.
- **After download:** crowding, feasibility of the frozen test, ZTF r training amplitude
  within ×2 of the target's. All passing candidates are kept (no target n).
- **Inference:** p = (1 + #controls with Δ ≥ target Δ)/(1 + n), one-sided; interpretable only
  if n ≥ 19 and the target lies inside the 5–95 % range of the variability index, ZTF amplitude
  and W2 S/N of the controls (G, colour, parallax, |b|, ecliptic latitude reported). Holm over 3.
- **Status:** a re-analysis. The data, design, model and result sections are copied verbatim from
  `protocol.yaml` (tested), so the target Δ is the confirmatory number; the confirmatory record
  is not replaced.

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
- **Ograniczenie (0.1.0):** żadna prognoza nie była jeszcze policzona.

**Wersja 0.4.0 (analizy eksploracyjne).**
- **Warianty testu:** 33 warianty (W1 zamiast W2, pasmo g, optyka wyprzedzająca podczerwień o
  30–180 dni, dłuższe okno, cięcie PSF), każdy z własnym rozkładem zerowym.
- **Wynik:** w W2 żaden wariant nie daje zysku. W W1 zysk jest duży, ale pochodzi z jednej
  jednostki: w styczniu 2024 gwiazda pojaśniała jednocześnie w optyce (+25 %) i w W1 (+5 %).
  Bez sezonu 2024 efekt znika. Po korekcie FDR nic nie przechodzi (najmniejsze q = 0,063).
- **Przygaśnięcia:** w paśmie g trzy płytkie (około 10 %), krótkie przygaśnięcia, w r żadnego.
  Powrót jest szybszy niż spadek, czyli odwrotnie niż przy zaćmieniu pyłem. Po FDR nieistotne.
- **Odczyt:** jedno wspólne pojaśnienie na początku 2024 roku, typowe dla aktywności gwiazdy albo
  skoku kalibracji. Jedno zdarzenie nie pozwala tego rozstrzygnąć. Nic z tego nie dotyczy życia
  ani technologii.

**Wersja 0.3.0 (warstwa informacyjna, eksploracyjna).**
- **Cel:** sprawdzić pomysł SOLARIS, czyli czy zmienność gwiazdy ma strukturę, której nie
  wyjaśnia prosty proces losowy z pamięcią (OU).
- **Pułapka:** pierwszy przebieg pokazał w ZTF r silną asymetrię (nagłe spadki). Cały efekt
  dawała jedna wadliwa ekspozycja z nieudanym dopasowaniem PSF, bez potwierdzenia w paśmie g.
  Po dodaniu cięcia jakości PSF (zapisanego w protokole) efekt znika.
- **Wynik ELG-4:** żadna miara nie odbiega od dopasowanego procesu OU po korekcie FDR (20
  testów). Miary wymagające równej kadencji są niedopuszczalne dla ZTF (za duże luki).
- **Kontrole:** gwiazdy z puli są 4–80 razy mniej zmienne niż ELG-4, więc nie są dla niego
  punktem odniesienia.
- Nic z tego nie dotyczy życia ani technologii.

**Wersja 0.2.1.** Nowy ekran Sky: położenie ELG-1, ELG-4 i ELG-5 na mapie nieba, pola gwiazd
kontrolnych i najbliższe otoczenie (15″). Wszystkie trzy cele leżą wysoko nad płaszczyzną
Galaktyki (b = 40–66°), więc tło gwiazd jest rzadkie. ELG-1 i ELG-5 są daleko od ekliptyki
(58–63°), co daje NEOWISE więcej ekspozycji na wizytę. Pozycje wycofanych ELG-2 i ELG-3 są
przybliżone, odczytane z oznaczeń. Mapa niczego nie liczy i nie zmienia wyników 0.2.0.

**Wersja 0.2.0.**
- **Protokół:** zamrożony (SHA zapisane na wolumenie) przed pierwszą prognozą celu.
- **Symulacje:** policzone w rzeczywistym próbkowaniu przed wynikiem celu.
- **ELG-4, wynik:** Δ = −0,12 ± 0,15 nat na jednostkę. Historia ZTF r nie poprawia, a raczej
  pogarsza prognozę W2.
- **ELG-4, moc:** test ma tylko 5 prognoz, więc jego moc przy zamrożonym minimalnym efekcie
  (50 % wariancji W2, bez opóźnienia) wynosi 0,33. Brak efektu nie wyklucza zatem efektu
  umiarkowanego.
- **Procesy naturalne:** wartość Δ ELG-4 leży między 23. a 35. percentylem rozkładów dla
  wszystkich scenariuszy naturalnych. Najwięcej fałszywych alarmów daje blend z sąsiadem (18 %).
- **Kontrole:** z dopasowanych gwiazd zachowano tylko 1 z 50. ELG-4 ma 3–6 razy większą
  zmienność optyczną niż gwiazdy o tej samej jasności, barwie i odległości, więc kontrole nie
  są wymienne z celem.
- **ELG-1 i ELG-5:** test nadal niewykonalny.
- **Wniosek:** żaden wynik nie wskazuje dodatkowej informacji predykcyjnej. Nic tu nie dotyczy
  życia ani technologii.

# SOLARIS-ELG
is an independent, self-hosted research project investigating whether astronomical objects exhibiting unusual infrared emissions also demonstrate unexpected patterns of information storage, processing, and temporal organization.

Inspired by the discoveries published in the ELG Astronomical Discoveries project (https://github.com/pharaouk/elg-discoveries), the experiment focuses initially on three objects — ELG-1, ELG-4, and ELG-5.

Using public astronomical archives, information theory, time-series analysis, and statistical modelling, SOLARIS-ELG aims to:
- Independently reproduce previously reported anomalies.
- Detect unexpected informational structures across multiple wavelengths.
- Measure predictive relationships between optical and infrared variability.
- Compare candidates against thousands of similar astronomical objects.
- Systematically test natural and instrumental explanations.
The project builds upon the scientific methodology developed for SOLARIS (Search for Observable Life-like Adaptive and Regulatory Information Structures).

SOLARIS-ELG runs independently as a Docker application with an interactive web-based observatory and reproducible research pipeline.

An unexplained anomaly is not evidence of extraterrestrial intelligence. A negative result is a valid scientific result.

Don't search for aliens. Search for information.
Searching for information anomalies in potential technosignature candidates.

---

## Status

**Version 0.5.0** — controls v2 (`controls_v2.yaml`, re-analysis): stars of similar Gaia
variability from the whole ZTF sky, same frozen test; ELG-4: 24 controls kept, matched on
variability and optical amplitude, not on W2 S/N (p = 0.80, not interpretable; RESULTS R-E11).
January 2024 single-exposure check (R-E10). **0.4.1** — sky map with 16 constellation stick figures and bright stars (positions
checked against 2MASS), the IAU constellation of each target, a "targets region" view
(`/?region=1#/sky`) and a 1920×1080 PNG export. **0.4.0** — exploratory analyses under their own frozen protocol (`exploratory.yaml`):
33 variants of the forecast test (W1, ZTF g, optical lag 0–180 d, window 30/90 d, PSF screen),
each with its own red-noise null; memory of the W2 history; dips and recovery in ZTF against a
matched OU null; BH FDR; **Exploratory** screen. **0.3.0** — information layer (first step of 1.0.0): SOLARIS information metrics on
ZTF and WISE under a separately frozen, exploratory protocol (`secondary.yaml`), each checked
for signal recovery in the target's own sampling against a matched OU null, BH FDR over the
family; **Information** screen. **0.2.1** — new **Sky** screen: the three targets (and the withdrawn ELG-2/3) on an
offline all-sky map, each target's controls field and 15″ close field; optional online imagery.
The Overview card now reports the forecast verdict. **0.2.0** — frozen `protocol.yaml`; M0/M1 out-of-sample W2 forecasts with a leakage
check; synthetic simulations (natural scenarios, positive control, power) in each target's
real sampling; matched Quick controls; Holm. Run it from **Controls & Models → Run analysis**
after the download. 0.1.0 brought the repository, stack, audit, ingestion and Object Lab. See [PLAN.md](PLAN.md),
[RESULTS.md](RESULTS.md) and [SCIENCE.md](SCIENCE.md).

## Run

| | |
|---|---|
| Portainer | import `dist/solaris-elg-0.4.1.tar`, add the stack from `dist/docker-compose.portainer.yml`; details in [docs/PORTAINER.md](docs/PORTAINER.md) |
| Development | `docker compose up -d --build` → http://localhost:8091 |
| Tests | `docker run --rm --entrypoint python solaris-elg:0.5.0 -m pytest -q tests` |
| Release | `scripts/build_release.sh 0.5.0` (build, tests, compose validation, `docker save`, SHA256SUMS) |

Defaults: host port **8091** (`ELG_PORT`), volume **`solaris-elg-data`** at `/data`, network
**`solaris-elg-net`**. It runs on a host without SOLARIS and next to it (SOLARIS uses 8090).
Nothing is downloaded at start; the first page offers **Run Quick**.

## Screens

- **Overview** — three target cards (ELG-4 first), audit pin, coverage, scientific status.
- **Sky** — ELG-1, ELG-4, ELG-5 on an all-sky Mollweide map (equatorial or galactic; galactic
  plane, ecliptic, ZTF southern limit, NEP), a target table (l, b, ecliptic latitude, distance,
  coverage, status), each target's 5° field with the controls pool coloured by the reason each
  candidate was kept or lost, and the 15″ field with Gaia neighbours, WISE/ZTF beams and the
  proper-motion track. Drawn locally; imagery from CDS (Aladin Lite) loads only on request.
- **Object Lab** — ZTF and WISE on a common time axis with separate scales, raw/clean,
  flux/mag, seasons, visit details (optical nights before the cut-off), SED, neighbours, cuts,
  archive sources.
- **Controls & Models** — protocol, forecasts, simulations, power, controls (0.2.0).
- **Information** — secondary protocol, the FDR family, per target and band: admissibility,
  metrics vs the matched OU null (synthetic) with recovery AUCs and N/A reasons, seasons and the
  most unusual season, one-season-out influence, WISE inside visits, the control pool by amplitude.
- **Exploratory** — Δ of every forecast variant against its own null, per-unit forecasts of a
  chosen variant, memory, dips (residual curve, events with fall, recovery, censoring and
  confirmation in the other band), the BH family.
- **Experiment Center** — queue (pause, resume, cancel, retry), runs per target, transfer
  estimate, file import when an archive is down, research log.
- **Evidence & Report** — author / reproduction / archive / independent data, the pinned
  source with its correction history, the full request manifest.

## Layout

```
elg/            application (FastAPI), job queue, archive access, preparation, audit, evidence
frontend/       static HTML/CSS/JS, Plotly served locally (no CDN); optional sky imagery from CDS only on request
tests/          offline tests with a fake archive (synthetic fixtures, never shown as data)
docs/           PORTAINER.md
dist/           release files (stack, PORTAINER.md, SHA256SUMS; the .tar is not in Git)
```

Reused SOLARIS code and its revision are listed in [PROVENANCE.md](PROVENANCE.md).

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

**Version 0.1.0** — own repository, stack, volume and job queue; audit of the hypothesis
source; Gaia, ZTF, NEOWISE and AllWISE ingestion; light curves with real points and the WISE
visit table. The forecast test (M0/M1) arrives in 0.2.0. See [PLAN.md](PLAN.md),
[RESULTS.md](RESULTS.md) and [SCIENCE.md](SCIENCE.md).

## Run

| | |
|---|---|
| Portainer | import `dist/solaris-elg-0.1.0.tar`, add the stack from `dist/docker-compose.portainer.yml`; details in [docs/PORTAINER.md](docs/PORTAINER.md) |
| Development | `docker compose up -d --build` → http://localhost:8091 |
| Tests | `docker run --rm --entrypoint python solaris-elg:0.1.0 -m pytest -q tests` |
| Release | `scripts/build_release.sh 0.1.0` (build, tests, compose validation, `docker save`, SHA256SUMS) |

Defaults: host port **8091** (`ELG_PORT`), volume **`solaris-elg-data`** at `/data`, network
**`solaris-elg-net`**. It runs on a host without SOLARIS and next to it (SOLARIS uses 8090).
Nothing is downloaded at start; the first page offers **Run Quick**.

## Screens

- **Overview** — three target cards (ELG-4 first), audit pin, coverage, scientific status.
- **Object Lab** — ZTF and WISE on a common time axis with separate scales, raw/clean,
  flux/mag, seasons, visit details (optical nights before the cut-off), SED, neighbours, cuts,
  archive sources.
- **Controls & Models** — explicitly N/A until 0.2.0.
- **Experiment Center** — queue (pause, resume, cancel, retry), runs per target, transfer
  estimate, file import when an archive is down, research log.
- **Evidence & Report** — author / reproduction / archive / independent data, the pinned
  source with its correction history, the full request manifest.

## Layout

```
elg/            application (FastAPI), job queue, archive access, preparation, audit, evidence
frontend/       static HTML/CSS/JS, Plotly served locally (no CDN)
tests/          offline tests with a fake archive (synthetic fixtures, never shown as data)
docs/           PORTAINER.md
dist/           release files (stack, PORTAINER.md, SHA256SUMS; the .tar is not in Git)
```

Reused SOLARIS code and its revision are listed in [PROVENANCE.md](PROVENANCE.md).

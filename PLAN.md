# Plan

| Version | Scope | Visible result | Status |
|---|---|---|---|
| 0.1.0 | Own repo, stack, volume, queue; audit of ELG-4 (and ELG-1, ELG-5); ZTF and NEOWISE | From an empty volume to a plot with real points and a visit table | ✅ 2026-12-14 |
| 0.2.0 | Frozen `protocol.yaml`, leakage control, simulations, M0/M1, Quick | ELG-4 forecasts or the documented reason why the test cannot run | ✅ 2026-12-14 |
| 0.2.1 | Sky screen (all-sky map, fields, optional imagery); verdict on the Overview card | The three targets and their fields on the sky | ✅ 2026-12-14 |
| 0.3.0 | Information layer: secondary protocol, admissibility, matched OU null, recovery, FDR, Information screen | SOLARIS metrics for ELG-4 with N/A reasons | ✅ 2026-12-14 |
| 0.4.0 | Secondary analyses: optical–IR lags, W1, long vs short history, dips and recovery; PSF-screen variant of the primary test (exploratory) | Lag and dip results in one FDR family | ✅ 2026-12-14 |
| 0.5.0 | Controls v2 (new primary protocol version, exploratory): amplitude-matched controls from a wider field; Standard/Extended | Exchangeable controls or a documented reason | ✅ |
| 1.0.0 | Three targets, controls, secondary analyses, export, deployment tests | Repeatable experiment and an independent Portainer package | |

## 0.2.0 — done

`protocol.yaml` frozen before forecasts; forecast unit = NEOWISE pass; past-only optical
feature with a per-object-id reference; M0/M1 Gaussian-process forecasts with an expanding
window; leakage check on every run; synthetic simulations (6 scenarios + positive control,
M = 99) in each target's sampling; 50 matched Quick controls; Holm. Results: RESULTS R-E5–R-E7.

## 0.3.0 — done

`secondary.yaml` (exploratory, own freeze state); PSF-quality screen of ZTF exposures; cadence-
robust metrics (MI and increment skewness at physical lags, OU predictive and memory gain) and
equal-cadence metrics on admissible segments only; matched OU null and recovery (periodic, dips)
in each band's real sampling; per-season table, most unusual season repeated in the null,
one-season-out influence; WISE ordinal metrics inside visits with a shuffle null; control pool
by amplitude; BH FDR over the family. Results: RESULTS R-E8.

## 0.4.0 — done

`exploratory.yaml` (own freeze state): 32-variant grid (W2/W1 × r/g × lag 0/30/90/180 d ×
window 30/90 d) plus a PSF-screened primary variant, each with 99 red-noise realizations in its
own sampling; memory (expanding vs last 4 units, descriptive); dips from a running median
(±30 d, ±5 d excluded, < −3σ on ≥ 2 nights), fall and recovery assessed separately with
censoring, confirmation in the other band, matched OU null (199); BH FDR. Results: RESULTS R-E9.

## 0.5.0 — controls v2

`controls_v2.yaml` (own freeze state): variability-matched controls from the whole ZTF sky
(Gaia DR3 variability index ×1.5, looser colour and magnitude; "variability first", chosen by
the user 2026-12-14 among three designs); standard (|b| ≥ 20°) and extended (|b| ≥ 10°) scopes;
the identical frozen test; one-sided p; Holm. Panel "Controls v2" on Controls & Models.

## 1.0.0 — to do

Power: ELG-4 is underpowered at the frozen minimal effect (R-E6). 1.0.0 must decide, in a new
protocol version written before any further target result, whether Standard mode can change that
(e.g. W1+W2 joint forecasts or a shorter optical window are *new* protocols, reported as exploratory).
Standard (1000) and Extended (5000) controls, matched on type, colour, brightness, amplitude,
S/N, crowding, field, cadence, seasonality and coverage; IR-excess and dusty-system control
groups; Holm over the three primary tests; information layer (SOLARIS metrics on admissible
segments only); recovery after dips; HTML/MD/CSV/JSON report with run_id, protocol and
manifest; deployment tests (clean checkout, compose validation, restart with the same volume).

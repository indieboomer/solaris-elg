# Plan

| Version | Scope | Visible result | Status |
|---|---|---|---|
| 0.1.0 | Own repo, stack, volume, queue; audit of ELG-4 (and ELG-1, ELG-5); ZTF and NEOWISE | From an empty volume to a plot with real points and a visit table | ✅ 2026-12-14 |
| 0.2.0 | Frozen `protocol.yaml`, leakage control, simulations, M0/M1, Quick | ELG-4 forecasts or the documented reason why the test cannot run | next |
| 1.0.0 | Three targets, controls, secondary analyses, export, deployment tests | Repeatable experiment and an independent Portainer package | |

## 0.2.0 — to do

- `protocol.yaml` (versioned, SHA per run) frozen **before** any forecast of a target is computed.
  Parameters to verify first on simulations and controls: visit gap (1 d by default; the
  author's visits match a 30-day grouping, see RESULTS R-E2), 30-day optical window, 3 nights,
  6 training visits, 4 forecasts in 2 seasons, minimum interesting effect, 80 % power.
- ZTF: one primary photometric system for the optical feature — r band; object ids
  (fields/CCDs) have their own zero points and are not mixed without an offset model.
- M0 (constant / trend / Ornstein–Uhlenbeck with measurement errors), M1 = M0 + regularised
  optical coefficient; expanding window; Δ in nats per visit, MAE difference, per-visit
  contribution, leave-one-visit and leave-one-season.
- Leakage test: changing future measurements must not change earlier forecasts or their
  hyper-parameters.
- Simulations in the real sampling of each target: measurement noise, red noise, common
  trend, spots, dust occultation, neighbour blending, positive control with a known lag;
  false-alarm rate and power vs amplitude and lag; M = 99 (Quick), 999 (Standard).
- Quick controls (50 per target), deterministic subsets with a recorded seed.
- ELG-1 and ELG-5: the primary test is not feasible with ZTF r (0 usable visits, R-E3); keep
  the status "insufficient data" — no band substitution in the primary test.

## 1.0.0 — to do

Standard (1000) and Extended (5000) controls, matched on type, colour, brightness, amplitude,
S/N, crowding, field, cadence, seasonality and coverage; IR-excess and dusty-system control
groups; Holm over the three primary tests; information layer (SOLARIS metrics on admissible
segments only); recovery after dips; HTML/MD/CSV/JSON report with run_id, protocol and
manifest; deployment tests (clean checkout, compose validation, restart with the same volume).

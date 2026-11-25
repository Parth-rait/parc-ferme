# Decisions

What a person has decided. Each entry states the outcome and the documents it changed. Reasons and the alternatives considered are in `docs/MATHEMATICAL_MODEL.md` and the reviews it cites, not here. An entry changes only through a new entry that names the one it replaces.

Cheap, reversible build choices and any field or unit difference found against openf1.org go in the build log at the end, one line each (`BUILD_PROMPT.md`, `CLAUDE.md`).

## 2026-11-25: race and lap model

Decided by Parth in one sitting, from section 11 of `docs/MATHEMATICAL_MODEL.md` and the final review of the third pass. Section numbers below are that file's.

| ID | Subject | Changed |
|---|---|---|
| D01 | Lap-time model and estimator | PLAN.md Tasks 1, 8, 9, Review Focus 4; MATHEMATICAL_MODEL.md 3.2 |
| D02 | Clean laps | PLAN.md Tasks 1, 5, 8 |
| D03 | Safety-car laps and used tyres | PLAN.md Tasks 1, 5, 8, 10, Roadmap |
| D04 | Pit loss and neutralisations | PLAN.md Tasks 1, 5, 6, 9, 10, After the build |
| D05 | Neutralised lap times and passing | PLAN.md Tasks 1, 9, 10, 13 |
| D06 | Legal strategies | PLAN.md Global Constraints, Tasks 10, 11, 12, After the build, Roadmap; MATHEMATICAL_MODEL.md 3.5 |
| D07 | A fifth verdict | PLAN.md Goal, Tasks 1, 8, 9, 12, 15, 20, 22; SPEC.md; CLAUDE.md; BUILD_PROMPT.md; MATHEMATICAL_MODEL.md 3.5 |
| D08 | How accuracy is measured | PLAN.md Task 13, File Structure, Roadmap |
| D09 | Lap solver | docs/LLD.md 2.1, 3.1; PLAN.md Task 6c |
| D10 | Synthetic telemetry generator | PLAN.md Task 6b, Roadmap |
| D11 | What is exempt from leak checks | docs/MATHS_DATA_PIPELINE.md sections 7, 8, 10, 14; PLAN.md Tasks 6c, 9 |
| D12 | The word "established" | docs/investigations/PROTOCOL.md and its two copies under `.claude/` |

### D01 Lap-time model and estimator

Task 8 builds the model and estimator of 3.1. MEDIUM is the reference compound: o_MEDIUM ≡ 0, its column is dropped, and offsets are reported as differences with an identified flag. Each tyre and fuel coefficient has its own prior sd in physical units (defaults τ_k 0.05 s/lap, τ_q 0.002 s/lap², τ_Δo 0.5 s, τ_f 0.02 s/lap), replacing the single `priors.strength`; k_c is pooled across compounds by a hierarchical prior. Columns are centred and scaled before fitting. Residuals are AR(1) within a stint with Student-t innovations (ν = 4, default), fitted by ECM on Prais–Winsten-transformed rows, conditional on the first lap. The fit also returns the posterior covariance of 3.6. `priors_dominant` comes from the prior-influence matrix H (a coefficient whose H diagonal, or H[k_c, f], exceeds 0.5), not from a count of clean laps.

### D02 Clean laps

A clean lap is chosen without the model: race session, green flag, dry, not an in-lap or out-lap, not lap 1, and `gap_ahead_s` above 1.5 s (default, to be set by analysis A7). The rule "within 107 % of the driver's median" is removed. Slow laps that pass the filter are left to the Student-t likelihood. The residual cut (first-fit residual beyond 3.5 × 1.4826 × MAD) is computed only as a sensitivity check reported beside the fit.

### D03 Safety-car laps and used tyres

Tyre age and fuel are counted in green-lap equivalents: a green lap counts 1, an SC lap ω_SC for tyres and φ_SC for fuel, a VSC lap ω_VSC and φ_VSC. A set's age is γ·`tyre_age_at_start` plus its laps in this race so counted. ω, φ and γ are priors with config defaults, to be fitted later on 2023–24 stints that span a neutralisation. Neutralised laps stay out of the fit; used sets stay in.

### D04 Pit loss and neutralisations

Task 9 estimates pit loss as L = t_lane − t_seg + Δ_out (3.3): t_lane from `pits.pit_lane_s` (OpenF1 `lane_duration`), t_seg and Δ_out from telemetry visible at the cut. Sources in order: this race's stops, the same venue in earlier races, the pit-lane length at the speed limit plus a stationary time, then the 22 s default; the output always names its source. In-lap + out-lap − 2 × median is kept only as a cross-check. Under SC and VSC the loss is L − (F − 1)·t_seg with that state's lap factor F; the fixed ratios apply only when t_seg is unknown. Green, VSC and SC are separate states, each with a start probability per race phase (lap 1, then up to 20, 40, 60, 80 and 100 % of the race) shrunk by a beta-binomial prior pooled by venue type, with exposure counted in green laps and durations from the empirical distribution, else 4 laps for an SC and 2 for a VSC. Red flags stay research only: version one refuses the race (CLAUDE.md invariant 10).

### D05 Neutralised lap times and passing

Under a VSC a lap takes 1.4 × and under an SC 1.6 × the fastest green lap (Heilmeier et al. 2020), with the order held, replacing 1.35 × the median base. A car closing on the car ahead passes with a probability that rises with its pace advantage and falls with the venue's passing difficulty (logistic), once its parameters are tuned on 2023–24. The fixed rule (0.5 s gap, 0.8 s pace advantage) stays as the fallback and runs whenever no tuned parameters exist.

### D06 Legal strategies

Version one keeps the base rule, at least two different dry compounds in a dry race, and adds a hard-coded table of special event rules, each entry with its event, rule, source and date: Monaco 2025, at least three sets; Qatar 2023, at most 18 laps per set, and Qatar 2025, at most 25, counting every session and SC and VSC laps; each 2026 event's mandatory race tyre or tyres. The simulation applies the listed rules and never models whether such a rule will exist; they are rare and decided by people. Reading them from data, if ever, belongs to the data side, not the simulation. Not in version one: the per-weekend tyre-set inventory. The minimum stint and maximum stop count stay as PLAN.md Task 11 has them.

### D07 A fifth verdict

Reviews have five verdicts: good call, unlucky, lucky, mistake, and too close to call. Over parameter draws from the posterior of 3.6, a mode is poor when P(regret ≥ threshold) ≥ 0.8 and sound when it is ≤ 0.2; when either mode falls between, the verdict is too close to call. The threshold is 1 point or 1 position by default, and the verdict is also reported at 0.5 and 2 points.

### D08 How accuracy is measured

Task 13 scores the baseline model on stop-lap regret at each decision point against hindsight, error and CRPS of the predicted rest-of-stint time, and coverage of nominal 90 % intervals for lap times and finishing positions, with lap MAE last; replay stays. Task 13 also defines the project's own metrics of simulation against reality. Every metric is fixed on the tune years before it is computed on a validate or test year (CLAUDE.md invariant 5). The tyre-model competition of 3.9 comes after version one, chosen on 2023–24 folds only.

### D09 Lap solver

The lap solver integrates the forward and backward passes with Heun's method in v² at Δs = 1 m, with the traction limit and longitudinal load transfer of 4.1, the friction ellipse in both passes, and brake balance as a prior with per-axle limits (4.5). It uses exactly the estimator's equations (5).

### D10 Synthetic telemetry generator

The Task 6b generator adds the traction limit with longitudinal load transfer, the friction ellipse and, for 2026 cars, the C5.2.8 power caps. The axle car of 4.12 as a test world comes after version one.

### D11 What is exempt from leak checks

Only published static geometry (boundaries, centreline, elevation, layout version) is a fixed property of the circuit and exempt from leak checks. A racing line averaged from telemetry, a track built from one session's location, and any quantity measured from telemetry, such as t_seg in D04, carry the session they came from as their cut and are leak-checked like any other data. This answers question 3 of `docs/MATHS_DATA_PIPELINE.md` section 14.

### D12 The word "established"

In investigations, "established" means Validated (held-out) or higher, as the status labels of `docs/MATHEMATICAL_MODEL.md` define it. A derivation or a toy check is filed as derived.

## Build log

One line per entry: date, task, choice.

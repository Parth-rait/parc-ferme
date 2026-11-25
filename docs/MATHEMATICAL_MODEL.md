# Parc Fermé: physics and mathematics

The single reference for the maths behind the project: what each model says, what the data can and cannot tell us, and how each claim will be tested. Code implements this document; if the two disagree, the disagreement is a bug in one of them and is resolved here first.

Investigations (`docs/investigations/`) feed this file. Each section cites the investigation that established it. When an investigation changes a finding, update the section and its status rather than appending a contradiction.

## How to read the status labels

| Label | Meaning |
|---|---|
| **Derived** | Follows mathematically from the stated model and assumptions. Not yet tested on data. |
| **Checked (toy)** | Derived, then confirmed by a numerical check on made-up data. Says the maths is right, not that the model fits real cars. |
| **Recovered (synthetic)** | An estimator or solver recovered known values from an independent generator with realistic noise and sampling. |
| **Calibrated** | Fitted on a declared training set, with uncertainty and identifiability reported. |
| **Validated (held-out)** | Predicted races or sessions it was not tuned on, with calibrated intervals, in a test that could have failed. "Established" in older text, and in the investigations' findings, means this level or higher. Nothing in this file has it yet. |
| **Validated (physical)** | Compared with physical measurements or a validated experimental dataset, with the uncertainty of both reported. |
| **Hypothesis** | Plausible, not yet derived or tested. |
| **Default** | A starting value chosen by hand, meant to be replaced by fitting or tuning. |
| **Open** | A question we know we have not answered. |
| **Sourced** | A value read from a dated official document (a regulation article, official timing). It changes when the document changes. |

Evidence order: Hypothesis → Derived → Checked (toy) → Recovered (synthetic) → Calibrated → Validated (held-out) → Validated (physical). Sourced, Default and Open say where a value comes from, not how far it has been tested.

Notation follows investigation 01. All times in seconds, distances in metres, speeds in m/s unless stated.

## Revision of 2026-11-24

A review of this file against `PLAN.md`, `docs/LLD.md`, the FIA 2026 regulations, LibreCorsa at `70b4bf7` and the OpenF1 probe samples corrected the sections below. The checks behind every new number are `c1` to `c5` in `docs/investigations/reviews/2026-11-24/`; the full write-up is the doc "Parc Fermé: maths, physics and phase review" (https://claude.ai/artifact/4TiukLbHiaG4UYGx2hcc8N). Only this file changed. Section 11 lists where `PLAN.md`, `docs/LLD.md` and `docs/MATHS_DATA_PIPELINE.md` now say something different, for a person to decide. Nothing here is established on real races.

| Section | What changed | Status |
|---|---|---|
| 3.1 | Reference compound (o_MEDIUM ≡ 0), tyre-set age, scaled columns, priors per parameter and era, heavy-tailed correlated residuals, stricter clean-lap rule | Checked (toy), Default |
| 3.2 | No separate linear track-evolution term (rank drop); fuel prior from physics, per era | Checked (toy), Sourced |
| 3.3 | Pit loss from lane time; pit loss under SC tied to the SC lap factor; SC, VSC and red flag as separate processes with hazard by race phase | Sourced, Hypothesis |
| 3.4 | SC and VSC lap factors; pass probability; traffic parameters belong to an era | Sourced, Hypothesis |
| 3.5 | Legality from a dated rules engine; search limits kept separate; a fifth verdict proposed | Sourced, Open |
| 3.6 | Paired-difference error, nested parameter uncertainty, practical margin, coverage | Derived |
| 3.8 | Discrete stop-lap correction; stop-count formula is a bound only; the safety-car ×1.35 claim withdrawn and replaced by the SC window | Checked (toy) |
| 4.1, 4.3, 4.5, 5 | Traction limit, friction ellipse, air-relative speed, 2026 ERS-K speed and sector caps, Heun integrator at Δs = 1 m | Checked (toy), Sourced |
| 4.4, 4.11 | Tyre load sensitivity biases μ, κ_L and L/D; L/D reported as a band | Checked (toy) |
| 4.6 | Bias formula takes the length-biased gap E[G²]/E[G] = 0.296 s | Checked (toy) |
| 4.7 | Static geometry separated from telemetry racing lines; projection constrained by progress | Derived |
| 6.1, 7, 8, 9.1 | b_d on the reference compound; new validation tests; open questions; identities 2, 4, 5, 6, 8 to 12 corrected, 16 and 17 added | — |
| 10, 11 | New: 2026 rule constants with articles and LibreCorsa's values; where other documents now differ | Sourced |

**Second pass, same day.** A second external review was checked claim by claim against its sources. What held up, and the corrections it led to, are below; check `c6` was added. Claims that did not hold are listed at the end of `docs/RESEARCH_REGISTRY.md`.

| Section | What changed | Status |
|---|---|---|
| Labels | Evidence ladder: Recovered (synthetic), Calibrated, Validated (held-out), Validated (physical) replace Established | — |
| 3.1 | Estimator matched to the residual model: ridge only for iid Gaussian errors, Prais–Winsten for AR(1), reweighting for Student-t, MCMC for skew-t and state-space | Checked (toy) |
| 3.5 | Up to two mandatory race tyres per event, so "two different compounds" is not always enough; tyre-set allocation per weekend | Sourced |
| 3.9 (new) | Tyre-model competition scored at decision cuts, with an evidence gate for cliffs | Derived |
| 4.11 | CFD verification order, and why it stays last | Derived |
| 7 | External benchmarks: TUMFTM as a cross-implementation test, TUM timing data for safety cars, Pitwall as the nearest published system | Sourced |
| 10 | Rules re-checked against Section C Issue 21 and Section B Issue 09: values unchanged, C5.2.10 details added | Sourced |

**Third pass, 25 November.** A third and a fourth external review and the mechanical review Part 1 rev. 2 were checked claim by claim against Section C Issue 21, the OpenF1 documentation, and new checks `c7` to `c10` (`docs/investigations/reviews/2026-11-25/`). The algebraic identities, old and new, are computer-checked in `scripts/proofs.py` there (P1 to P32: SymPy symbolic algebra and the Z3 solver for inequalities, under the assumptions stated with each; Lean 4 could not be installed). Those checks show the algebra follows from its assumptions; they do not show the physical assumptions, the code or the numbers are right. The other rows of 9.1 are definitions or modelling choices. Claims from the reviews that did not hold are listed in that folder's `README.md`.

| Section | What changed | Status |
|---|---|---|
| 3.1 | SC and VSC laps get their own tyre and fuel weights; earlier-session tyre age kept in laps completed, with a conversion prior; each residual model written as a likelihood with its estimator, Student-t conditional on each stint's first lap; σ² in Λ is the innovation variance or the t scale; clean laps chosen without the model, the residual cut kept only as a sensitivity check; Cappello and Hoegh's journal version | Derived, Checked (toy) |
| 3.2 | Safety cars and the a + r identity; fuel prior as a range from the 110 kg limit | Derived, Checked (toy), Sourced |
| 4.1 | Reference mass as an operating-mass prior, and mass drift; traction limit from a pitch-moment balance; C4.5.2, C4.6, C4.7 and App. C1 | Derived, Checked (toy), Sourced |
| 4.4 | Load sensitivity is mass-explicit, with a per-wheel load-transfer multiplier and its band over the priors; power law rejected | Derived, Checked (toy) |
| 4.5 | Brake balance from the same moment balance, with per-axle ellipse | Derived, Checked (toy) |
| 4.6 | Whole-km/h speed can put the recorded minimum below the true one; the rounding rule is open | Derived, Checked (toy) |
| 4.12 (new) | The axle car: load transfer, load-sensitive tyres and mass, as a test world and a source of priors | Checked (toy) |
| 5 | Convergence re-run on step-independent geometry | Checked (toy) |
| 7, 8, 9, 10, 11 | Holdout rule for μ; new open questions; identities 1, 7 and 10 revised, 18 to 21 added; C4.5.2, C4.6, C4.7, C5.2.5 and App. C1 added; new differences | — |

**Frozen, 25 November.** After the six corrections below, this file is frozen. It changes only when a test fails with a reproducible counterexample, or when a decision in `docs/DECISIONS.md` requires it, and each change names which. Reviews no longer edit it directly. P33 and P34 in the third-pass `scripts/proofs.py` check the two new statements.

| Section | Correction | Reason |
|---|---|---|
| 3.2, 9.1 | Track evolution is exactly collinear with fuel on all-green races only | SC and VSC fuel weights (φ ≠ 1) separate them, weakly (P34) |
| 3.3 | The red-flag state is research only | CLAUDE.md invariant 10 |
| 3.4, 11 | 2026 traffic is not fitted; 2026 stays the untouched race-layer test | CLAUDE.md invariant 5 |
| 3.6 | Parameter draws come from the posterior covariance, not from H | H measures prior influence (P33) |
| 4.1 | Denominator condition, behaviour at v = 0, and the whole-car ellipse approximation stated | Implementation safety |
| 4.10, 7 | Held-out-circuit and held-out-session validation separated | CLAUDE.md invariant 13 |

**Decisions of 25 November.** `docs/DECISIONS.md` D01 to D12 settled section 11. As the freeze allows, they changed 3.2 (the product notes, D01 and D02), 3.5 (the fifth verdict, D07; the set inventory, D06) and section 11. One typo was fixed in 3.1: an unescaped `|` that split a table row.

---

## 1. Three layers of simulation

| Layer | Question it answers | Time scale | Can it be fitted to public data? | In this project |
|---|---|---|---|---|
| Vehicle physics | How does a car with given mass, aero and tyres behave through a corner? | about 500 Hz | Only reduced versions; full models have hundreds of unidentifiable parameters | Reduced model only (section 4), research track |
| Lap time | How fast can a car get round a track? | one speed value per metre | Yes, in mass-normalised form | Planned (section 5) |
| Race | Tyre wear, stops, traffic, safety cars, points | one value per lap | Yes | Version one: PLAN.md Tasks 8 to 12 (section 3) |

The race layer decides strategy and is the only one version one needs. The vehicle and lap layers explain *why* a car is fast and answer car-development what-ifs. They feed the race layer through two numbers only (section 6), so the race layer never depends on physics it cannot check.

Why not take a game's physics as the car model: the equations are textbook and already open; what is missing is the real cars' parameters, and no game has them. A full model fitted to a speed trace would match it for the wrong reasons. Evidence: LibreCorsa's own README reports its 2026 car cornering 14 % below its reference data at 86 km/h and 4 to 17 % above it from 144 km/h, despite a 3,576-line physics model. Games are used here only as ground-truth generators for testing (section 7).

---

## 2. The evidence

### 2.1 What public data observes

| Quantity | Source | Resolution | Status |
|---|---|---|---|
| Lap times, stints, compound, tyre age at stint start | OpenF1 `laps`, `stints` | per lap | observed |
| Pit stops, pit-lane time | OpenF1 `pit` (use `lane_duration`; `pit_duration` is dropped at the end of 2026; `pit.lap_number` is the in-lap) | per stop | observed, fields confirmed 2026-11-21 (investigation 03) |
| Starting grid | OpenF1 `starting_grid`, keyed by the **qualifying** session or the meeting (race key returns 404) | per race | observed; not yet in the Task 6 fetch list |
| Position, intervals | OpenF1 `position` (event-based), `intervals` (about every 3.3 s) | event-based | observed; `intervals` not yet in the Task 6 fetch list |
| Race control (flags, safety car, track limits) | OpenF1 `race_control` | event-based | observed |
| Weather (rain, temperatures) | OpenF1 `weather` | about once a minute | observed |
| Speed, throttle, brake, gear, RPM | OpenF1 `car_data` | irregular: median gap 0.240 s, 90th percentile 0.400 s (3.84 rows/s); speed in whole km/h; brake 0 or 100 | observed; not yet in the Task 6 fetch list |
| Car position x, y, z | OpenF1 `location` | 3.73 rows/s; units are decimetres (measured, undocumented) | observed, noisy |
| Track centreline, widths, racing line | TUMFTM racetrack-database (LGPL-3.0, last updated 2021-09-18) | per point | covers 16 of the 26 venues raced 2023 to 2026; missing Baku, Imola, Jeddah, Las Vegas, Lusail, Madring, Miami, Monte Carlo, Singapore; layouts changed since 2021 are stale |

OpenF1 starts in 2023, so one rule-era boundary (2025 to 2026) can be tested. FastF1 needs an F1TV login since October 2026; OpenF1 is the primary source.

### 2.2 What public data does not observe

Fuel load, tyre temperature and pressure, battery state of charge, energy deployment and harvesting, active-aero mode (none: in a 2026 sample `car_data.drs` is null in every row and no other channel exists; investigation 03), car setup, damage, mass, tyre-set inventory. Anything built on these is **inferred** and labelled as such, or it is not built.

### 2.3 The knowledge cut

Every read takes a cut (event, session, lap). Nothing after the cut is visible. A recommendation at lap N must be identical whatever happens after lap N. This is a test, not a convention (PLAN.md Tasks 4, 9, 12).

---

## 3. The race layer (PLAN.md Tasks 8 to 13)

### 3.1 Lap-time model

For a clean lap *i* by driver *d* on compound *c*:

```
t_i = b_d + o_c + k_c·a_i + q_c·a_i² + f·r_i + ε_i,     o_MEDIUM ≡ 0
```

| Symbol | Meaning | Unit |
|---|---|---|
| b_d | driver base: pace on the reference compound (MEDIUM) at zero tyre age and zero laps remaining; car, driver and track state together | s |
| o_c | compound offset relative to MEDIUM | s |
| k_c, q_c | linear and quadratic tyre wear | s/lap, s/lap² |
| a_i | tyre-set age: γ·a₀ plus the laps of this stint, each green lap counting 1, each SC lap ω_SC and each VSC lap ω_VSC (3.2). a₀ is OpenF1 `tyre_age_at_start`, laps completed in earlier sessions, a physical count; γ converts those laps to race green-lap equivalents (**default** 1, a prior; see "Starting age" below). Not stint age | laps |
| f | fuel effect minus track evolution, per lap of race remaining (3.2) | s/lap |
| r_i | fuel-equivalent laps remaining, (T − 1) − u_i, with u_i the fuel burnt before lap i counted the same way (green 1, SC φ_SC, VSC φ_VSC); on a green race r_i = T − lap_i | laps |
| ε_i | residual: heavy-tailed, correlated within a stint (below) | s |

**Reference compound (checked (toy), review c1).** With one dummy per driver and one per compound, adding δ to every o_c and subtracting δ from every b_d changes no prediction. In a 20-car, 57-lap toy race the design had rank 29 of 30, and that was its null vector. Only offset differences are estimable: o_HARD − o_MEDIUM yes, o_HARD alone no. With offsets left unpenalised, `numpy.linalg.solve` still returned an answer (condition number about 10¹⁸) with an arbitrary o_MEDIUM: 96.2 s on one machine and −144.3 s on another. The predictions were right and every b_d was noise. So fix o_MEDIUM = 0 (or use sum-to-zero contrasts), drop that column, and report offsets only as differences, each with an identified or unidentified flag.

**Fit.** Ridge least squares toward priors, `β = (XᵀX + Λ)⁻¹(Xᵀy + Λβ₀)`, with Λ_jj = σ²/τ_j² and τ_j the prior sd in physical units (investigation 02), and zero on driver bases. Centre and scale every column first (age in units of 10 laps): with offsets penalised but columns unscaled, the toy design still had a condition number of 1.5 × 10⁹, set by the a² column. Rank, singular values and H are computed on the scaled design. σ² in Λ is the same σ² that divides the squared errors in the objective. Under Gaussian AR(1) that is the innovation variance, not the residual variance, which is larger by 1/(1 − ρ²) (P15): 1.33 at ρ = 0.5, 1.96 at ρ = 0.7; using the residual variance overweights the prior by that factor. Under Student-t innovations it is the scale squared; the innovation variance is then ν/(ν − 2)·σ² (P29), 2σ² at ν = 4.

**Starting prior widths (default):** τ_k = 0.05 s/lap, τ_q = 0.002 s/lap², τ_Δo = 0.5 s, τ_f = 0.02 s/lap (centre from 3.2). Replace them after analyses A3 and A4 on 2023–24. Pool k_c across compounds with a hierarchical prior: Cappello and Hoegh found compound-specific degradation differences were not statistically distinct on public timing data.

**Residuals: the likelihood, then the estimator (checked (toy), reviews c6 and c10).** The ridge closed form above is the posterior mode only for iid Gaussian errors. Each residual model is a likelihood, and each needs its own estimator:

| Residual model | Likelihood | Estimator | Prior influence |
|---|---|---|---|
| iid Gaussian | ε_i ~ N(0, σ²) | ridge closed form, as above | H = (XᵀX + Λ)⁻¹Λ |
| Gaussian AR(1) within a stint | ε_t = ρ·ε_{t−1} + e_t, e_t ~ N(0, σ²), stationary first lap | Prais–Winsten: in each stint scale the first row by √(1 − ρ²) and replace each later row by row_t − ρ·row_{t−1}, for y and X alike, then the same ridge with σ² the innovation variance; re-estimate ρ from the residuals until it settles | H on the transformed design, equal to (XᵀΣ⁻¹X + Λ)⁻¹Λ |
| AR(1) with Student-t innovations (provisional **default**) | conditional on the first lap of each stint: ε_t = ρ·ε_{t−1} + e_t for the later laps, e_t ~ t_ν(0, σ²) with σ² a scale (P29); ν = 4 (**default**; tune by profile likelihood over 3 to 30) | ECM on the transformed rows of laps 2 onward of each stint: weights w_t = (ν + 1)/(ν + e_t²/σ²), the posterior mean of the scale-mixture variable (P20); weighted ridge for β; σ² = Σ w_t·e_t² / n; ρ by weighted regression of each residual on the one before; repeat until ρ settles. The first lap is conditioned on because the √(1 − ρ²) scaling is exact only for Gaussian innovations: with heavy tails the stationary law is not the innovation law rescaled (P30) | (X̃ᵀWX̃ + Λ)⁻¹Λ on the transformed design at convergence, a local value |
| Gaussian AR(1) plus Student-t measurement error (additive outliers) | y = Xβ + x + η, x Gaussian AR(1) within a stint, η_t ~ t_ν(0, s²) | EM: per stint, V = Σ_x + D with D = diag(s²/λ_t); E[η \| r] = D·V⁻¹·r and its posterior variance D − D·V⁻¹·D; λ_t = (ν + 1)/(ν + E[η_t²]/s²); ρ and σ² from the smoothed second moments of x; GLS ridge for β | local, as above |
| skew-t, or the state-space model of 3.9 | as in Cappello and Hoegh | MCMC (Stan, as Cappello and Hoegh use, or PyMC) | refit with the prior shifted, or importance reweighting |

In c6 (20 cars, one stop each, σ = 0.15 s) the transformed ridge matched the GLS formula to 5 × 10⁻¹¹. With AR(1) ρ = 0.5, the iid formula reported a standard error for k of 0.00066 s/lap against a true spread of 0.00104, 1.6 times too small; at ρ = 0.7 it reported 0.00064 against 0.00136, 2.1 times too small. The Prais–Winsten errors matched their true spreads (0.00107 against 0.00100, and 0.00133 against 0.00132). With 5 % of laps 1.5 s slow from traffic, Student-t weights halved the error in k (RMSE 0.00068 against 0.00145 s/lap).

**Which one (checked (toy), c10).** In 200 synthetic races (20 cars, one stop each, AR(1) with ρ = 0.5, 5 % of laps slowed by traffic by 1 s plus an exponential with mean 1 s), the RMSE of k_MEDIUM, with 95 % bootstrap intervals over races, was 0.0052 s/lap (0.0047 to 0.0057) for Gaussian Prais–Winsten; 0.0024 (0.0022 to 0.0027) with Student-t innovations, conditional; 0.0024 (0.0022 to 0.0026) for the additive-outlier model; and 0.0023 (0.0021 to 0.0026) with the hard residual cut. Paired on the same races, the differences among the last three include zero, so no ranking among them holds. All three beat Gaussian Prais–Winsten (paired difference 0.0027, 0.0022 to 0.0032). Keeping the Gaussian first-row scaling for the Student-t fit, an approximation, lowered its RMSE by about 2 %, at the edge of what 200 races can resolve. With an unmodelled cliff on the medium, every estimator was biased by 0.015 to 0.023 s/lap in k_MEDIUM, the additive-outlier model most. So AR(1) with Student-t innovations is the provisional default because it is the simplest of the three, not because it is better. The additive-outlier model matches how traffic acts (one slow lap, not a lasting shift) and competes in 3.9 with the state-space model, which decides. No robust likelihood repairs a missing cliff; only the 3.9 competition can find one.

In the arXiv version (2512.00640v1, November 2025), Cappello and Hoegh's case study of one driver in one 2025 race estimated degradation of 0.054 s/lap on hards and 0.060 s/lap on mediums, with 95 % intervals of 0.004 to 0.133 and 0.009 to 0.120. That is consistent with the τ_k default above, and a reason not to expect sharp compound differences from timing data alone. A journal version appeared in the Journal of Sports Analytics (online 27 April 2026, DOI 10.1177/22150218261446170). Its evaluation section could not be opened for this revision, so any wider evaluation it reports is not relied on here.

**Clean lap (checked (toy), c10).** The clean set is chosen without the model: race session, green flag, dry, not an in-lap or out-lap, not lap 1, and `gap_ahead_s` above a traffic threshold (1.5 s, **default**, set by analysis A7). The earlier rule, within 107 % of the driver's median, allows 6.3 s on a 90 s lap and keeps traffic and lift-and-coast laps. Slow laps that remain are handled by the robust likelihood above, not deleted. The residual cut (first-fit residual beyond 3.5 × 1.4826 × MAD) is kept only as a sensitivity check reported beside the fit, because it selects laps by how well the model being fitted explains them: in c10, with an unmodelled cliff on the medium, it dropped 7.9 % of the late-stint medium laps against 4.9 % of the rest. Model checks (3.9) run on the whole clean set, before any step that uses residuals. Neither the gap filter nor the robust likelihood removes structured pace management (tyre saving, lift-and-coast, managing to a gap) that changes with tyre age, fuel or position: it biases k and f, and needs its own covariates or stays a stated limitation (**open**).

**Age convention.** Whether the first lap on a set has age 0 or 1 is stored once in config. It moves the one-stop optimum whenever k₁ ≠ k₂ (3.8).

**Starting age (checked (toy), c10).** OpenF1 gives `tyre_age_at_start` as laps completed, not race green-lap equivalents, and its stints carry no tyre-set identifier, so a set's earlier use (push laps, cool-down laps, neutralisations) cannot be read directly; linking a race set to its earlier laps is itself an inference. So a₀ stays a measured count in physical laps, converted by γ, a prior (**default** 1, with a band). In 200 synthetic races where earlier-session laps wore at 0.6 of a race lap (**assumed**), taking γ = 1 biased k_MEDIUM by −0.0012 s/lap (−2 %), RMSE 0.0028 against 0.0023 at the true γ. Fitting new sets only was far worse (RMSE 0.0080): it drops one stint of many cars, and with it the stop that separates wear from fuel. So keep used sets, carry γ as a prior, and report the fit's sensitivity to it.

### 3.2 Tyre wear and fuel cannot be separated within a stint (investigations 01, 02)

**Derived, checked (toy).** Within a green stint starting at lap s, a = lap − s and r = T − lap, so a + r = T − s is constant. Then

```
k·a + f·r = (k − f)·a + f·(T − s)
```

The second term is absorbed by the driver base. **One stint identifies only k − f.** The split comes from:

1. **A pit stop.** Age resets to zero while laps remaining carries on, so the level jump at the stop is k × (age at the stop). This needs the compound offset to be pinned down too, which needs variation across the field in stop laps, ages and compounds.
2. **The prior,** when no stops have happened.

Toy check: with one stint, shifting the fuel prior moved the fitted wear rate by exactly the same amount. With no stops in the field, 4 of 13 parameters were undetermined.

**Safety cars and the identity (derived, P19; checked (toy), c10).** With tyre age and fuel counted in green-lap equivalents (3.1), a + r = T − s holds on green laps only. Within a stint, the age and fuel columns are collinear exactly when every lap's tyre weight is proportional to its fuel weight (P19). Counting every lap as 1 keeps them collinear; true SC weights with ω ≠ φ separate k from f slightly. Counting SC laps as full laps is a bias, not only lost information. In 200 synthetic races with one 4-lap SC (ω = 0.3, φ = 0.5, **assumed**), it biased k_MEDIUM by −0.011 s/lap (−18 %), k_HARD by −0.008 (−20 %) and f by −0.008 (−23 %), for every estimator. With the true weights the biases fell to −0.003, −0.002 and −0.002, close to the level with no SC. ω and φ are not observed, so they get priors (**open**: fit them on 2023–24 stints that span a neutralisation). The neutralised laps themselves stay out of the fit; their weights enter only through the age and fuel of the laps after them.

**Why it matters for strategy:** fuel burns the same under every strategy, so it mostly cancels when comparing options; tyre wear sets the pit window. A wrong fuel prior becomes a wrong wear rate and a wrong pit window, exactly in the early-race cuts where pit questions are asked.

**How fast it separates (investigation 02, checked (toy)).** Measure prior control by the prior-influence matrix H = (XᵀX + Λ)⁻¹Λ = ∂β̂/∂β₀, with Λ_jj = σ²/τ_j² and τ_j the prior standard deviation in physical units. Before any stop, the closed form is ∂k̂_c/∂f₀ = τ_k²/(n·τ_f² + τ_k²): 1/3 for two compounds with equal priors. In a toy 20-car, 57-lap race, it fell from 0.33 to 0.02 by the third stop (σ = 0.15 s), or to 0.07 (σ = 0.30 s). **Separation arrives with the first few stops, not slowly.**

**The bigger pre-stop gap is the compound offset (investigation 02).** Until a driver has run two compounds, o_H − o_M is confounded with driver bases: prior share 1.000. The one-stop optimum is s* = (k₂T + Δo)/(k₁ + k₂) (continuous form, Δo = o₂ − o₁; discrete correction in 3.8), so each second of offset error moves the window by 1/(k₁ + k₂) laps: about 12 laps per second at k₁ + k₂ = 0.08 s/lap. A uniform fuel-split error δ barely moves the stop *lap* (∂s*/∂δ = (T − 2s*)/(k₁ + k₂)), but it does move the stop *count*: the one-stop against two-stop gap shifts by (δ/2)(ΣL² − ΣL'²), 2.7 to 5.4 s over 57 laps for δ = 0.01 to 0.02 s/lap.

**Fitted f is fuel minus track evolution.** Rubbering-in linear in lap number is exactly collinear with f·r on an all-green race (see below for neutralisations). Both terms are the same under every strategy, so this does not bias comparisons. It does mean the fuel prior must describe the combination, not fuel alone.

**No separate track-evolution term (checked (toy), review c1).** On an all-green race lap = T − r, so a term linear in lap number is exactly collinear with f·r and the driver bases. With the SC and VSC fuel weights of 3.1 (φ ≠ 1) it is not: lap and r then differ only through the neutralised laps (P34), so a separate term would be identified only through those laps, weakly and through the assumed φ. The decision is the same either way: no separate term. Adding one took the toy design from rank 29 of 30 to rank 29 of 31. Splitting them would need a nonlinear evolution shape or outside information, and neither is planned. The prior on f comes from physics, widened for evolution:

```
f_prior = (∂t/∂m) · ṁ,     ∂t/∂m ≈ 0.03 s/kg,     ṁ = race fuel / race laps
```

**Sourced and default.** ∂t/∂m ≈ 0.03 s/kg is the usual rule of thumb (Autosport's worked example: 105 kg costs just over 3.5 s on a 90 s lap). It scales with lap length and downforce, so it is a default per venue. The axle car of 4.12 gives a model-based value per venue: 0.0147 s/kg on the 53 s toy lap, against 0.0177 from scaling the rule of thumb by lap time; a per-kg point mass gives none. The race fuel limit was 110 kg from 2019 to 2025, and cars typically used 95 to 110 kg. F1's stated 2026 target is about 70 kg, a target, not a rule. Over 57 laps that gives f ≈ 0.050 to 0.058 s/lap before 2026 and about 0.037 s/lap in 2026, about 30 % lower. The fuel prior is per era, like every other prior, and its width covers that range.

**Practice laps (investigation 02, checked (toy)).** A practice run gives t = [b_d + δ_session + f·r₀] + o_c + (k − f)·j, with r₀ unknown. Pooling with r = T − session lap biased even a full-race noise-free fit (k_M −0.0076 s/lap). One intercept per practice stint was exact and adds information on k − f only.

**Notes for the product** (investigation 02 H). Notes 1 to 3 were decided in D01 (`docs/DECISIONS.md`); PLAN.md counts only race laps as clean laps (D02), so practice stints are excluded and note 4 holds:

1. `priors_dominant` from prior influence (diagonal of H and H[k_c, f] > 0.5), not a clean-lap count.
2. An identified/unidentified flag for compound-offset differences.
3. `Priors.strength` replaced by a prior sd per parameter in physical units. One shared number leaves q_c (s/lap²) effectively unregularised.
4. Practice stints get their own intercepts, or are excluded.

### 3.3 Pit loss and safety cars

**Pit loss (derived; values sourced or default).** OpenF1 `lane_duration` is the time from pit entry to pit exit, not the loss. The loss against staying out is

```
L = t_lane − t_seg + Δ_out
```

where t_seg is the green-flag time over the stretch of track the pit lane bypasses (from telemetry, 4.7) and Δ_out the out-lap warm-up loss. 2026 pit-lane times run from about 18 s (Melbourne, Zandvoort) through 22 s (Barcelona) and 24 to 26 s (Monaco, 60 kph limit) to about 31 s (Madring) (formula1.com pit-stop summaries), so one 22 s default can be wrong by about 10 s. Sources in order: this race's stops visible at the cut; the same venue in earlier races; the venue's pit-lane length at the speed limit plus a stationary time; a **default** of 22 s. The output always names the source. In-lap + out-lap − 2 × median clean lap is kept only as a cross-check, because it mixes traffic, warm-up and track state.

**Pit loss under a safety car (hypothesis).** The pit lane runs at its limit while the field slows over t_seg:

```
L_SC = L − (F_seg − 1)·t_seg
```

F_seg is the SC slowdown over that stretch. This ties the 0.55 ratio (**default**) to the SC lap factor and the venue's layout, instead of keeping two unrelated constants. Heilmeier et al. (2020) note that pit loss under a neutralisation is not simply halved and depends on layout. VSC gets its own value. Test in analysis A5.

**Neutralisations as an event process (sourced structure, values to fit).** Green, VSC, SC and red flag are separate states, each with an entry hazard, a duration distribution and a lap factor. The red-flag state is research only: version one refuses red-flagged races and runs no simulation (CLAUDE.md invariant 10). Following Heilmeier et al. (2020):

- the start probability is set per race phase: lap 1 on its own (over 36 % of SC phases started on lap 1 in their 2014–19 data), then bins up to 20, 40, 60, 80 and 100 % of the race;
- 0 to 3 SC phases per race, lasting 2 to 8 laps, from the empirical distribution;
- a phase starts at a race time, not a lap boundary, so lapped cars are handled correctly;
- exposure counts green laps only.

Shrinkage keeps the beta-binomial form, per phase bin, but pools by venue type (street, permanent) instead of using one global prior. The earlier prior, n₀ = 1 and L₀ = 40, implied a 1 − 0.975⁵⁷ = 76 % chance of at least one SC in every 57-lap race.

Duration: the empirical distribution per state, else a **default** of 4 laps for an SC and 2 for a VSC.

### 3.4 Race engine

Per lap, vectorised over Monte Carlo runs:

1. Neutralisation state (green, VSC, SC, red): sampled from 3.3, fixed to real windows (hindsight), or none.
2. Lap time: on a green lap, the 3.1 model plus noise. Under a VSC about 1.4 ×, and under an SC about 1.6 ×, the fastest green lap (Heilmeier et al. 2020, **sourced**; replaces the 1.35 × median-base default), with the order held. On SC and VSC laps tyre age advances by ω and fuel by φ (3.1, 3.2).
3. A stop adds the pit loss for the current state (3.3) and resets age to the new set's age.
4. Traffic: a car closing on the car ahead passes with a probability that rises with its pace advantage and falls with the venue's passing difficulty (logistic, **hypothesis**). While held behind, it loses a gap-dependent dirty-air time (analysis A7). The deterministic rule (`min_gap` 0.5 s, `overtake_delta` 0.8 s, **defaults**) stays only as the version-one fallback, because it makes Monte Carlo outcomes flip on small parameter changes.
5. End of a neutralisation: the field closes to `sc_gap` (0.4 s, **default**) between cars.

**Traffic parameters belong to an era.** Through 2025 passing ran on DRS. In 2026 there is no DRS, and the attacking car's advantage is Overtake mode, which keeps 350 kW to 337.5 km/h where the normal cap tapers from 290 km/h (C5.2.8(ii), section 10). Tuning on 2023–24 and testing on 2026 therefore tests the rule change as well as the model. The race layer keeps the era invariant (CLAUDE.md invariant 5): traffic is tuned on 2023–24 and validated on 2025, and 2026 stays an untouched test, reported as an out-of-era test across the change from DRS to Overtake mode. Fitting 2026 traffic would need that invariant changed by a person before any 2026 result is seen.

### 3.5 Strategies, values and verdicts

**Legality comes from a dated rules engine (sourced).** A strategy is legal if it meets the sporting rules in force for that event, read from the shared rule file with article, issue and effective date:

| Rule | Applies to | Source |
|---|---|---|
| At least two different dry compounds in a dry race | 2023–2025 | Sporting Regulations of each year |
| At least three sets of tyres in the race | Monaco 2025 only (kept in early 2026 drafts, removed in February 2026) | motorsport.com, the-race.com |
| At least two dry specifications, one of them a mandatory race tyre, named per event in the FIA Pirelli preview | 2026 | B6.3.6 and B6.1.2b.ii, Section B Issue 09; FIA competition notes |
| Maximum laps per tyre set, counting every session and SC/VSC laps | Qatar 2023 (18 laps), Qatar 2025 (25 laps); an event prescription, not in B6 | McLaren, motorsport.com |

The FIA names up to two mandatory race specifications per event, two weeks before it (B6.1.2b.ii). When it names two, as at Silverstone (C1 and C2), the legal set equals "two different compounds". When it names one, a legal strategy must include that compound, so soft then medium can be illegal. Breaking the rule means disqualification, or 30 s added if the race is suspended and not restarted (B6.3.6). The search also needs the set inventory: per driver per weekend, 2 hard, 3 medium and 8 soft sets in the standard format, with at most 13 dry sets used (B6.2.4, B6.3.4), and each set's age from earlier sessions (3.1). Without the per-event list, the set-lap counter and the dates, Qatar and Monaco 2025 replay wrong. Version one applies the per-event list and the set-lap counter but keeps no inventory (D06), so it can propose a strategy that needs more fresh sets of a compound than the driver has left.

**Search limits are not rules.** A minimum stint (5 laps, **default**) and a maximum stop count are limits on the search, stored separately and labelled as such. The stop count is bounded from 3.8: max_stops = ⌈n*⌉ + 1.

For each action at a cut (pit now for compound c, or stay out), the best continuation's expected points E[P], expected position and chance of points are estimated by Monte Carlo. Two modes:

- **ex ante:** parameters at the cut, rivals on their isolated optimum, safety cars sampled.
- **ex post:** hindsight parameters, rivals' real strategies, real safety car windows.

Regret in a mode: best action's value minus the actual action's value (points, and positions). Each mode is "poor" when regret exceeds a threshold (1 point or 1 position, **default**; see 3.6). The four verdicts:

| | Fine in hindsight | Costly in hindsight |
|---|---|---|
| Sound at the time | good call | unlucky |
| Poor at the time | lucky | mistake |

**A fifth outcome (decided, D07).** A mode is "poor" when P(regret ≥ threshold) ≥ 0.8 across parameter draws (3.6) and "sound" when it is at most 0.2. When either mode is in between, the verdict is "too close to call". Without it, simulation and parameter noise near the threshold get labelled as mistakes.

### 3.6 Uncertainty in race outputs

**Derived.** With *N* runs, the Monte Carlo standard error of one action's E[P] is s/√N. A comparison uses common random numbers and the paired difference Δ = P_A − P_B per run:

```
SE(Δ̄) = sd(P_A − P_B) / √N
```

**Parameter uncertainty (derived, not built).** Draw θ⁽ʲ⁾, j = 1..J, from the 3.1 posterior: MCMC draws where the model is fitted by MCMC, otherwise a normal approximation at the estimate with covariance σ²·(X̃ᵀCX̃ + Λ)⁻¹ on the transformed design of the estimator used, ρ and σ² held at their estimates. C = I for Gaussian rows; for Student-t innovations C = (ν + 1)/(ν + 3) per row, the expected information (P33), not the IRLS weights. H = (X̃ᵀWX̃ + Λ)⁻¹Λ measures prior influence and is not a covariance. Then run N paired races per draw and split the variance:

```
Var(Δ) = E_θ[ Var(Δ | θ) ] + Var_θ( E[Δ | θ] )
```

The first term is race randomness, the second parameter uncertainty. Each comparison reports P(A beats B) over the draws, the interval of Δ and the expected regret. With more than two options, rank by the probability of being best across draws, not by pairwise tests.

**Not distinguishable.** Two options are reported as not distinguishable when the interval of Δ straddles zero or lies inside ±m. m is a practical margin fixed before any run on test races (**default** 0.5 points). Without it, a large N makes any difference significant.

**Model discrepancy (hypothesis).** Calibrating without a discrepancy term gives biased and overconfident parameters (Kennedy and O'Hagan 2001; Brynjarsdóttir and O'Hagan 2014). In the race layer it enters as the residual model of 3.1, in the vehicle layer as a per-segment offset (6.2, 7).

**Coverage.** Nominal 90 % intervals for lap times and finishing positions should cover about 90 % of held-out cases (3.7).

**Open:** the verdict threshold. A principled basis is error cost (section 6.3), reported at several thresholds rather than one.

### 3.7 Validation of the race layer

- Replay: real strategies and real safety cars, compare simulated and real finishing order and race time (position MAE, Spearman).
- Holdout: fit at a cut, predict later clean laps.
- Leak test: scrambling everything after the cut leaves the output unchanged.
- Synthetic races generated by code independent of the engine, with planted decisions of known quality.
- Known calls: decisions race reports widely called right or wrong, written down before the system sees them.
- Coverage: nominal 90 % intervals cover about 90 % of held-out laps and positions (3.6).
- Closed forms as oracles: with traffic and noise off, the engine's best stop lap matches 3.8 within 0.5 laps, and its decisions under an SC match the 3.8 window.

### 3.8 What a strategy decision depends on (investigation 02, review c2)

**Stop lap (checked (toy)).** For a one-stop race with linear wear, age a₀ on the first lap of a set and Δo = o₂ − o₁:

```
s* = (k₂T + Δo)/(k₁ + k₂) + (k₁ − k₂)(½ − a₀)/(k₁ + k₂)
discrete optimum = ⌈(k₂T + Δo − k₂ − (k₁ − k₂)·a₀)/(k₁ + k₂)⌉
```

Over 2,000 random races (T from 44 to 77, k from 0.02 to 0.15 s/lap), the first term alone was within 0.83 laps of brute force, and the corrected form within 0.5. The age convention matters whenever k₁ ≠ k₂.

**Stop count (checked (toy)).** With linear wear, n stops in equal stints cost k·T²/(2(n+1)) of wear plus n·L_pit, so

```
n* + 1 = T · √( k / (2·L_pit) )
```

The number of stops grows with the square root of wear and falls with the square root of pit loss. Rounding n* can pick the wrong count. At T = 57, k = 0.15, L = 20, n* = 2.49 and brute force gives 3 stops. At T = 70, k = 0.08, L = 18, n* = 2.30 and brute force gives 2. So the formula only bounds the enumeration (3.5); the discrete search decides.

**Pitting under a safety car (checked (toy); replaces the earlier claim).** This section used to say that a safety car raises the optimal stint count by 1/√0.55 = 1.35. That claim is withdrawn: a safety car discounts one stop, not every stop. Moving the stop from s* to the SC lap ℓ costs (k₁ + k₂)(ℓ − s*)²/2 and saves (1 − ρ)L, so:

```
pit under the SC  ⇔  abs(ℓ − s*) < √( 2(1 − ρ)·L / (k₁ + k₂) )
```

Toy race: T = 57, L = 22 s, ρ = 0.55, k₁ + k₂ = 0.11, so s* = 26. Brute force pits under the SC on laps 13 to 39, a half-width of 13.0 laps; the formula gives 13.4. Whether one SC makes a two-stop worth it, against the ×1.35 rule:

| Mean wear (s/lap) | Best with no SC | ×1.35 rule predicts | SC laps where a two-stop wins |
|---|---|---|---|
| 0.055 | 1 stop | 1.72 | 0 of 54 |
| 0.070 | 1 stop | 2.07 | 17 of 54 |
| 0.085 | 1 stop | 2.38 | 30 of 54 |
| 0.100 | 2 stops | 2.66 | 48 of 54 |

The formula ignores track position, which usually decides the call when the field pits together. That is the engine's job; the window is a check on the engine's output.

The cost of stopping Δs laps away from the one-stop optimum is (k₁ + k₂)·Δs²/2: flat near the optimum, which is why close options must be reported as not distinguishable (3.6).

### 3.9 Choosing the tyre model by held-out decisions (derived; second pass)

Keep the 3.1 regression as the baseline and let four models compete on the same folds:

| Model | What it adds | Enters only if |
|---|---|---|
| Linear wear + fuel | baseline | — |
| Quadratic wear (3.1) | curvature | it beats linear on the scores below |
| Piecewise wear (a cliff after a knot age) | a late drop-off | it passes the evidence gate below, per circuit and compound |
| Bayesian state-space (Cappello and Hoegh) | latent tyre pace reset at stops, posterior intervals | it beats the others on the scores, or on calibration |

**Folds.** Rolling origin within each race, at the laps where decisions are asked: the decision points of PLAN.md Task 12 (the lap before each real stop, the first lap of each safety car) and earlier laps of the same stint. Choose on 2023–24 and freeze the choice before 2025, as era discipline already says.

**Scores, in this order.**

1. Regret of the stop-lap recommendation made at the cut, against hindsight, because that is what the model is for.
2. Error and CRPS of the predicted time over the rest of the stint, not of single laps.
3. Coverage of 90 % intervals.
4. Average lap MAE, last: a cliff touches few laps, so an average over all laps hides it, while it decides late-stint calls.

**Evidence gate for cliffs.** A cliff is allowed for a circuit and compound only where it improves held-out stint-time error at that circuit in more than one race. For scale, Pitwall mined cliffs from 8,278 stints and kept 37. The second review also cited Rohan and Farhan (2026): piecewise better in 2 of 14 compound–circuit pairs. That record could not be opened, so nothing here relies on it.

**Identifiability first.** Before any comparison, each model reports its prior influence at the cut (3.2). A model that wins only where wear and fuel are not yet separated is winning on its prior.

---

## 4. The vehicle layer (research track)

A reduced car: a point on a known line, with effective power, drag, grip, downforce and braking. Parameters are **effective**: what the car does on average, not component specifications.

### 4.1 Longitudinal dynamics and what a speed trace identifies

With a_y = v²κ, a_y,max = μ(g + κ_L·v²), driven-axle shares w_r of weight and r_a of downforce, centre-of-gravity height h, wheelbase ℓ and e = √(1 − (a_y/a_y,max)²):

```
u_max = μ_x·e·( g·w_r + κ_L·r_a·v² − C_rr·g·h/ℓ + κ_D(mode)·v_air²·(h_D − h)/ℓ ) / (1 − μ_x·e·h/ℓ)
a_x = min( P_w(v)/(m·v),  u_max ) − κ_D(mode)·v_air² − C_rr·g − g·sin θ
P_w(v) = η · [ P_ICE + min( P_deploy, P_K,cap(v, mode) ) ]
```

u is the driving force of the rear tyres per unit mass, and h_D the height of the drag centre.

with κ_D = (ρ/2)C_D·A/m and κ_L = (ρ/2)C_L·A/m.

**Derived.** Every force term is divided by m, so a speed trace identifies **P/m**, **C_D·A/m** and **C_L·A/m**, never P, C_D·A, C_L·A and m separately. Fit mass-normalised parameters **at a stated reference mass m_ref**: an assumed or estimated operating mass, a prior with its uncertainty. The regulations give only a lower bound and do not set it. At another mass m, P/m, C_D·A/m and C_L·A/m scale by m_ref/m while μg does not (P23). Over a race the fuel burn (about 70 kg in 2026, **assumed**) raises all three by about 9 % (mechanical review Part 1, S7), so race laps are fitted with m(lap) = m_dry + fuel(lap), never with constant per-kg values. The ratios L/D and P/C_D·A are mass-free, so top speed barely moves while acceleration and fast-corner speeds do.

Mass itself comes from outside (Section C Issue 21, **sourced**): the minimum is 724 kg plus the Nominal Tyre Mass, and 726 kg plus it in qualifying and sprint qualifying (C4.1). Car Mass includes the tyres, the driver and driver ballast, but not fuel (App. C1 Part A). Driver plus ballast is at least 82 kg (C4.5.2). A heat hazard adds 5 kg in a TTCS for which it is declared, and 2 kg in any LTCS or TTCS without a declared hazard at a competition where a heat hazard was declared for any session (C4.6; TTCS and LTCS as the regulations define them). The Nominal Tyre Mass is the mean of 50 new production dry tyres per axle, published by the tyre supplier before the season (C4.7); the value has not been found. These are lower bounds, not operating mass. With load sensitivity (4.4), mass also enters the grip itself, so m_ref must be stated and its uncertainty carried.

**Traction limit (checked (toy), review c3).** Without the min(·), the forward pass implies 5.1 g of acceleration 5 m after a 62 km/h hairpin, where rear-axle grip allows 1.1 g. In fitting, the error doesn't show as a lap-time error. It pulls P/m down on every straight that starts from a slow corner, and from there into the clipping and deployment estimates (4.3). The traction term also removes the singularity of P/v at v = 0.

**Longitudinal load transfer (derived, P27, P28; checked (toy), c8).** A pitch-moment balance about the centre of gravity gives the rear-axle load gain [(F_x − F_rr)·h + F_D·(h_D − h)]/ℓ, with F_x the tyre driving force, F_rr rolling resistance and F_D drag (P27). The tyre force sets it, not the net acceleration: drag acting at the centre-of-gravity height cancels the inertia it removes, so at a steady top speed the gain is F_D·h/ℓ, not zero. Slope gravity acts at the centre of gravity and drops out. With the friction ellipse on the transferred load too, the traction limit is u_max above (P28). h_D is **assumed** equal to h until a prior exists; an aerodynamic pitching moment beyond the drag height is not modelled. At e = 1 the limit rises 15 to 23 % for h from 0.25 to 0.35 m (**assumed**), ℓ = 3.4 m (C2.3.3 maximum) and μ_x = 1.8. In the axle car of 4.12 on the toy circuit, the traction gain is 0.23 s, and with load-sensitive tyres the same transfer costs 0.06 s under braking (4.5), a net 0.18 s. Where it acts matters more than its size: leaving it out biases P/m on every straight that starts from a traction-limited exit. The limit needs 1 − μ_x·e·h/ℓ > 0, true for any realistic car (μ_x·h/ℓ ≈ 0.16), and the code asserts it. At v = 0 the min(·) returns the traction term, so P_w/(m·v) is evaluated only above a small speed floor. Applying the whole-car ellipse factor e to the rear axle alone is an effective approximation; the per-axle form is the axle car's (4.12).

**Air-relative speed.** Drag acts on v_air, the speed relative to the air. OpenF1 `weather` gives wind speed and direction about once a minute; project it onto the track heading and carry its error.

Confounders: gradient θ (from track elevation), slipstream (exclude laps with a car close ahead), rolling resistance (small, nearly collinear with the constant term), deployment below the cap (4.3).

### 4.2 Two drag states (2026 active aerodynamics)

2026 cars switch between a cornering mode and a straight-line mode, so C_D·A/m takes two values. **Derived:** a single-drag fit averages them and biases both drag and power. **Answered (investigation 03):** the mode is not observed. In a 2026 sample, `car_data.drs` is null in every row and no other channel exists. Infer the mode from position on the lap, and carry misclassification as uncertainty. For 2023 to 2025 the `drs` field does exist, so straights with DRS closed give the cornering-configuration drag (used in 4.11).

**Mode transitions (hypothesis).** The switch is not instantaneous: LibreCorsa's LC26 uses 0.2 s. Braking happens in the corner mode, so model the mode as a function of s with that lag, and carry misclassification as uncertainty.

### 4.3 Power along the lap and energy deployment

In 2026 total power is engine plus electrical deployment under an energy budget, and deployment varies along the lap, so P is not a function of speed. Fit **effective power per straight**.

Rule changes from the Miami GP (1 May 2026, FIA statement of 20 April 2026): peak super-clip power 250 kW to 350 kW; qualifying recharge limit 8 MJ to 7 MJ. These are configuration with a source, never constants in code.

**ERS-K power is capped by speed and by sector (sourced, C5.2.8; checked (toy), review c3).** From 290 km/h the cap is 1800 − 5v kW (v in km/h), and from 340 km/h it is 6900 − 20v, reaching zero at 345 km/h. With Overtake the cap is 7100 − 20v, so full power holds to 337.5 km/h. In specified race sectors it is 250 kW below 310 km/h (C5.2.8(iii); in the FIA's words, 350 kW from corner exit to braking point and 250 kW elsewhere). Consequences:

- Identity 8 (v_max³ = (P/m)/κ_D) does not hold in 2026. The toy car reaches 381 km/h at constant power, but 336.4 km/h under the cap and 346.7 km/h with Overtake. The top-speed condition is η(P_ICE + P_K,cap(v)) = m·κ_D·v³ + C_rr·m·g·v.
- The cap is a known excitation. Between 290 and 345 km/h electrical power falls by a known amount per km/h, which separates κ_D from ICE power better than constant-power straights do. Deployment may sit below the cap (strategy, state of charge), so the cap is an upper bound with a latent "at cap" state.
- Effective power per straight stays, but its prior comes from the sector rules: some straights are capped at 250 kW by regulation, not by the car.

**Clipping signature (hypothesis to test):** full throttle, no braking, and speed falling for at least a set duration after a peak on a straight, beyond what drag at that speed explains. False-positive mechanisms: drag itself, gradient, the end of a slipstream, a lift the throttle trace misses at 3.7 Hz. Always labelled inferred.

### 4.4 Cornering: separating grip from downforce

At the grip limit, with κ the path curvature:

```
v²·κ = μ·(g + (ρ/2)(C_L·A/m)·v²)  =  μ·g  +  μ·(ρ/2)(C_L·A/m) · v²
```

**Derived.** Plot each corner's peak lateral acceleration against v². It is a straight line: **intercept μ·g** (mechanical grip), **slope μ·(ρ/2)(C_L·A/m)** (downforce effect). The two separate only if the circuit has both slow and fast corners; with corners at similar speeds the line is undetermined. Grip μ depends on surface and temperature, so expect it to change between circuits.

Error sources: apex sampling bias (4.6), curvature error (4.7), combined braking and turning, banking and elevation, tyre load sensitivity (μ falls with load), which bends the line.

**Flat-out corners must be excluded (investigation 05, derived and checked (toy)).** If 1/R ≤ μ·(ρ/2)(C_L·A/m), downforce alone holds the car, so there is no grip-limited speed and a_y sits below the line. Including two such corners in a toy fit with *exact* speeds gave μ̂ = 1.87 for a true 1.6. Select corners by throttle below 100 % or brake applied near the apex.

**Load sensitivity biases the line (checked (toy), review c4).** LibreCorsa's own f12026-car tyre table gives μ = 2.065 at 2 kN per tyre, 1.833 at 4 kN and 1.505 at 10 kN. With it, the line fitted from 72 to 306 km/h gives μ̂ = 2.23 against 2.07 at static load, and κ_L 36 % low (2.79 × 10⁻³ against 4.36 × 10⁻³ m⁻¹). The slope measures marginal grip per newton of downforce, μ + F_z·dμ/dF_z, not μ. Fit μ(F_z) = μ₀ − μ₁·F_z/F_z0 with an external prior on μ₁, and report κ_L as a band over it. Where corners span enough speeds, a v⁴ term shows which effect dominates: convex means aero load rising faster than v² (for example a falling ride height), concave means load sensitivity. LibreCorsa's LC26 reference table is convex (c₀ = 20.3 m/s², μ ≈ 2.07, 0.91 m/s² RMS off a straight line); its simulator's own curve is concave.

**Mass and load transfer in load sensitivity (derived, P18, P23, P31; checked (toy), c8).** μ(F_z) is per tyre in newtons, so μ₁ meets the mass: at equal loads F_z = m(g + κ_L·v²)/4, and a tyre-table prior on μ₁ needs m_ref (4.1) and the load split. With linear μ(F_z) the whole-car loss is (μ₁/F_z0)·ΣF_z,i² over the four wheels (P31), so load transfer multiplies it by R = 4·ΣF_z,i² / (ΣF_z,i)², computed from the actual wheel loads: weight and aero split, roll-stiffness split, track and h. The closed form 1 + (2μh/t)² (P18; 1.49 at μ = 1.8, h = 0.30 m, t = 1.55 m) holds only for equal axle loads with a matching roll split, so it is an illustration, not a multiplier to use. Over the prior ranges h 0.25 to 0.35 m, t 1.50 to 1.60 m, roll stiffness 45 to 65 % front and weight 42 to 48 % front, R runs from 1.34 to 1.73 at 90 km/h and from 1.22 to 1.49 at 288 km/h (c8). In the axle car of 4.12, the cornering line gave κ_L 36 % low at equal loads and 38 % low with load transfer. Fitting μ(F_z) with the per-tyre μ₁ still left it 14 % low; with μ₁·R(v) from the true priors, 2.4 % high, and the closest fit (RMS 0.13 against 0.41 m/s²). With R(v) from each of 81 prior combinations, κ_L came out between 6 % low and 8 % high, and the best-fitting combination was not the true one (+3.8 %, RMS 0.05). So μ₁ is an effective prior derived from the assumed axle car, reported as a band over h, t, roll split and weight split; the fit cannot choose those priors. A power law μ ∝ F_z^(n−1) is not used: from 15 corners its exponent and κ_L correlate at −0.98, and the Magic Formula's peak friction is linear in normalised load (Pacejka).

### 4.5 Braking

```
a_b(v) = μ_x·(g + κ_L·v²)·e + κ_D·v_air² + C_rr·g + g·sin θ
```

Deceleration rises with speed because downforce and drag rise with v². At 3.7 Hz with a binary brake signal, braking-zone length and average deceleration are measurable; exact braking points are not. Braking estimates of μ and C_L·A/m should agree with cornering ones: a consistency check, not new freedom. The factor e = √(1 − (a_y/a_y,max)²) is the friction ellipse (4.1): braking while turning leaves less longitudinal grip. Without it, the backward pass brakes too late into every corner.

**Brake balance (derived, P21, P22, P32; checked (toy), c8).** The formula above assumes both axles reach their limit together (ideal balance), and then longitudinal load transfer cancels (P21). With a fixed front share β, the tyre braking force per unit mass b is the smaller of the two axle limits (P32):

```
front:  μ·e_f·( g·w_f + κ_Lf·v² + C_rr·g·h/ℓ + κ_D·v_air²·(h − h_D)/ℓ ) / (β − μ·e_f·h/ℓ)
rear:   μ·e_r·( g·w_r + κ_Lr·v² − C_rr·g·h/ℓ − κ_D·v_air²·(h − h_D)/ℓ ) / (1 − β + μ·e_r·h/ℓ)
```

e_f and e_r are the per-axle ellipse factors (1 in straight-line braking). The forward transfer comes from the tyre braking force plus rolling resistance, not the total deceleration, by the moment balance of 4.1 (P27). The limit equals the ideal value at one β only. In the axle car, β = 0.58 (**assumed**) cost 0.07 s on the toy lap. With load-sensitive tyres even ideal balance loses grip to forward transfer: 0.06 s. β is not observed: it is a prior, not a fitted parameter.

### 4.6 Sampling at about 3.7 Hz

Sample interval Δt ≈ 0.27 s, so distance between samples is v·Δt: about 22 m at 80 m/s, about 7 m at 25 m/s.

The sampling is also **irregular**: median gap 0.240 s, 90th percentile 0.400 s, maximum 0.88 s, and speed comes in whole km/h, ±0.14 m/s (investigation 03).

**Derived.** Sampling alone never understates the minimum, so its bias is positive. How much depends on the shape of the apex:

- **Smooth minimum,** v(t) ≈ v_min + ½·v̈·t²: mean bias v̈·Δt²/24, at most v̈·Δt²/8. Second order in Δt.
- **Cusp minimum** (braking at a_b straight into accelerating at a_a; investigation 05): mean bias (Δt/2)·a_a·a_b/(a_a + a_b), at most twice that. **First order in Δt.** Checked numerically to within 0.05 %.

Real apexes lie between the two shapes, so the cusp value is an upper bound. Because a_y = v²κ, a relative speed error δ gives about 2δ relative error in lateral acceleration.

**Whole-km/h speed (derived, P24; checked (toy), c9).** OpenF1 gives speed in km/h and its samples are whole numbers, but its documentation does not state the quantisation rule (**open**). With nearest rounding the recorded minimum can sit up to 0.139 m/s below the true one; with truncation, up to 0.278 m/s, and every reading is 0.139 m/s low on average. In c9 (gamma-distributed gaps matched to the 2026 probe), rounding put the recorded minimum below the truth on 1.4 % of cusp apexes and 23 % of smooth ones, and left the mean unchanged in that simulation (1.404 m/s for the cusp). Truncation did so on 5.6 % and 61 %, with the mean 0.139 m/s lower. So the formulas above give the sampling part of the mean bias, not a bound on every corner, and the rounding rule moves the total.

**Revised by investigation 05 (checked (toy), illustrative parameters).** This section previously said the bias is largest in fast corners and inflates the downforce slope. In a toy using the real OpenF1 gap pattern, the bias was negligible on constant-radius arcs. On point-apex corners it was 0.25 to 0.99 m/s in the mean, up to 2.2 m/s at the 95th percentile, and 3 to 4.4 % in a_y. It was largest in **medium** corners (R 40 to 90 m) and small in the fastest grip-limited one. The cornering line came out with **μ overstated by 4.3 % and the downforce slope understated by 5.3 %**, several times its bootstrap spread. The sign of the slope bias depends on how corner sharpness varies with speed on a circuit, so it is not general. Remedy: fit a braking and an acceleration branch to all samples around the apex instead of taking the minimum sample. Validate by downsampling LibreCorsa high-rate traces to the real gap pattern.

**Use the length-biased gap (checked (toy), review c5).** With irregular sampling, the gap that contains an apex is a length-biased draw, so Δt in the formulas above is E[G²]/E[G], not the mean or median gap. On the OpenF1 probe (228 gaps, 2026: median 0.240 s, mean 0.262 s, 90th percentile 0.400 s, maximum 0.88 s), E[G²]/E[G] = 0.296 s; the 2023 sample gives 0.302 s. A renewal-process simulation on those gaps, with a cusp apex braking at 40 m/s² and accelerating at 12 m/s², gave a mean bias of 1.364 m/s. The formula gives 1.366 with 0.296 s, 1.246 with 0.27 s and 1.208 with the mean gap.

Differentiating speed to get acceleration amplifies noise; use a smoothing or model-based estimate and propagate its error.

### 4.7 Track geometry and curvature

Curvature from discrete points is sensitive to smoothing and spacing. TUMFTM's centreline is smoothed and may not sit mid-track, and cars do not drive the centreline: use the optimised racing line, and carry curvature error as uncertainty on μ. Car positions are projected onto track distance s. Checks: the track closes, and its length matches the official lap length.

TUMFTM covers 16 of the 26 venues raced from 2023 to 2026 and has not changed since September 2021 (investigation 03). OpenF1 location, in decimetres at about 3.7 Hz, is available everywhere. **Hypothesis:** location averaged over many clean laps from many cars gives a driven line good enough for curvature at every venue. It would also check TUMFTM's lengths. **Open:** the curvature error of that average, and its effect on μ.

**Two products, not one (derived).** Static track geometry (published boundaries, centreline, elevation, layout version) is a property of the circuit and is exempt from cut checks. A racing line estimated from telemetry is not: it depends on car generation, conditions and session, so it carries its training window and cut and is never exempt from leak checks.

**Projection constrained by progress (derived).** Nearest-point projection can jump between hairpin arms or parallel straights closer than the 15 m rejection radius. Require s to advance by between v_min·Δt and v_max·Δt per sample within a lap, flag the pit lane separately, and check cumulative distance against sector boundaries and lap length.

### 4.8 Lap selection

Qualifying laps are the best identification data: low fuel, full effort, little tyre saving. Exclude: laps with a car close ahead (slipstream, dirty air, from intervals), yellow flags, out-laps and in-laps, wet laps. Race laps mix fuel load, tyre saving and lift-and-coast; driver differences remain and are reduced by fitting both team-mates' best laps. Qualifying laps also give the cleanest reference mass (4.1): little fuel, and a stated minimum.

### 4.9 Joint estimation

Parameters θ = [P/m per straight, C_D·A/m in each mode, μ, C_L·A/m, braking], fitted by weighted, regularised nonlinear least squares on speed:

```
θ̂ = argmin Σ w_i·(v_pred,i(θ) − v_obs,i)² + λ·R(θ)
```

Report the parameter covariance from the Jacobian, correlations between parameters, and intervals (covariance, profile likelihood or bootstrap over laps). A parameter whose interval is effectively unbounded is reported as **unidentified**, not given a value.

### 4.10 Identifiability summary

| Quantity | Class | Why |
|---|---|---|
| Speed, throttle, brake, gear, position | observed | in the data |
| Lap and sector times | observed | in the data |
| Longitudinal acceleration | calculable, noisy | differentiated speed |
| P/m per straight | estimable where traction-limited exits are modelled (4.1) | acceleration on straights; in 2026 bounded by the C5.2.8 cap |
| C_D·A/m, per mode | estimable if mode known | top-speed and acceleration shape; the 2026 speed cap helps separate it from ICE power (4.3) |
| μ (mechanical grip) | estimable per circuit, on calibrate circuits only; at a compare circuit μ is a prior (7) | intercept of the cornering line |
| C_L·A/m | estimable if corner speeds vary, as a band over tyre load sensitivity | slope of the cornering line (4.4) |
| Mass | externally constrained | regulatory lower bounds only (C4.1, C4.5.2, C4.6); m_ref is an operating-mass prior with its uncertainty, not set by C4.1; it enters load sensitivity (4.1, 4.4) |
| P, C_D·A, C_L·A in absolute units | not identifiable alone | need mass |
| Tyre wear k, fuel effect f | k − f per stint; separate only after stops | section 3.2 |
| Battery state, deployment map | inferable at best | only through speed on straights |
| Suspension, tyre slip curves, setup | unidentifiable | not in the data |
| Centre-of-gravity height, track, roll-stiffness split, brake balance | unidentifiable | priors in the axle car (4.12) |
| L/D = C_L·A / C_D·A | a band (2023 to 2025) | ratio of fitted terms; mass cancels, load sensitivity does not (4.4, 4.11) |

### 4.11 Lift-to-drag: the one link to a wind tunnel (investigation 04)

Mass cancels from the ratio of the cornering slope to the straight-line drag:

```
L/D = (c₁ / κ_D) · (g / c₀)     where  c₀ = μg,  c₁ = μ(ρ/2)C_L·A/m,  κ_D = (ρ/2)C_D·A/m
```

**Derived.** The telemetry therefore predicts a dimensionless number that an aerodynamic computation can contradict. That makes it a falsification test of the reduced model's assumption that one μ multiplies both mechanical and aerodynamic load. It is valid for 2023 to 2025 with DRS-closed straights only. In 2026, straight-line drag is the low-drag mode, not the cornering mode. It inherits the sampling bias of c₁ (4.6: −5 % in the toy). It also inherits the load-sensitivity bias of 4.4: with LibreCorsa's tyre table, telemetry L/D came out at 2.99 against a true 4.69, 36 % low. A wind-tunnel value can therefore only be compared with an L/D band over the load-sensitivity prior. Against a point estimate, a correct aero model would be rejected.

**CFD order (derived; second pass).** CFD comes last because of the value of the information. The telemetry side of the comparison is already uncertain by about a third from load sensitivity alone, so a sharper CFD number changes no decision until that band narrows. When it does, go in this order:

1. Verify the OpenFOAM setup on the Turbulence Modeling Resource cases (NASA and the AIAA working group; moved to tmbwg.github.io/turbmodels in February 2026).
2. Validate the process on the DrivAer experimental dataset (Varney et al. 2020: a 25 % scale road car with forces, pressures and PIV; dataset CC BY-NC 4.0).
3. Only then return to an open-wheel shape, with moving ground, rotating wheels and three grids.

A road car validates the process, never an F1 number.

The Inductiva wind-tunnel case (`references/wind-tunnel`) is steady RANS (k-ω SST, wall functions, one surface layer), with moving ground and **static wheels**. Its defaults are **10 m/s and 50 iterations with no convergence check**. It rescales the generic mesh by 0.839 to fit its tunnel, with surface cells of about 6 cm at its default resolution. Re is about 3 × 10⁶ against about 3 × 10⁷ when racing. Its L/D = −C_L/C_D does not depend on reference area or scale. **As it stands it supports nothing quantitative.** With iteration and grid convergence at resolutions 3 to 5, it could give an order-of-magnitude band on L/D for a generic open-wheel shape, never a parameter for any team's car. The static `assets/openfoam_input` case contains the tutorial **motorbike**, not the car. Not run; recommended only once telemetry L/D exists, and then on the college cluster.

### 4.12 Beyond the point mass: the axle car (checked (toy), c8)

The point mass of 4.1 to 4.5 stays the estimator, because its parameters are the ones a speed trace can identify. Three effects it leaves out change what those parameters mean: load transfer, load-sensitive tyres and mass. The axle car adds them in the form standard in quasi-steady-state lap simulation, a g-g-v envelope built from a car model (Massaro and Limebeer 2021; Lovato and Massaro 2022):

- mass explicit, m = dry mass + fuel;
- per-tyre friction μ(F_z), here LibreCorsa's f12026 table;
- static weight split, aero balance, centre-of-gravity height h, wheelbase ℓ, track t and the front share of roll stiffness;
- lateral load transfer per axle, longitudinal load transfer between axles from the tyre force (P27, drag at the centre-of-gravity height), a traction limit on the rear axle, ideal or fixed brake balance, and a friction ellipse per axle.

At each speed, the lateral limit is the largest a_y both axles can carry: m·a_y·w_f at the front and m·a_y·(1 − w_f) at the rear. The longitudinal limits follow, with the ellipse applied per axle. Its extra parameters are not identifiable from public data (4.10), so they are **priors**, never fitted.

What it changed on the toy circuit of section 5 (Heun at 1 m; inputs **assumed**: 838 kg, h 0.30 m, t 1.55 m, 55 % of roll stiffness, 45 % of weight and 45 % of downforce at the front, β 0.58):

| Effect | Change |
|---|---|
| Lateral load transfer | +0.80 s (52.30 s without it, 53.11 s with it) |
| Longitudinal load transfer, traction | −0.23 s |
| Longitudinal load transfer, braking with load-sensitive tyres | +0.06 s |
| Fixed brake balance 0.58 instead of ideal | +0.07 s |
| Fuel mass | 0.0147 s/kg (a per-kg point mass gives 0; the point mass rescaled for mass gives 0.0099) |

Uses:

1. **A richer world for synthetic recovery (7).** Telemetry generated by the axle car is fitted by the point mass, which must recover effective parameters with honest bands. c8 shows what "effective" costs: κ_L 36 to 38 % low with a constant μ.
2. **The source of the effective μ₁ prior (4.4):** per-tyre load sensitivity times the per-wheel multiplier R(v) (P31), with its band over h, t, roll split and weight split.
3. **Mass what-ifs (5.1).** Fuel and ballast questions need the axle car: with per-kg parameters a mass change does nothing.

**Open:** priors for h, t, roll-stiffness split and brake balance on 2026 cars, and whether the axle car's lap-time changes hold on LibreCorsa traces.

---

## 5. The lap layer (quasi-steady-state solver)

Distance s is the independent variable, along the racing line, in steps Δs.

1. **Cornering limit:** at each point, the highest v satisfying v²κ ≤ μ(g + κ_L·v²), so v_max = √(μg / (κ − μκ_L)) where κ exceeds the aero term, else unlimited.
2. **Forward pass** (acceleration): d(v²)/ds = 2·a_x(v, s), with a_x from 4.1 (power, traction limit, friction ellipse, drag for the active mode, the C5.2.8 cap), capped by the limit.
3. **Backward pass** (braking): from the end, d(v²)/ds = 2·a_b(v, s) from 4.5, capped likewise.
4. **Speed profile:** the minimum of the three envelopes at each point.
5. **Time:** Δt_i = 2Δs / (v_i + v_{i+1}), exact under constant acceleration over a step; lap time T = Σ Δt_i; sector times from sector boundaries.

**Integrator (checked (toy), reviews c3 and c7).** Integrate passes 2 and 3 with Heun's method (RK2) in v², not explicit Euler. The first version of this table used a toy circuit whose segments were rounded to whole steps, so its length changed with Δs (3,757 to 3,760 m) and the errors mixed geometry with integration. Re-run with the curvature defined once and only sampled (c7), against the converged lap of 52.4537 s (Heun at 0.0625 m and Richardson-extrapolated Euler agree to 0.0001 s):

| Δs | Explicit Euler | Heun |
|---|---|---|
| 8 m | +0.657 s | −0.103 s |
| 4 m | +0.284 s | −0.063 s |
| 2 m | +0.168 s | −0.006 s |
| 1 m | +0.079 s | −0.003 s |
| 0.5 m | +0.039 s | −0.001 s |

Euler is first order (measured order 0.9 to 1.2 from 2 m down). Heun's measured order is irregular, because the minimum of the envelopes and the clamp to the cornering limit make the right-hand side non-smooth, but its error stays below 0.01 s from 2 m. The halving test (lap time changes by less than 0.05 % when Δs is halved) fails for Euler down to 1 m and passes for Heun from 2 m. Use Heun at Δs = 1 m: about 0.003 s, 0.006 % of the lap. Clamping Heun's predictor to the cornering limit changed nothing.

**What the omissions cost (checked (toy), review c3).** On a toy circuit of eleven segments with corner radii from 15 to 220 m, using LibreCorsa F12026 parameters (C_D·A 1.216 m² in Z-mode and 0.936 m² in X-mode, C_L·A 5.70 m², μ 1.8), with 800 kg, wheel efficiency 0.92 and a 400 kW ICE: pure envelopes lap in 51.09 s, adding the traction limit gives 52.05 s, and adding the friction ellipse gives 52.54 s. Speeds 100 m after the 62 km/h hairpin are 193, 161 and 157 km/h.

**Requirement:** the solver uses exactly the equations of the estimator (section 4), so the forward and inverse models cannot disagree. Discretisation error is checked by halving Δs.

What quasi-steady-state still assumes away: transient load transfer, yaw dynamics, tyre temperature, driver error. Expected to matter most in fast direction changes. **Open:** size of that error.

### 5.1 What-if experiments

Lap-time sensitivity to each parameter, ∂T/∂θ, by finite differences or analytically per segment. Corner-limited segments respond to grip and downforce, power-limited segments to power and drag, and the switch points make the response nonlinear. A what-if outside the range of fitted parameters is labelled **extrapolated**. Uncertainty comes from propagating the parameter covariance. A question about absolute mass ("10 kg lighter") needs the external mass constraint and the axle car (4.12), because per-kg parameters do not respond to mass, and is labelled accordingly.

---

## 6. Connecting the layers

### 6.1 Vehicle and lap layers to the race layer

The race layer receives two numbers from the lap layer, never its internals:

1. **Clean-air pace per team per circuit,** as a prior or offset on the driver base b_d. Since b_d is pace on the reference compound (3.1), the clean-air pace must be stated for that compound, or converted with an identified offset difference. **Open:** combine as a prior, an offset, or a replacement, decided by which predicts held-out laps better.
2. **The lap-time change from a car change,** which shifts b_d for that team in the race simulator.

Tyre wear, fuel, traffic, pit stops and safety cars stay in the race layer. There is one definition of each quantity; no second simulator, no second ingest.

### 6.2 From a car change to points

Car change → lap-time change (with interval) → race simulator → change in expected points and in the finishing-position distribution. Monte Carlo noise and parameter uncertainty are kept separate. **Open:** the smallest car change whose effect on points is distinguishable from zero.

### 6.3 From points to money (optional)

Prize money is split by constructors' championship position in the *previous* season (published estimates: about 14 % of the pool to the champion down to about 6 % for last; the exact split is confidential). So:

points this season → distribution of championship position → estimated prize money next season → discounted one year → present value.

Labelled modelled and estimated throughout. It also gives a principled basis for the verdict threshold in 3.5: an error that costs a championship position is worth more than one that costs a point.

---

## 7. Validation strategy

| Test | What it checks | Ground truth |
|---|---|---|
| Synthetic recovery, race layer | Engine and fitting reproduce known parameters and planted decisions | Generator written independently of the engine |
| Synthetic recovery, vehicle layer | Estimator recovers known car parameters within its intervals | Generator independent of the estimator |
| Game as ground truth | The reduced model's effective parameters stay meaningful when the world is richer than the model (tyre slip, suspension, active aero) | LibreCorsa run headless (`references/librecorsa-mit/scripts/race-headless.ts`), high-rate traces downsampled to 3.7 Hz |
| Real holdout | Prediction of unseen laps and sessions | OpenF1 |
| Cross-circuit (held-out circuit) | P/m and drag per mode stay stable. Nothing is fitted on any session at a compare circuit (CLAUDE.md invariant 13): μ there is its prior from the calibrate circuits, and setup differences are reported as unexplained gap (mechanical review Part 1). This is the protocol the gate uses | OpenF1, calibrate and compare circuits of the split |
| Held-out session (secondary) | Qualifying or practice fits μ at a circuit and the race there is predicted. It answers a different question, runs on calibrate circuits only, and is never reported as held-out-circuit validation or used by the gate | OpenF1, calibrate circuits |
| Axle car as ground truth, vehicle layer | The point mass's bands cover its effective values when load transfer, load-sensitive tyres and mass are present | The axle car of 4.12, with its priors drawn per run |
| Real replay and known calls | Race layer against what happened and against consensus | OpenF1 and race reports |
| Game as ground truth, race layer | Whether the 3.1 and 3.2 fit splits wear from fuel correctly, which real data cannot show | LibreCorsa headless stints with wear only, fuel only, and both (`scripts/race-headless.ts --laps-table`, wear and fuel toggled in a local patch) |
| Closed forms as oracles | Engine and solver agree with 3.8 and 4.3 when traffic and noise are off | Property tests |

**Independent implementations must not share omissions.** Two implementations that leave out the same physics agree with each other and are both wrong. The synthetic telemetry generator and the lap solver both need the traction limit, friction ellipse and C5.2.8 caps of 4.1 and 4.3, and both are checked against LibreCorsa traces as a third world. Before LibreCorsa serves as ground truth for energy, patch its speed taper (section 10).

**External benchmarks (sourced; second pass).** Every outside source, its licence and how it is used is in `docs/RESEARCH_REGISTRY.md`. The ones that test this file:

- **TUMFTM race-simulation** (LGPL-3.0, parameter files for 121 races from 2014 to 2019) and **laptime-simulation**: cross-implementation tests. Feed the same synthetic inputs to both engines and compare the outputs. Their parameters predate the 2022 and 2026 rules, so they are never priors and never a realism check; their own README says exact reproduction of real races is practically impossible.
- **TUM f1-timing-database** (2014–2019, CC BY-NC-SA 3.0, with full-course-yellow phases per lap): more data for the SC and VSC hazard by race phase (3.3), flagged by era.
- **Pitwall** (Santillana, arXiv 2607.06495, July 2026), the nearest published system: a calibrated per-lap Monte Carlo engine whose language briefings are checked claim by claim. It reports a held-out 2025–26 Brier score of 0.0745 and ECE of 0.0297. Those are a comparison point for Task 13, not a target to copy, because its fit pools 2018–2024 across the 2022 rule change, which this project's era discipline forbids.
- **Comparing an outside simulation:** same race, same cut, same seeds, outputs as finishing-position distributions and stop laps, compared with the paired-difference rules of 3.6.

A model is not validated by reproducing the data it was fitted on. A wrong set of physical parameters that gives the right lap time is a failed identification, and the reports must show it.

---

## 8. Open questions, in order

Answered since the first version, on toy data or by request; none is established on real races:

- How quickly wear and fuel separate, and what a pre-stop recommendation can carry: the first few stops; offsets are the bigger pre-stop gap (investigation 02).
- How to treat practice laps: one intercept per practice stint, never pooled with race laps remaining (02).
- Whether OpenF1 exposes active-aero mode or energy: no (03).
- Size of the apex sampling bias: up to about 1 m/s mean and 2.2 m/s at the 95th percentile on point apexes, μ +4 %, downforce slope −5 % in a toy (05).
- Which sampling interval the bias formula takes: E[G²]/E[G] = 0.296 s (review c5).
- Whether a safety car raises the optimal stop count by 1.35: no; replaced by the SC window (review c2).
- Cost of leaving out traction and combined slip: 1.44 s on a 52.5 s toy lap (review c3).
- Solver error on step-independent geometry: Heun at 1 m within 0.003 s (c7).
- Whether the recorded apex minimum can understate the true one: yes, by at most 0.139 m/s (c9).
- Whether SC laps can be counted as full laps: no; −18 to −23 % bias in k and f in a toy (c10).
- Whether to calibrate on new tyre sets only: no; it loses the stop that separates wear from fuel (c10).

Still open:

1. Check investigation 02 on real 2023 and 2024 races: prior influence by cut lap, and offset identifiability (needs the snapshot).
2. Curvature from OpenF1 location averaged over many laps, against TUMFTM, and its error on μ (next investigation).
3. Apex bias on LibreCorsa high-rate traces downsampled to the real gap pattern.
4. How the lap layer's pace should combine with the race layer's driver base.
5. Verdict threshold from error cost.
6. Smallest car change distinguishable in points.
7. Propagating parameter uncertainty (H and the posterior in 3.2) into race outputs (3.6).
8. Size of the quasi-steady-state transient error (5).
9. A prior for tyre load sensitivity μ₁, and the resulting L/D band (4.4, 4.11).
10. The pass-probability model for 2026, fitted within 2026 (3.4).
11. Whether L_SC = L − (F_seg − 1)·t_seg matches observed SC and VSC stops (3.3, analysis A5).
12. Whether the fifth verdict, "too close to call", is adopted (3.5).
13. Which tyre model wins the 3.9 competition on 2023–24.
14. The 2026 qualifying recharge floor in C5.2.10(ii) (section 10).
15. Tyre-age and fuel weights for SC and VSC laps, ω and φ (3.1, 3.2).
16. Reference mass per session, and its uncertainty (4.1).
17. Priors for centre-of-gravity height, track, roll-stiffness split and brake balance on 2026 cars (4.12).
18. Whether the additive-outlier model beats Student-t innovations in the 3.9 competition (3.1).
19. The quantisation rule of OpenF1 speed: rounding or truncation (4.6).
20. The conversion γ of earlier-session tyre laps to race green-lap equivalents (3.1).
21. Covariates for structured pace management: tyre saving, lift-and-coast, managing to a gap (3.1).

---

## 9. How everything connects

Every number in the system sits on one chain: **observation → feature → parameter → simulated outcome → decision.** The links between chains are identities: the same parameter appears in two places, so one part of the system can check another. This section is the map; the sections cited hold the derivations.

```mermaid
flowchart LR
  subgraph OBS[Observed: OpenF1, TUMFTM]
    laps[laps, sectors, traps]
    stints[stints]
    pit[pit lane_duration]
    rc[race_control]
    iv[intervals]
    grid[starting_grid]
    cd[car_data v, throttle, brake]
    loc[location, dm]
    tum[TUMFTM line]
  end
  subgraph FEAT[Features per lap or sample]
    age[tyre age a]
    rem[laps remaining r]
    clean[clean lap, track status]
    gap[gap ahead]
    sdist[distance s]
    kap[curvature κ]
    ax[a_x on straights]
    ay[a_y at apexes]
  end
  subgraph RACE[Race parameters 3.1 to 3.3]
    b[b_d]
    o[o_c]
    kf[k_c and f]
    lp[L_pit]
    psc[p_SC]
  end
  subgraph VEH[Vehicle parameters 4]
    pm[P/m]
    kd[κ_D = ρC_D·A/2m]
    mu[μ]
    kl[κ_L = ρC_L·A/2m]
  end
  stints --> age
  laps --> rem
  rc --> clean
  pit --> clean
  iv --> gap
  cd --> sdist
  loc --> sdist
  loc --> kap
  tum --> kap
  cd --> ax
  cd --> ay
  kap --> ay
  age --> kf
  rem --> kf
  clean --> b
  clean --> o
  pit --> lp
  rc --> psc
  gap --> clean
  ax --> pm
  ax --> kd
  ay --> mu
  ay --> kl
  pm --> qss[Lap solver 5]
  kd --> qss
  mu --> qss
  kl --> qss
  qss -->|clean-air pace 6.1| b
  b --> eng[Race engine 3.4]
  o --> eng
  kf --> eng
  lp --> eng
  psc --> eng
  grid --> eng
  eng --> val[E points per action 3.5]
  val --> reg[regret ex ante, ex post]
  reg --> ver[verdict]
  val --> money[money 6.3]
  money -.->|threshold| ver
  kd -.->|L/D 4.11| wt[wind tunnel band]
  kl -.-> wt
```

### 9.1 The identities

| # | Relation | What it connects | Where |
|---|---|---|---|
| 1 | a + r = T − s on the green laps of a stint ⇒ only k − f is seen; with SC weights, separable only where ω/φ varies (P19) | tyre wear ↔ fuel ↔ safety cars | 3.2 |
| 2 | f̂ = f_fuel − e_track, f_fuel = (∂t/∂m)·ṁ; no linear e_track term is added (exactly collinear on an all-green race, only weakly separable through neutralisations) | fuel ↔ track evolution ↔ mass ↔ era | 3.2, 01 |
| 3 | H = (XᵀX + Λ)⁻¹Λ = ∂β̂/∂β₀ | every parameter ↔ its prior | 3.2 |
| 4 | s* = (k₂T + Δo)/(k₁ + k₂) + (k₁ − k₂)(½ − a₀)/(k₁ + k₂) | wear, offsets, age convention ↔ stop lap | 3.2, 3.8 |
| 5 | n* + 1 = T·√(k/(2L_pit)), a bound only | wear, pit loss ↔ stop count | 3.8 |
| 6 | cost = (k₁ + k₂)·Δs²/2; error of a paired difference = sd(P_A − P_B)/√N | flat optimum ↔ "not distinguishable" | 3.6, 3.8 |
| 7 | every force term divided by m; at mass m the per-kg terms scale by m_ref/m (P23) | speed trace ↔ P/m, C_D·A/m only ↔ fuel load | 4.1 |
| 8 | v_max³ ≈ (P/m)/κ_D before 2026; from 2026 η(P_ICE + P_K,cap(v)) = m·κ_D·v³ + C_rr·m·g·v | power ↔ drag ↔ top speed ↔ regulation | 01 C2, 4.3 |
| 9 | a_y = μg + μκ_L·v²; the slope is marginal grip under load sensitivity | grip ↔ downforce ↔ corner speed | 4.4 |
| 10 | a_b(v) = μ_x(g + κ_L v²)·e + κ_D v² at ideal brake balance; a fixed balance follows P32 | braking re-uses μ, κ_L, κ_D: a consistency check | 4.5 |
| 11 | L/D = (c₁/κ_D)(g/c₀), a band over load sensitivity | telemetry ↔ wind tunnel, mass-free | 4.11 |
| 12 | mean cusp bias = (Δt_eff/2)·a_a·a_b/(a_a + a_b), Δt_eff = E[G²]/E[G] | sensor rate ↔ μ, κ_L ↔ L/D | 4.6 |
| 13 | ∂T_lap/∂θ = −∫ v⁻² ∂v/∂θ ds | car parameter ↔ lap time; slow sections weigh most | 5 |
| 14 | clean-air pace → b_d; car change → Δb_d | vehicle layer ↔ race layer, through two numbers only | 6.1 |
| 15 | points → championship position → money | race outcome ↔ value ↔ verdict threshold | 6.3, 3.5 |
| 16 | pit under the SC ⇔ abs(ℓ − s*) < √(2(1 − ρ)L/(k₁ + k₂)) | SC timing, wear, pit loss ↔ stop decision | 3.8 |
| 17 | L = t_lane − t_seg + Δ_out; L_SC = L − (F_seg − 1)·t_seg | pit lane, SC lap factor ↔ pit loss | 3.3 |
| 18 | whole-car load-sensitivity loss × R = 4ΣF_z,i²/(ΣF_z,i)² from the wheel loads; 1 + (2μh/t)² only at equal axle loads (P18, P31) | load transfer ↔ μ₁ ↔ κ_L ↔ L/D | 4.4, 4.12 |
| 19 | rear load gain = [(F_x − F_rr)·h + F_D·(h_D − h)]/ℓ; traction limit u_max of 4.1 (P27, P28) | load transfer ↔ P/m on traction-limited exits | 4.1 |
| 20 | recorded apex minimum ≥ v_min − 0.139 m/s with rounding, − 0.278 m/s with truncation (P24) | speed quantisation ↔ apex bias | 4.6 |
| 21 | λ_t = (ν + 1)/(ν + e_t²/σ²), σ² a scale; Var = ν/(ν − 2)·σ² (P20, P29) | residual model ↔ weights ↔ estimator | 3.1 |

### 9.2 The patterns that repeat

1. **Data sees combinations, not parts.** k − f, b_d + o_c, P/m, C_D·A/m and L/D are what the data identifies. The split into parts always comes from somewhere else: a prior, a regulation, or a second experiment. The first question for any new quantity is *which combination does the data see?*
2. **Identification comes from things that change while others do not.** A stop resets age but not laps remaining. A compound change separates tyre from car. Slow and fast corners separate grip from downforce. DRS open and closed separates two drag states. A rule change separates eras. Without such a contrast, the prior is the answer, and the brief must say so.
3. **Errors near an optimum are quadratic; rankings are not.** Being a lap or two off the best stop costs little time ((k₁ + k₂)Δs²/2), but the same input error can flip which option ranks first. Hence "not distinguishable" (3.6) instead of a forced ranking. Square roots recur for the same reason: n* ∝ √(k/L_pit), Monte Carlo error ∝ 1/√N.
4. **Selection biases one way.** The minimum of unrounded samples overstates the minimum speed, on average; rounding or truncation to whole km/h can reverse the sign of the total error (4.6). Clean-lap filters keep the laps that went well. Including flat-out corners pulls grip up. When the selection rule picks extremes, the bias has a sign, and it must be modelled, not averaged away.

## 10. 2026 rule constants (sourced)

Configuration with a source, never constants in code (4.3). Values are from the FIA 2026 Technical Regulations, Section C, Issue 21 (19 October 2026), checked against Issue 17 (28 April 2026); every value below is the same in both unless stated. Sporting values are from Section B, Issue 09 (1 October 2026). The last column is LibreCorsa at `70b4bf7`, for anyone using it as a ground-truth world.

| Quantity | FIA value | Article | LibreCorsa |
|---|---|---|---|
| Minimum mass, race | 724 kg + nominal tyre mass | C4.1 | 769 kg (F12026), 768 kg (LC26), no fuel |
| Minimum mass, qualifying and sprint qualifying | 726 kg + nominal tyre mass | C4.1 | — |
| Car Mass | the car with tyres, plus driver and driver ballast, without fuel | App. C1 Part A | — |
| Driver plus ballast | ≥ 82 kg | C4.5.2 | — |
| Heat hazard | +5 kg in a TTCS for which a heat hazard is declared; +2 kg in any LTCS or TTCS without a declared hazard, at a competition where a heat hazard was declared for any session | C4.6 | — |
| Nominal tyre mass | mean of 50 new production dry tyres per axle, published by the tyre supplier before the season; value not found | C4.7, App. C1 Part A | — |
| Fuel energy flow | ≤ 3000 MJ/h, and ≤ 550 MJ/h per cylinder; below 10,500 rpm ≤ 0.27·N + 165 MJ/h | C5.2.3, C5.2.4 | about 70 kg/h at full throttle [assumed] |
| Fuel energy flow, partial load | ≤ 380 MJ/h at engine power ≤ −50 kW; ≤ 9.78·P + 869 MJ/h above (P in kW), the tighter limit below about 218 kW | C5.2.5 | — |
| ERS-K power | ≤ 350 kW DC | C5.2.7 | 350 kW deploy and harvest: matches |
| ERS-K cap, normal | 1800 − 5v kW below 340 km/h; 6900 − 20v from 340 to 345; 0 from 345 | C5.2.8(i) | LC26: linear from 290 to zero at 355 km/h, 53.8 kW at 345 where the rule gives 0. Does not match |
| ERS-K cap, Overtake | 7100 − 20v kW below 355 km/h; 0 from 355 | C5.2.8(ii) | LC26: full to 337, linear to 355. F12026 override about 250 kW at 320 km/h and 150 kW at 340, where the rule gives 350 and 300. Does not match |
| ERS-K cap, specified race sectors | 250 kW below 310 km/h, then 1800 − 5v | C5.2.8(iii) | absent |
| Energy store window | ≤ 4 MJ between maximum and minimum state of charge | C5.2.9 | 4 MJ: matches |
| Recharge per lap | ≤ 8.5 MJ; may be cut to 7 MJ where the FIA finds braking and part-load harvest cannot exceed 7 MJ; lower in qualifying (see Open); up to 0.5 MJ extra under B7.2; no limit on laps behind the SC in low grip | C5.2.10 | 8.5 MJ, no reductions |
| Qualifying recharge and superclip, from Miami (1 May 2026) | recharge 8 → 7 MJ at selected events; superclip 250 → 350 kW in qualifying and the race | FIA statement, 20 April 2026 | not modelled |
| MGU-K torque | ≤ 500 Nm | C5.2.11 | — |
| Race fuel | about 70 kg (a target, not a rule) | formula1.com | 40 kg default race fuel (LC26) |
| Dry compounds | C1 to C5; fronts 25 mm and rears 30 mm narrower than 2025 | Pirelli, formula1.com | soft, medium, hard slicks |
| Pit-lane speed | 80 km/h during the whole competition; Monaco 60 km/h | B1.6.3a; formula1.com | — |
| Tyre sets per driver, standard format | 2 hard, 3 medium, 8 soft; at most 13 dry sets used | B6.2.4, B6.3.4 | — |

On the toy car of section 5, LibreCorsa's taper moves top speed by 1.8 km/h and lap time by 0.09 s. Patch it before LibreCorsa serves as energy ground truth.

**Open:** Issue 21 prints the qualifying recharge floor in C5.2.10(ii) as "5 4MJ", most likely a struck 5 and an inserted 4 from the change markup; Issue 17 gave 5 MJ. Confirm it in the PDF before encoding it. C5.2.8(iv)'s low-grip curves are in FIA-F1-DOC-111, not yet read.

## 11. Where other documents differed

Settled on 25 November: each row names its decision in `docs/DECISIONS.md`, and the documents named were changed to match. The rows stay as the record of what each decision replaced.

| Document | Text before | This file says | Section | Decision |
|---|---|---|---|---|
| PLAN.md Task 8 | `L` diagonal with one `priors.strength` on every tyre and fuel coefficient, zero on driver bases | Reference compound with its column dropped; a prior sd per parameter in physical units; scaled columns | 3.1 | D01 |
| PLAN.md Task 8 | Clean lap within 107 % of the driver's median | Filters chosen without the model plus a gap-ahead filter; the residual cut only as a sensitivity check; a robust likelihood instead | 3.1 | D02 |
| PLAN.md Tasks 8 and 10 | Tyre age and laps remaining count every lap | SC and VSC laps weighted for tyres (ω) and fuel (φ) | 3.1, 3.2 | D03 |
| PLAN.md Task 8, Review Focus 4 | `priors_dominant` when a compound has fewer than 8 clean laps | From prior influence H (investigation 02) | 3.2 | D01 |
| PLAN.md Task 9 | Pit loss = in-lap + out-lap − 2 × median; one SC probability per lap | Lane time minus bypassed track time; SC and VSC by race phase (red flag research only) | 3.3 | D04 |
| PLAN.md Task 10 | SC lap = `sc_lap_factor` × median base (1.35 default); deterministic pass threshold | VSC about 1.4× and SC about 1.6× the fastest lap; pass probability | 3.4 | D05 |
| PLAN.md Task 11, Global Constraints | Legal = two dry compounds, `min_stint_laps`, `max_stops` | Dated rules engine; search limits separate | 3.5 | D06: special event rules hard-coded; minimum stint and maximum stops unchanged |
| PLAN.md Task 12 | Four verdicts | A fifth, "too close to call", proposed | 3.5, 3.6 | D07 |
| PLAN.md Task 6b | Generator: corner limit, power and drag, braking | Also traction limit, friction ellipse and C5.2.8 caps | 7 | D10 |
| docs/LLD.md 3.1 | Explicit forward and backward passes at Δs = 2 m, no traction limit | Heun at Δs = 1 m; traction limit with longitudinal load transfer, friction ellipse, brake balance as a prior | 4.1, 4.5, 5 | D09 |
| PLAN.md Task 6b | Generator: a point mass | Also the axle car of 4.12 as a test world | 4.12, 7 | D10: after version one |
| docs/MATHS_DATA_PIPELINE.md 7.5 | Geometry, including a line averaged from telemetry, exempt from leak checks | Only published static geometry is exempt | 4.7 | D11 |
| PLAN.md Task 8 | `numpy.linalg.solve` of the iid ridge | Estimator matched to the residual model | 3.1 | D01 |
| PLAN.md Task 11 | No tyre-set inventory; legality as "two dry compounds" | Set allocation per weekend format; the per-event mandatory tyre | 3.5 | D06: per-event rules yes, set inventory after version one |
| PLAN.md Task 13 | Replay and holdout MAE | Model competition scored on decision regret, stint-time CRPS and coverage | 3.9 | D08: scores in version one, the competition after it |
| docs/investigations/PROTOCOL.md | Findings bucket "established" | Means Validated (held-out) or higher | Labels | D12 |

## Sources

- OpenF1 documentation, openf1.org, and small API requests (fields confirmed by request on 2026-11-21, investigation 03)
- TUMFTM racetrack-database and laptime-simulation, github.com/TUMFTM
- FIA statement of 20 April 2026 on 2026 energy management, as reported by Motorsport.com and ESPN
- LibreCorsa README and source at commit 70b4bf7, `references/librecorsa-mit/`
- Prize-money estimates: Motorsport.com and Motorsport Week reporting on the Concorde Agreement distribution
- Investigation 01: `docs/investigations/01-project-audit.md`
- Investigation 02: `docs/investigations/02-wear-fuel-separation.md`
- Investigation 03: `docs/investigations/03-data-acquisition.md` (OpenF1 small requests and docs, 2026-11-21; TUMFTM via the GitHub API)
- Investigation 04: `docs/investigations/04-wind-tunnel-case.md`
- Investigation 05: `docs/investigations/05-apex-sampling-bias.md`
- Review of 2026-11-24, checks c1 to c5: `docs/investigations/reviews/2026-11-24/`
- FIA 2026 F1 Regulations, Section C Technical, Issue 17 (28 April 2026), C4.1 and C5.2.3 to C5.2.11: https://api.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_17_-_2026-04-28.pdf
- FIA statement of 20 April 2026, refinements to the 2026 regulations (fia.com), and ESPN's explainer of it
- FIA competition notes, 2026 Pirelli previews (mandatory race tyres per event)
- formula1.com: 2026 pit-stop summaries (Australia, Barcelona, Netherlands, Spain), pit-lane speed limits, the 70 kg fuel target, Pirelli 2026 compounds
- Monaco tyre rule 2025–26: motorsport.com, the-race.com; Qatar set-lap limits 2023 and 2025: McLaren, motorsport.com
- Autosport, fuel load and lap time (worked example)
- Heilmeier et al. 2020, Monte Carlo race simulation, Applied Sciences 10(12):4229
- Cappello and Hoegh, state-space tyre degradation, arXiv 2512.00640
- Kennedy and O'Hagan 2001, JRSS B; Brynjarsdóttir and O'Hagan 2014, Inverse Problems (cited from memory, not reopened for this revision)
- LibreCorsa at `70b4bf7`: `src/lib/sim/f12026-car/F12026CarConfig.ts`, `src/lib/sim/lc26-data.ts`, `docs/physics/`
- Second pass, check c6: `docs/investigations/reviews/2026-11-24/scripts/c6_estimator.py`; source registry: `docs/RESEARCH_REGISTRY.md`
- FIA 2026 F1 Regulations, Section C Technical, Issue 21 (19 October 2026): https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_c_technical_-_iss_21_-_2026-10-19.pdf
- FIA 2026 F1 Regulations, Section B Sporting, Issue 09 (1 October 2026), B1.6.3a, B6.1.2, B6.2.4, B6.3.4, B6.3.6: https://www.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_b_sporting_-_iss_09_-_2026-10-01.pdf
- Santillana, Pitwall, arXiv 2607.06495 (July 2026)
- TUMFTM race-simulation and f1-timing-database READMEs (github.com/TUMFTM)
- Varney, Passmore, Wittmeier and Kuthada 2020, DrivAer experimental data, Fluids 5(4):236
- Turbulence Modeling Resource: https://tmbwg.github.io/turbmodels/
- Third pass, checks c7 to c10 and computer-checked identities P1 to P32: `docs/investigations/reviews/2026-11-25/`
- OpenF1 documentation (openf1.org/docs, read 25 November 2026): `stints.tyre_age_at_start`, laps completed; no tyre-set identifier; `car_data.speed` in km/h, quantisation rule not stated
- Mechanical Engineering Review Part 1 rev. 2 (team review, 24 November 2026), with `review_part1_checks.py`
- FIA 2026 F1 Regulations, Section C Technical, Issue 21 (19 October 2026): C4.5.2, C4.6, C4.7, C5.2.5 and Appendix C1 Part A (Car Mass, Nominal Tyre Mass), as above
- Cappello and Hoegh 2026, A state-space approach to modeling tire degradation in formula 1 racing, Journal of Sports Analytics, DOI 10.1177/22150218261446170 (online 27 April 2026; evaluation not opened)
- Massaro and Limebeer 2021, Minimum-lap-time optimization and simulation, Vehicle System Dynamics
- Lovato and Massaro 2022, A three-dimensional free-trajectory quasi-steady-state optimal-control method for minimum-lap-time of race vehicles, Vehicle System Dynamics 60(5)
- Pacejka, Tire and Vehicle Dynamics (Magic Formula: peak friction linear in normalised load)
- Race fuel limit of 110 kg from 2019: Autosport, Wikipedia (Formula One regulations); typical use 95 to 110 kg: SlashGear

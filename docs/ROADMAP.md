# Parc Fermé Track B: accuracy roadmap after the first complete model

**Starts when:** W6 has closed (the first complete simulated model: World, Lab, strategy, held-out regret). Phases R0 and R7 can start then. The phases that need real data start after W9 (bridge, calibration split, Track A's publication).
**Purpose:** make the model much more accurate and more capable, using data, mathematics, physics and statistics, without breaking the project's invariants.

## Ground rules

These come from CLAUDE.md and the decisions. Each phase below assumes them.

1. **Accuracy has three axes, measured separately.**
   - (A) **Lab against World.** How closely the fast Lab follows the World. Available from W6.
   - (B) **World against reality.** How closely the World follows real races, measured on Track A's publication. Available from W9.
   - (C) **Decision quality.** Regret, calibrated uncertainty and agreement with known calls.
   A gain on one axis is never reported as a gain on another.
2. **The scorecard is frozen before any fit.** Fitting reads only the `calibrate` circuits, and grading reads only the `compare` circuits. `check_disjoint` runs at every fit and every comparison, and `overlap_free` must be 1.0. Once a compare circuit has been used for tuning, it becomes calibration data and a new comparison set is declared (HLD 5.4).
3. **Physics stays in the World.** A structured residual is fixed with a mechanism in `world/` (TypeScript), with a failing test, never with a Python transient model (D26). A statistical residual model may serve only as a diagnostic or as a Lab-only surrogate, fitted on `calibrate` circuits only.
4. **Real data arrives only through Track A's publication.** Static open geometry (a DEM, licensed track data) is the one exception: a person clones it into `data/sources/<name>/<commit>/` under CLAUDE.md's data rules. Era discipline applies throughout:
   - the race layer tunes on 2023 and 2024, validates on 2025, and tests on 2026;
   - the lap and energy layers may fit 2026 cars, but only on 2026 `calibrate` circuits;
   - a prior that crosses an era boundary carries a note.
5. **Effective parameters, honestly labelled.** Public data has no setup, fuel load, tyre temperature or battery state. Every fitted car parameter is therefore an effective one, reported with its identifiability (prior-influence matrix as in D01, profile likelihood), and is `INFERRED` or `MODELLED`, never `MEASURED`.
6. **The unit of evidence is the race (or circuit), never the lap.** Confidence intervals use block bootstrap by race. Forecasts are compared with proper scoring rules (CRPS, log score, Brier). Two models are compared on the same races (a Diebold–Mariano test, or a paired bootstrap of score differences).
7. **Every threshold is declared in advance.** A threshold marked "declared" below is written by a person before the phase's first result (H6 pattern). The suggested values are defaults to start the discussion. A promotion always needs a person (invariant 8).
8. **Every dependency is named in the phase's plan before it is added** (CLAUDE.md working rules). The open-source systems below are candidates, not approvals.

---

## R0: verification, validation baseline and error budget

- **Goal.** Know how wrong the model is, where, and how much of the error is numerical, how much comes from inputs and how much is model form. Calibrating before this is curve-fitting noise.
- **Work.**
  1. *Code verification of the World.* Run timestep convergence on the production car:
     - the 500 Hz outer step against 1 kHz and 2 kHz;
     - the sub-step count;
     - the Lab mesh (Δs 2 m, 1 m, 0.5 m).
     Measure lap time, apex speeds, braking distances, tyre temperatures and energy. Richardson extrapolation and Roache's Grid Convergence Index give the numerical uncertainty `u_num`.
  2. *Input uncertainty.* Use Latin-hypercube sampling of the car-sheet priors through the World. `u_input` is the spread of each output.
  3. *Validation metric.* Follow ASME V&V 20: the comparison error is E = S − D, and the validation uncertainty is u_val = √(u_num² + u_input² + u_D²). Here u_D is the data uncertainty: OpenF1 samples at about 3.7 Hz with whole km/h quantisation, and investigation 05 covers its apex-sampling bias. A model-form error is claimed only where |E| > 2·u_val.
  4. *Scorecard*, per compare circuit, each metric with a block-bootstrap CI:
     - lap, sector and segment speed;
     - braking point, apex speed and top speed;
     - stint degradation slope;
     - pit loss;
     - SC/VSC Brier score;
     - finishing-position CRPS;
     - strategy regret;
     - 90 % interval coverage.
  5. *Error budget.* Run a global sensitivity analysis on the residual: Morris screening, then Sobol first-order and total indices. This ranks which subsystem (geometry, car, tyres, energy, racecraft, race control) explains the gap. Its order sets the order of R1 to R6.
- **Methods and systems.** ASME V&V 20-2009, Roache GCI, Richardson extrapolation, SALib (Morris, Sobol, Latin hypercube), scoringrules or properscoring (CRPS), block bootstrap.
- **Gate (can fail).**
  - The scorecard reproduces bit for bit from its hashes.
  - `u_num` for lap time is below the declared bound (suggested: 0.05 % of lap time).
  - The error budget accounts for a declared share of residual variance (suggested: ≥ 60 %), or names the rest as unexplained.
  If the World is not converged at its production step, the phase fails and the numerics are fixed first.
- **Depends on.** W6, for the World-only and Lab-against-World metrics. W9, for the real-data metrics.

## R1: geometry from measurement

- **Goal.** Remove track geometry as a source of error. Wrong curvature or length contaminates every calibration downstream.
- **Work.**
  1. Fuse the TUMFTM boundaries with the racing lines and position traces in Track A's publication. Per D11, a line built from a session carries that session's cut.
  2. Estimate centreline and racing-line curvature with a Rauch–Tung–Striebel smoother on (x, y, s), or with penalised smoothing splines, and report the curvature uncertainty.
  3. Take elevation from an open DEM (Copernicus GLO-30, or national LiDAR where it is licensed), sample it along the centreline and smooth it. Use banking only where it is `CITED`.
  4. Represent the circuit as a 3D ribbon road: road frame, elevation, banking, and their effect on normal load. Then turn on the 3D free trajectory of W5 and W7, which Part 1 could not run outside RISE.
- **Methods and systems.** Kalman and RTS smoothing, curvature-penalised B-splines (SciPy), ICP map matching. 3D ribbon track models: Lot & Biral 2014, a curvilinear-abscissa lap-time optimisation; Perantoni & Limebeer 2015, a 3D track for F1 optimal control. TUMFTM `global_racetrajectory_optimization`, read only as a formulation reference (LGPL; never vendored).
- **Gate (can fail).** On compare circuits:
  - lap length within the declared tolerance of the official length (suggested: 0.3 %);
  - the RMS difference between geometric curvature and racing-line curvature below the declared bound;
  - the slope of segment-speed residuals against geometry error falls by the declared amount, with a bootstrap CI that excludes zero.
  If the 3D track does not lower the World-against-real residual on hilly circuits, 3D stays off.
- **Depends on.** R0, W4, Track A's location publication, and a DEM cloned by a person.

## R2: car calibration as a Bayesian inverse problem with a World emulator

- **Goal.** A World car version whose effective parameters reproduce real 2026 cars on `calibrate` circuits and carry over to `compare` circuits. The parameters are:
  - power-to-mass against speed;
  - C_DA and C_LA, with their ride-height and aero-mode dependence;
  - grip scaling;
  - brake capacity;
  - ERS behaviour.
- **Work.**
  1. Use qualifying laps as the cleanest calibration data: low fuel, new tyres, full deployment, little traffic. They are data for the lap layer (CLAUDE.md), not qualifying strategy.
  2. Screen the parameters (R0's Morris and Sobol results) and keep the identifiable subset (MATHEMATICAL_MODEL 4.10).
  3. Run a designed set of World experiments: a Latin hypercube, then sequential designs.
  4. Fit an emulator of the World's summaries:
     - for scalar summaries, a multi-output Gaussian process;
     - for whole speed traces, a principal-component GP.
     This is needed because each World run is expensive.
  5. Run history matching with an implausibility measure (I(x) < 3) to rule out impossible parameter regions before any fit.
  6. Run Kennedy–O'Hagan Bayesian calibration with an explicit model-discrepancy term, by MCMC on the emulator. Check R-hat and effective sample size.
  7. Write the posterior as a new candidate configuration hash. A person approves promotion.
- **Methods and systems.** SALib; GPyTorch or scikit-learn GP; emukit; BoTorch (active learning of the design); NumPyro or PyMC with ArviZ; Kennedy & O'Hagan 2001; history matching (Vernon, Goldstein & Bower 2010; Andrianakis et al. 2015).
- **Gate (can fail).** On compare circuits only:
  - lap-time MAE and segment-speed RMSE beat the uncalibrated World by the declared margin;
  - posterior predictive 90 % coverage lies in [85 %, 95 %];
  - R-hat < 1.01;
  - the prior-dominance report shows which parameters the data actually informed.
  If history matching leaves no plausible region, the car model cannot reach reality. That is a valid failure, and it goes to R9 as a missing mechanism.
- **Depends on.** R0, R1, W9, and the 2026 calibration split (H6).

## R3: tyre degradation and thermal response

- **Goal.** Pace evolution over a stint is accurate on held-out stints, and the World's tyre wear and thermal parameters agree with it.
- **Work.**
  1. Fit a hierarchical Bayesian stint model on real stints. The lap time is built from:
     - the driver base;
     - the compound offset (MEDIUM as reference, per D01);
     - f(age), monotone, through I-splines or a GP, so a "cliff" can appear;
     - fuel;
     - track temperature;
     - traffic.
     Residuals are AR(1) with Student-t innovations (D01). The model reports wear and fuel identifiability (investigation 02) and pools across compounds and circuits.
  2. Calibrate the World's tyre wear and thermal parameters to the posterior degradation summaries by simulation-based inference: neural posterior estimation, or ABC-SMC on the R2 emulator.
  3. Add a particle-filter "grip state" for in-race inference at a cut, which feeds W6's strategy search.
  For 2026 cars, fit only on 2026 calibrate circuits. Use 2023 and 2024 degradation only as priors, with an era note.
- **Methods and systems.** PyMC or CmdStanPy, I-splines, GP regression, sbi (neural posterior estimation), pyABC, `particles`, Diebold–Mariano test, CRPS.
- **Gate (can fail).**
  - On held-out stints, rest-of-stint CRPS beats the W6 pace model by the declared margin, and the paired test rejects "no difference".
  - World-replayed stints fall inside the posterior predictive 90 % band for at least the declared share (suggested: 80 %) of compare stints.
  - If wear and fuel are prior-dominated, the gate reports "not identified", not pass.
- **Depends on.** R2 and W9.

## R4: 2026 energy management

- **Goal.** World deployment, harvest and clipping match the observable signature of real 2026 cars, and every Lab energy-OCP gain is confirmed in the World.
- **Work.**
  1. Measure per-segment seconds-per-MJ sensitivities from World perturbation runs, as finite differences with common random numbers, and feed them to `energy_ocp`.
  2. Estimate state of charge with a constrained RTS smoother that respects the 4 MJ window and the per-lap recharge rules. The result is `MODELLED`.
  3. Detect clipping and top-speed plateaus with change-point methods.
  4. Use inverse optimal control (minimising the KKT residual, Keshavarz et al. 2011) to find the objective weights under which the OCP reproduces the inferred real deployment.
  5. Compare rule-based, OCP and, only after this phase's contracts hold, learned policies on the same car (HLD 14).
- **Methods and systems.** CasADi and IPOPT (already in the repo), constrained Kalman and RTS smoothing, ruptures or Bayesian online change-point detection, KKT-residual inverse optimal control.
- **Gate (can fail).**
  - On compare circuits, the error in clipping-onset distance and top speed is within the declared bound.
  - The OCP schedule beats the rule-based policy in the World by more than 2·u_val, or the phase reports "no detectable benefit".
  - There are zero rule violations at any step.
- **Depends on.** R2. Real 2026 inferred deployment from Track A, whose version one has no 2026 energy (D39). Without it, R4 runs on axis A only.

## R5: racecraft, traffic and dirty air

- **Goal.** Overtakes, following gaps, lap-1 position changes and traffic losses have realistic distributions.
- **Work.**
  1. From real intervals and lap times, fit:
     - time loss in dirty air against the gap (a GAM);
     - a pass hazard with pace delta, tyre-age delta, Overtake-mode eligibility and circuit as covariates (Cox, or piecewise exponential; the D05 logistic model is the baseline);
     - the distribution of lap-1 position changes.
  2. Calibrate the World's AI racecraft parameters as a **population distribution** by simulation-based inference against those summaries. Never tie a parameter to a real driver (invariant 11).
- **Methods and systems.** lifelines, pyGAM or statsmodels, hierarchical logistic regression, sbi or pyABC, Wasserstein and energy distances.
- **Gate (can fail).**
  - On held-out races, the distributions of passes per race and position changes beat the D05 fixed-rule fallback on log score or CRPS.
  - The slope of the pass-probability calibration lies in [0.8, 1.2].
  - A test proves that no parameter is keyed to a real driver.
- **Depends on.** R0, W3's racecraft hooks, and W9.

## R6: race control as a stochastic process (SC, VSC, incidents)

- **Goal.** Calibrated probabilities for when a neutralisation starts and how long it lasts.
- **Work.**
  1. A hierarchical piecewise-exponential hazard over D04's race phases, pooled by venue type (beta-binomial or gamma-Poisson), with a higher lap-1 hazard.
  2. Durations from a discrete-time survival model.
  3. World incident processes tuned to reproduce the posterior rates. The World stays authoritative for the mechanics.
  4. Model selection by PSIS-LOO.
- **Methods and systems.** PyMC or Stan, ArviZ (LOO), reliability diagrams, Brier skill score, PIT histograms.
- **Gate (can fail).**
  - On the 2025 validation races, the Brier skill score against venue-type climatology is above 0, with a CI that excludes 0.
  - Reliability lies inside its bands.
  - The duration PIT is uniform (a KS test does not reject).
- **Depends on.** W9 (Track A's race-control publication). It is independent of R2 to R5 and can run alongside them.

## R7: multi-fidelity strategy search

- **Goal.** The Lab ranks strategies as the World does, using far fewer World runs, and it knows where it cannot be trusted.
- **Work.**
  1. An autoregressive multi-fidelity GP (co-kriging) over Lab-surrogate and World outcomes.
  2. Control variates: the World estimate, corrected by the Lab under common random numbers.
  3. Ranking-and-selection for finalists (OCBA; the Kim–Nelson procedure), with a guaranteed probability of correct selection.
  4. Bayesian optimisation of continuous decisions, such as stop windows and deployment, with multi-fidelity knowledge gradient.
  5. A validity-envelope classifier, using conformal risk control, that flags where the Lab disagrees with the World.
- **Methods and systems.** BoTorch, emukit (multi-fidelity), OCBA, the KN procedure; Kennedy & O'Hagan 2000 (multi-fidelity); MAPIE.
- **Gate (can fail).** On held-out World seeds and circuits:
  - Kendall's τ between Lab and World rankings is at least the declared value;
  - the probability of correct selection is at least 0.9 within the declared indifference zone;
  - the same regret is reached with at least the declared fraction fewer World runs than W6's top-K replay.
- **Depends on.** W6 only. It is World-internal, so it can start before W9.

## R8: uncertainty, robustness and decision quality

- **Goal.** Each recommendation carries calibrated uncertainty and robustness, and each verdict (D07) is calibrated.
- **Work.**
  1. Propagate posterior draws from R2 to R6 (epistemic uncertainty) together with race scenarios (aleatoric) through nested Monte Carlo with common random numbers.
  2. Add robust objectives: CVaR and minimax regret.
  3. Use the expected value of partial perfect information (EVPPI) to rank which parameter's uncertainty matters most to the decision. This ranking also decides which data to ask Track A for next.
  4. Use split conformal prediction by race for lap, stint and position intervals.
- **Methods and systems.** NumPy vectorised Monte Carlo (already in the Lab), MAPIE, CVaR, EVPPI estimators (Strong & Oakley GAM-based).
- **Gate (can fail).**
  - On held-out races, the coverage of 90 % intervals lies in [87 %, 93 %].
  - Agreement with the person-written `known_calls.yaml` is at least the declared rate.
  - Regret against hindsight on the validation races is no worse than W6's baseline.
- **Depends on.** R2 to R7.

## R9: the missing-mechanism loop (physics upgrades backed by evidence)

- **Goal.** Turn structured residuals into better World physics, rather than statistical patches.
- **Work.**
  1. Attribute residuals by segment and condition, using W9's investigation and R0's budget.
  2. Pre-register a hypothesis for each residual signature. Candidates include:
     - coupling between tyre temperature and degradation;
     - ride-height and aero-mode sensitivity;
     - the dirty-air wake;
     - brake fade;
     - track evolution and rubbering-in;
     - wind.
  3. Turn each signature into a failing test in `world/`.
  4. Add the minimal mechanism (for example a combined-slip tyre in the Pacejka MF 6.x style with thermal scaling, or a wake model from the literature).
  5. Recalibrate through R2 and R3, and choose between models by out-of-sample score on compare circuits.
  6. Use aero ratios from the generic F1 OpenFOAM case in `references/wind-tunnel/` only as L/D priors (investigation 04), never as real-car data.
- **Methods and systems.** OpenFOAM (simpleFoam), Pacejka MF 6.x combined-slip formulations, PSIS-LOO or emulator-based cross-validation.
- **Gate (can fail).** Each mechanism must:
  - shrink its pre-registered residual signature on compare circuits by the declared amount;
  - not worsen any other scorecard metric beyond its CI;
  - keep `npm run verify` green.
  Otherwise it is reverted and the finding is kept.
- **Depends on.** R0 to R3 at least.

## R10: updating through the season, and governance

- **Goal.** The model improves as 2026 races are published, without leakage or overfitting.
- **Work.**
  1. Sequential Bayesian updating: each race's posterior becomes the next race's prior, on calibrate circuits only.
  2. Champion and challenger car versions, scored on frozen compare circuits.
  3. A new comparison set whenever a compare circuit is used up.
  4. Drift detection on residuals (CUSUM or Page–Hinkley).
  5. A model registry (MLflow or similar) only once several promoted versions need lifecycle management (HLD 8.2).
- **Gate (can fail).**
  - Each new publication triggers a reproducible re-score within the declared time.
  - The prequential (one race ahead) log score over the season improves, or stays within its CI.
  - `overlap_free` = 1.0 throughout.
  - No promotion happens without a person.
- **Depends on.** R2 onward, and Track A's continuing publication.

---

## Order and dependencies, one line each

| Phase | Starts after | Axis |
|---|---|---|
| R0 Verification, validation and error budget | W6 (World part); W9 (real part) | A, B |
| R7 Multi-fidelity search | W6 | A, C |
| R1 Geometry | R0, W9 | B |
| R2 Car calibration (emulator, history matching, Kennedy–O'Hagan) | R0, R1 | B |
| R3 Tyres (hierarchical model and simulation-based inference) | R2 | B |
| R4 Energy (sensitivities, SoC smoother, inverse optimal control) | R2; Track A 2026 energy | A, B |
| R5 Racecraft (hazard models, population SBI) | R0, W9 | B |
| R6 Race control (hierarchical hazards) | W9 | B, C |
| R8 Uncertainty and decisions (EVPPI, conformal, CVaR) | R2 to R7 | C |
| R9 Missing-mechanism loop | R0 to R3 | B |
| R10 Season updating and governance | R2 onward | B, C |

The order of R1 to R6 is a default. R0's error budget re-orders them by the share of residual each subsystem explains.

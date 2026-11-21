# Parc Fermé: physics and mathematics

The single reference for the maths behind the project: what each model says, what the data can and cannot tell us, and how each claim will be tested. Code implements this document; if the two disagree, the disagreement is a bug in one of them and is resolved here first.

Investigations (`docs/investigations/`) feed this file. Each section cites the investigation that established it. When an investigation changes a finding, update the section and its status rather than appending a contradiction.

## How to read the status labels

| Label | Meaning |
|---|---|
| **Derived** | Follows mathematically from the stated model and assumptions. Not yet tested on data. |
| **Checked (toy)** | Derived, then confirmed by a numerical check on made-up data. Says the maths is right, not that the model fits real cars. |
| **Established** | Confirmed on real data with a test that could have failed. Nothing in this file has this label yet. |
| **Hypothesis** | Plausible, not yet derived or tested. |
| **Default** | A starting value chosen by hand, meant to be replaced by fitting or tuning. |
| **Open** | A question we know we have not answered. |

Notation follows investigation 01. All times in seconds, distances in metres, speeds in m/s unless stated.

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
t_i = b_d + o_c + k_c·a_i + q_c·a_i² + f·r_i + ε_i,     ε_i ~ N(0, σ²)
```

| Symbol | Meaning | Unit |
|---|---|---|
| b_d | driver base (car, driver and track state together) | s |
| o_c | compound offset | s |
| k_c, q_c | linear and quadratic tyre wear | s/lap, s/lap² |
| a_i | tyre age | laps |
| f | fuel effect per lap of fuel remaining | s/lap |
| r_i | laps remaining, T − lap_i | laps |
| σ | residual noise | s |

Fit: ridge least squares toward priors, `β = (XᵀX + Λ)⁻¹(Xᵀy + Λβ₀)`, with Λ on tyre and fuel terms and zero on driver bases. Clean lap: race session, green flag, dry, not an in-lap or out-lap, not lap 1, within 107 % of the driver's median.

### 3.2 Tyre wear and fuel cannot be separated within a stint (investigations 01, 02)

**Derived, checked (toy).** Within a stint starting at lap s, a = lap − s and r = T − lap, so a + r = T − s is constant. Then

```
k·a + f·r = (k − f)·a + f·(T − s)
```

The second term is absorbed by the driver base. **One stint identifies only k − f.** The split comes from:

1. **A pit stop.** Age resets to zero while laps remaining carries on, so the level jump at the stop is k × (age at the stop). This needs the compound offset to be pinned down too, which needs variation across the field in stop laps, ages and compounds.
2. **The prior,** when no stops have happened.

Toy check: with one stint, shifting the fuel prior moved the fitted wear rate by exactly the same amount. With no stops in the field, 4 of 13 parameters were undetermined.

**Why it matters for strategy:** fuel burns the same under every strategy, so it mostly cancels when comparing options; tyre wear sets the pit window. A wrong fuel prior becomes a wrong wear rate and a wrong pit window, exactly in the early-race cuts where pit questions are asked.

**How fast it separates (investigation 02, checked (toy)).** Measure prior control by the prior-influence matrix H = (XᵀX + Λ)⁻¹Λ = ∂β̂/∂β₀, with Λ_jj = σ²/τ_j² and τ_j the prior standard deviation in physical units. Before any stop, the closed form is ∂k̂_c/∂f₀ = τ_k²/(n·τ_f² + τ_k²): 1/3 for two compounds with equal priors. In a toy 20-car, 57-lap race, it fell from 0.33 to 0.02 by the third stop (σ = 0.15 s), or to 0.07 (σ = 0.30 s). **Separation arrives with the first few stops, not slowly.**

**The bigger pre-stop gap is the compound offset (investigation 02).** Until a driver has run two compounds, o_H − o_M is confounded with driver bases: prior share 1.000. The one-stop optimum is s* = (k₂T + Δo)/(k₁ + k₂), so each second of offset error moves the window by 1/(k₁ + k₂) laps: about 12 laps per second at k₁ + k₂ = 0.08 s/lap. A uniform fuel-split error δ barely moves the stop *lap* (∂s*/∂δ = (T − 2s*)/(k₁ + k₂)), but it does move the stop *count*: the one-stop against two-stop gap shifts by (δ/2)(ΣL² − ΣL'²), 2.7 to 5.4 s over 57 laps for δ = 0.01 to 0.02 s/lap.

**Fitted f is fuel minus track evolution.** Rubbering-in linear in lap number is exactly collinear with f·r. Both terms are the same under every strategy, so this does not bias comparisons. It does mean the fuel prior must describe the combination, not fuel alone.

**Practice laps (investigation 02, checked (toy)).** A practice run gives t = [b_d + δ_session + f·r₀] + o_c + (k − f)·j, with r₀ unknown. Pooling with r = T − session lap biased even a full-race noise-free fit (k_M −0.0076 s/lap). One intercept per practice stint was exact and adds information on k − f only.

**Notes for the product** (information for a person to decide on; the maths system changes nothing in the product; investigation 02 H):

1. `priors_dominant` from prior influence (diagonal of H and H[k_c, f] > 0.5), not a clean-lap count.
2. An identified/unidentified flag for compound-offset differences.
3. `Priors.strength` replaced by a prior sd per parameter in physical units. One shared number leaves q_c (s/lap²) effectively unregularised.
4. Practice stints get their own intercepts, or are excluded.

### 3.3 Pit loss and safety cars

Pit loss: for each stop, in-lap + out-lap − 2 × the driver's median clean lap; median over the race, else the same venue in earlier races, else a **default** of 22 s. Under a safety car, scaled by a **default** ratio of 0.55.

Safety car rate (beta-binomial style shrinkage): with *n* starts over *L* racing laps at this venue,

```
p_per_lap = (n + n₀) / (L + L₀),    defaults n₀ = 1, L₀ = 40
```

Duration: mean of observed periods, else a **default** of 4 laps.

### 3.4 Race engine

Per lap, vectorised over Monte Carlo runs:

1. Safety car on or off: sampled, fixed to real windows (hindsight), or none.
2. Lap time: green, the section 3.1 model plus noise; safety car, 1.35 × the median base (**default**).
3. A stop adds pit loss and resets age.
4. Traffic: a car that would close within `min_gap` (0.5 s, **default**) of the car ahead passes only if its lap was faster by `overtake_delta` (0.8 s, **default**) or the car ahead stopped; otherwise it is held at the gap.
5. End of a safety car: the field closes to `sc_gap` (0.4 s, **default**) between cars.

`overtake_delta` and `min_gap` are tuned on 2023 and 2024 only (era discipline: 2025 validates, 2026 tests).

### 3.5 Strategies, values and verdicts

Legal strategy: at least two dry compounds over the race, stints of at least 5 laps except the last, at most 3 stops.

For each action at a cut (pit now for compound c, or stay out), the best continuation's expected points E[P], expected position and chance of points are estimated by Monte Carlo. Two modes:

- **ex ante:** parameters at the cut, rivals on their isolated optimum, safety cars sampled.
- **ex post:** hindsight parameters, rivals' real strategies, real safety car windows.

Regret in a mode: best action's value minus the actual action's value (points, and positions). Each mode is "poor" when regret exceeds a threshold (1 point or 1 position, **default**; see 3.6). The four verdicts:

| | Fine in hindsight | Costly in hindsight |
|---|---|---|
| Sound at the time | good call | unlucky |
| Poor at the time | lucky | mistake |

### 3.6 Uncertainty in race outputs

**Derived.** With *N* runs, the Monte Carlo standard error of E[P] is s/√N, where s is the run-to-run standard deviation of points. Two options whose difference is within about 2 standard errors are reported as **not distinguishable**, not ranked. Comparisons between options use the same random draws (common random numbers), so their difference has far lower variance than either value.

**Open:** parameter uncertainty (section 3.1 posterior) should also be propagated, by resampling parameters per run; Monte Carlo noise alone understates the spread.

**Open:** the verdict threshold. A principled basis is error cost (section 6.3), reported at several thresholds rather than one.

### 3.7 Validation of the race layer

- Replay: real strategies and real safety cars, compare simulated and real finishing order and race time (position MAE, Spearman).
- Holdout: fit at a cut, predict later clean laps.
- Leak test: scrambling everything after the cut leaves the output unchanged.
- Synthetic races generated by code independent of the engine, with planted decisions of known quality.
- Known calls: decisions race reports widely called right or wrong, written down before the system sees them.

### 3.8 What a strategy decision depends on (investigation 02, derived)

With linear wear, n stops in equal stints cost k·T²/(2(n+1)) of wear plus n·L_pit, so

```
n* + 1 = T · √( k / (2·L_pit) )
```

The number of stops grows with the square root of wear and falls with the square root of pit loss. Under a safety car L_pit is multiplied by 0.55 (default, 3.3), so the optimum stint count rises by 1/√0.55 = 1.35. That is the arithmetic behind "box under the safety car". The cost of stopping Δs laps away from the one-stop optimum is (k₁ + k₂)·Δs²/2: flat near the optimum, which is why close options must be reported as not distinguishable (3.6).

---

## 4. The vehicle layer (research track)

A reduced car: a point on a known line, with effective power, drag, grip, downforce and braking. Parameters are **effective**: what the car does on average, not component specifications.

### 4.1 Longitudinal dynamics and what a speed trace identifies

```
m·dv/dt = P(s)/v − ½·ρ·C_D·A·v² − C_rr·m·g − m·g·sin θ
```

Dividing by m:

```
a_x = (P/m)/v − (ρ/2)(C_D·A/m)·v² − C_rr·g − g·sin θ
```

**Derived.** Every parameter appears divided by m. A speed trace identifies **P/m** and **C_D·A/m**, never P, C_D·A and m separately. Fit mass-normalised parameters. Mass enters only as an external constraint (the regulation minimum), labelled as such, and it is a lower bound, not the operating mass (fuel and ballast add to it).

Confounders: gradient θ (from track elevation), wind (unobserved), slipstream (exclude laps with a car close ahead), rolling resistance (small, nearly collinear with the constant term).

### 4.2 Two drag states (2026 active aerodynamics)

2026 cars switch between a cornering mode and a straight-line mode, so C_D·A/m takes two values. **Derived:** a single-drag fit averages them and biases both drag and power. **Answered (investigation 03):** the mode is not observed. In a 2026 sample, `car_data.drs` is null in every row and no other channel exists. Infer the mode from position on the lap, and carry misclassification as uncertainty. For 2023 to 2025 the `drs` field does exist, so straights with DRS closed give the cornering-configuration drag (used in 4.11).

### 4.3 Power along the lap and energy deployment

In 2026 total power is engine plus electrical deployment under an energy budget, and deployment varies along the lap, so P is not a function of speed. Fit **effective power per straight**.

Rule changes from the Miami GP (1 May 2026, FIA statement of 20 April 2026): peak super-clip power 250 kW to 350 kW; qualifying recharge limit 8 MJ to 7 MJ. These are configuration with a source, never constants in code.

**Clipping signature (hypothesis to test):** full throttle, no braking, and speed falling for at least a set duration after a peak on a straight, beyond what drag at that speed explains. False-positive mechanisms: drag itself, gradient, the end of a slipstream, a lift the throttle trace misses at 3.7 Hz. Always labelled inferred.

### 4.4 Cornering: separating grip from downforce

At the grip limit, with κ the path curvature:

```
v²·κ = μ·(g + (ρ/2)(C_L·A/m)·v²)  =  μ·g  +  μ·(ρ/2)(C_L·A/m) · v²
```

**Derived.** Plot each corner's peak lateral acceleration against v². It is a straight line: **intercept μ·g** (mechanical grip), **slope μ·(ρ/2)(C_L·A/m)** (downforce effect). The two separate only if the circuit has both slow and fast corners; with corners at similar speeds the line is undetermined. Grip μ depends on surface and temperature, so expect it to change between circuits.

Error sources: apex sampling bias (4.6), curvature error (4.7), combined braking and turning, banking and elevation, tyre load sensitivity (μ falls with load), which bends the line.

**Flat-out corners must be excluded (investigation 05, derived and checked (toy)).** If 1/R ≤ μ·(ρ/2)(C_L·A/m), downforce alone holds the car, so there is no grip-limited speed and a_y sits below the line. Including two such corners in a toy fit with *exact* speeds gave μ̂ = 1.87 for a true 1.6. Select corners by throttle below 100 % or brake applied near the apex.

### 4.5 Braking

```
a_b(v) = μ_x·(g + (ρ/2)(C_L·A/m)·v²) + (ρ/2)(C_D·A/m)·v²
```

Deceleration rises with speed because downforce and drag rise with v². At 3.7 Hz with a binary brake signal, braking-zone length and average deceleration are measurable; exact braking points are not. Braking estimates of μ and C_L·A/m should agree with cornering ones: a consistency check, not new freedom.

### 4.6 Sampling at about 3.7 Hz

Sample interval Δt ≈ 0.27 s, so distance between samples is v·Δt: about 22 m at 80 m/s, about 7 m at 25 m/s.

The sampling is also **irregular**: median gap 0.240 s, 90th percentile 0.400 s, maximum 0.88 s, and speed comes in whole km/h, ±0.14 m/s (investigation 03).

**Derived.** The recorded minimum always overstates the true one. How much depends on the shape of the apex:

- **Smooth minimum,** v(t) ≈ v_min + ½·v̈·t²: mean bias v̈·Δt²/24, at most v̈·Δt²/8. Second order in Δt.
- **Cusp minimum** (braking at a_b straight into accelerating at a_a; investigation 05): mean bias (Δt/2)·a_a·a_b/(a_a + a_b), at most twice that. **First order in Δt.** Checked numerically to within 0.05 %.

Real apexes lie between the two shapes, so the cusp value is an upper bound. Because a_y = v²κ, a relative speed error δ gives about 2δ relative error in lateral acceleration.

**Revised by investigation 05 (checked (toy), illustrative parameters).** This section previously said the bias is largest in fast corners and inflates the downforce slope. In a toy using the real OpenF1 gap pattern, the bias was negligible on constant-radius arcs. On point-apex corners it was 0.25 to 0.99 m/s in the mean, up to 2.2 m/s at the 95th percentile, and 3 to 4.4 % in a_y. It was largest in **medium** corners (R 40 to 90 m) and small in the fastest grip-limited one. The cornering line came out with **μ overstated by 4.3 % and the downforce slope understated by 5.3 %**, several times its bootstrap spread. The sign of the slope bias depends on how corner sharpness varies with speed on a circuit, so it is not general. Remedy: fit a braking and an acceleration branch to all samples around the apex instead of taking the minimum sample. Validate by downsampling LibreCorsa high-rate traces to the real gap pattern.

Differentiating speed to get acceleration amplifies noise; use a smoothing or model-based estimate and propagate its error.

### 4.7 Track geometry and curvature

Curvature from discrete points is sensitive to smoothing and spacing. TUMFTM's centreline is smoothed and may not sit mid-track, and cars do not drive the centreline: use the optimised racing line, and carry curvature error as uncertainty on μ. Car positions are projected onto track distance s. Checks: the track closes, and its length matches the official lap length.

TUMFTM covers 16 of the 26 venues raced from 2023 to 2026 and has not changed since September 2021 (investigation 03). OpenF1 location, in decimetres at about 3.7 Hz, is available everywhere. **Hypothesis:** location averaged over many clean laps from many cars gives a driven line good enough for curvature at every venue. It would also check TUMFTM's lengths. **Open:** the curvature error of that average, and its effect on μ.

### 4.8 Lap selection

Qualifying laps are the best identification data: low fuel, full effort, little tyre saving. Exclude: laps with a car close ahead (slipstream, dirty air, from intervals), yellow flags, out-laps and in-laps, wet laps. Race laps mix fuel load, tyre saving and lift-and-coast; driver differences remain and are reduced by fitting both team-mates' best laps.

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
| P/m per straight | estimable | acceleration on straights |
| C_D·A/m, per mode | estimable if mode known | top-speed and acceleration shape |
| μ (mechanical grip) | estimable per circuit | intercept of the cornering line |
| C_L·A/m | estimable if corner speeds vary | slope of the cornering line |
| Mass | externally constrained | regulation minimum; lower bound only |
| P, C_D·A, C_L·A in absolute units | not identifiable alone | need mass |
| Tyre wear k, fuel effect f | k − f per stint; separate only after stops | section 3.2 |
| Battery state, deployment map | inferable at best | only through speed on straights |
| Suspension, tyre slip curves, setup | unidentifiable | not in the data |
| L/D = C_L·A / C_D·A | estimable (2023 to 2025) | ratio of fitted terms, mass cancels (4.11) |

### 4.11 Lift-to-drag: the one link to a wind tunnel (investigation 04)

Mass cancels from the ratio of the cornering slope to the straight-line drag:

```
L/D = (c₁ / κ_D) · (g / c₀)     where  c₀ = μg,  c₁ = μ(ρ/2)C_L·A/m,  κ_D = (ρ/2)C_D·A/m
```

**Derived.** The telemetry therefore predicts a dimensionless number that an aerodynamic computation can contradict. That makes it a falsification test of the reduced model's assumption that one μ multiplies both mechanical and aerodynamic load. It is valid for 2023 to 2025 with DRS-closed straights only. In 2026, straight-line drag is the low-drag mode, not the cornering mode. It inherits the sampling bias of c₁ (4.6: −5 % in the toy).

The Inductiva wind-tunnel case (`references/wind-tunnel`) is steady RANS (k-ω SST, wall functions, one surface layer), with moving ground and **static wheels**. Its defaults are **10 m/s and 50 iterations with no convergence check**. It rescales the generic mesh by 0.839 to fit its tunnel, with surface cells of about 6 cm at its default resolution. Re is about 3 × 10⁶ against about 3 × 10⁷ when racing. Its L/D = −C_L/C_D does not depend on reference area or scale. **As it stands it supports nothing quantitative.** With iteration and grid convergence at resolutions 3 to 5, it could give an order-of-magnitude band on L/D for a generic open-wheel shape, never a parameter for any team's car. The static `assets/openfoam_input` case contains the tutorial **motorbike**, not the car. Not run; recommended only once telemetry L/D exists, and then on the college cluster.

---

## 5. The lap layer (quasi-steady-state solver)

Distance s is the independent variable, along the racing line, in steps Δs.

1. **Cornering limit:** at each point, the highest v satisfying v²κ ≤ μ(g + (ρ/2)(C_L·A/m)v²), so v_max = √(μg / (κ − μ(ρ/2)(C_L·A/m))) where κ exceeds the aero term, else unlimited.
2. **Forward pass** (acceleration): v_{i+1}² = v_i² + 2·a_x(v_i)·Δs, capped by the limit.
3. **Backward pass** (braking): from the end, v_i² = v_{i+1}² + 2·a_b(v_{i+1})·Δs, capped likewise.
4. **Speed profile:** the minimum of the three envelopes at each point.
5. **Time:** Δt_i = 2Δs / (v_i + v_{i+1}); lap time T = Σ Δt_i; sector times from sector boundaries.

**Requirement:** the solver uses exactly the equations of the estimator (section 4), so the forward and inverse models cannot disagree. Discretisation error is checked by halving Δs.

What quasi-steady-state assumes away: transient dynamics, combined slip beyond the simple limit, driver error. Expected to matter most in fast direction changes. **Open:** size of that error.

### 5.1 What-if experiments

Lap-time sensitivity to each parameter, ∂T/∂θ, by finite differences or analytically per segment. Corner-limited segments respond to grip and downforce, power-limited segments to power and drag, and the switch points make the response nonlinear. A what-if outside the range of fitted parameters is labelled **extrapolated**. Uncertainty comes from propagating the parameter covariance. A question about absolute mass ("10 kg lighter") needs the external mass constraint and is labelled accordingly.

---

## 6. Connecting the layers

### 6.1 Vehicle and lap layers to the race layer

The race layer receives two numbers from the lap layer, never its internals:

1. **Clean-air pace per team per circuit,** as a prior or offset on the driver base b_d. **Open:** combine as a prior, an offset, or a replacement, decided by which predicts held-out laps better.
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
| Cross-circuit | P/m and drag per mode stay stable; μ refitted per circuit | OpenF1 across circuits |
| Real replay and known calls | Race layer against what happened and against consensus | OpenF1 and race reports |

A model is not validated by reproducing the data it was fitted on. A wrong set of physical parameters that gives the right lap time is a failed identification, and the reports must show it.

---

## 8. Open questions, in order

Answered since the first version, on toy data or by request; none is established on real races:

- How quickly wear and fuel separate, and what a pre-stop recommendation can carry: the first few stops; offsets are the bigger pre-stop gap (investigation 02).
- How to treat practice laps: one intercept per practice stint, never pooled with race laps remaining (02).
- Whether OpenF1 exposes active-aero mode or energy: no (03).
- Size of the apex sampling bias: up to about 1 m/s mean and 2.2 m/s at the 95th percentile on point apexes, μ +4 %, downforce slope −5 % in a toy (05).

Still open:

1. Check investigation 02 on real 2023 and 2024 races: prior influence by cut lap, and offset identifiability (needs the snapshot).
2. Curvature from OpenF1 location averaged over many laps, against TUMFTM, and its error on μ (next investigation).
3. Apex bias on LibreCorsa high-rate traces downsampled to the real gap pattern.
4. How the lap layer's pace should combine with the race layer's driver base.
5. Verdict threshold from error cost.
6. Smallest car change distinguishable in points.
7. Propagating parameter uncertainty (H and the posterior in 3.2) into race outputs (3.6).
8. Size of the quasi-steady-state transient error (5).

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
| 1 | a + r = T − s within a stint ⇒ only k − f is seen | tyre wear ↔ fuel | 3.2 |
| 2 | f̂ = f_fuel − e_track, and f_fuel = (∂t/∂m)·ṁ | fuel ↔ track evolution ↔ mass | 3.2, 01 |
| 3 | H = (XᵀX + Λ)⁻¹Λ = ∂β̂/∂β₀ | every parameter ↔ its prior | 3.2 |
| 4 | s* = (k₂T + Δo)/(k₁ + k₂) | wear, offsets ↔ stop lap | 3.2, 3.8 |
| 5 | n* + 1 = T·√(k/(2L_pit)); safety car ⇒ ×1.35 | wear, pit loss, safety car ↔ stop count | 3.8 |
| 6 | cost = (k₁ + k₂)·Δs²/2; MC error = s/√N | flat optimum ↔ "not distinguishable" | 3.6, 3.8 |
| 7 | every force term divided by m | speed trace ↔ P/m, C_D·A/m only | 4.1 |
| 8 | v_max³ ≈ (P/m)/κ_D | power ↔ drag ↔ top speed | 01 C2 |
| 9 | a_y = μg + μκ_L·v² | grip ↔ downforce ↔ corner speed | 4.4 |
| 10 | a_b(v) = μ(g + κ_L v²) + κ_D v² | braking re-uses μ, κ_L, κ_D: a consistency check | 4.5 |
| 11 | L/D = (c₁/κ_D)(g/c₀) | telemetry ↔ wind tunnel, mass-free | 4.11 |
| 12 | sampling bias ≤ (Δt/2)·a_a·a_b/(a_a + a_b) | sensor rate ↔ μ, κ_L ↔ L/D | 4.6 |
| 13 | ∂T_lap/∂θ = −∫ v⁻² ∂v/∂θ ds | car parameter ↔ lap time; slow sections weigh most | 5 |
| 14 | clean-air pace → b_d; car change → Δb_d | vehicle layer ↔ race layer, through two numbers only | 6.1 |
| 15 | points → championship position → money | race outcome ↔ value ↔ verdict threshold | 6.3, 3.5 |

### 9.2 The patterns that repeat

1. **Data sees combinations, not parts.** k − f, b_d + o_c, P/m, C_D·A/m and L/D are what the data identifies. The split into parts always comes from somewhere else: a prior, a regulation, or a second experiment. The first question for any new quantity is *which combination does the data see?*
2. **Identification comes from things that change while others do not.** A stop resets age but not laps remaining. A compound change separates tyre from car. Slow and fast corners separate grip from downforce. DRS open and closed separates two drag states. A rule change separates eras. Without such a contrast, the prior is the answer, and the brief must say so.
3. **Errors near an optimum are quadratic; rankings are not.** Being a lap or two off the best stop costs little time ((k₁ + k₂)Δs²/2), but the same input error can flip which option ranks first. Hence "not distinguishable" (3.6) instead of a forced ranking. Square roots recur for the same reason: n* ∝ √(k/L_pit), Monte Carlo error ∝ 1/√N.
4. **Selection biases one way.** The minimum of samples overstates the minimum speed. Clean-lap filters keep the laps that went well. Including flat-out corners pulls grip up. When the selection rule picks extremes, the bias has a sign, and it must be modelled, not averaged away.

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

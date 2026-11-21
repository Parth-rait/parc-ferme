# 01: Project audit, and where vehicle and lap-time identification would sit

Investigation date: 2026-11-21. Machine-readable record: `01-project-audit.json`.

## How the request was read

"A vehicle and lap-time identification engine" is not defined anywhere in the project documents. This investigation reads it as two separate things, because the project already has a plan for one of them and not the other:

- **Lap-time identification:** taking observed lap times apart into a driver base, a compound offset, tyre wear and fuel effect. `PLAN.md` Task 8 already defines this.
- **Vehicle identification:** estimating physical quantities of the car below the lap level, such as power-to-mass, drag-to-mass and grip with downforce, from speed and position telemetry. No task defines this. The nearest items are two roadmap modules, Energy and Lap and aero simulation (`PLAN.md:1390`, `PLAN.md:1394`).

If something else was meant, sections C, E and J change. Sections B, D and H, the audit itself, do not.

---

## A. Investigation identification

| Field | Value |
|---|---|
| Feature | Project audit; placement of a vehicle and lap-time identification engine |
| Objective | State what the four governing documents define, what exists on disk, and where identification would sit without duplicating the planned ingest (Task 6) or race simulator (Tasks 10 to 12) |
| Target path | None. The component is proposed. Candidate path discussed in J: `parc/f1/model/vehicle.py` |
| Document | `docs/investigations/INDEX.md` |
| Parent investigations | None. This is the first one. |
| Status | partial. The audit is complete. The identification analysis is derived and checked numerically on toy designs; nothing about real cars has been measured. |

## B. Conceptual understanding

### What the documents define

| Document | Defines | Status on disk |
|---|---|---|
| `CLAUDE.md` | 12 invariants, layout, commands, data and honesty rules | present |
| `docs/SPEC.md` | Product intent: dry-race pit and tyre strategy, four-way decision reviews, self-reported trust, person makes the call. Non-goals include aerodynamic simulation and energy management. | present |
| `docs/AGENTS.md` | Four agents (principal, engineer, prediction, strategist), their tools, four playbooks, future agents per module | present |
| `PLAN.md` | 23 tasks in 7 phases with exact signatures and tests; roadmap of 10 later modules | present, nothing implemented |
| `BUILD_PROMPT.md` | How a coding agent should execute the plan: roles, loop, phase gates, human inputs H1 to H5 | present |
| `.claude/skills/investigate`, `.claude/commands/investigate.md`, `docs/investigations/PROTOCOL.md` | This investigation protocol | present |
| `references/` | Three reference simulators, read-only, git-ignored | present |

**What is built:** nothing. No `parc/`, `tests/`, `config/`, `scripts/`, `web/`, `pyproject.toml` or `Makefile` exist. The folder is **not a git repository**, though `CLAUDE.md` asks for a commit per task. `docs/DECISIONS.md` does not exist yet; Task 6 and the reference-borrowing rule both expect it. `numpy` is not installed in the system Python; the checks below ran through `uv run --no-project --with numpy`.

### The planned architecture in one paragraph

`parc/core` (figures with provenance, number guard, cut-enforcing snapshot store, model client, playbook runner) knows nothing about F1. `parc/f1` ingests OpenF1 into hashed gold tables (Task 6). It fits a **lap-level** model per cut (Task 8: `lap_time = base[d] + offset[c] + deg_lin[c]·age + deg_quad[c]·age² + fuel·laps_remaining`), estimates pit loss and safety-car rate (Task 9), runs a vectorised Monte Carlo lap loop with traffic and safety cars (Task 10), enumerates legal strategies (Task 11), and scores actions ex ante and ex post (Task 12). Replay and holdout accuracy are measured in Task 13. Agents only select and explain. The plan never goes below one lap: no speed traces, no sectors, no car physics.

### Why identification matters, and where it does not

The simulator turns parameters into strategic numbers. Strategy depends on lap time as a function of tyre age, compound and fuel, so it needs **lap-time identification**, which Task 8 already provides. **Vehicle identification** explains *why* a lap time is what it is: power, drag, grip. That does not change a pit decision unless it predicts lap time better than the lap-level model does. Nothing in the documents claims it would. Its natural consumers are the Energy and aero what-if modules on the roadmap, not the v1 strategy loop.

## C. Mathematical formulation

### C1. Lap-level identification (Task 8 as planned)

For a clean lap *i* by driver *d* on compound *c*:

```
t_i = b_d + o_c + k_c·a_i + q_c·a_i² + f·r_i + ε_i,     ε_i ~ N(0, σ²)
```

| Symbol | Meaning | Unit |
|---|---|---|
| t_i | lap time | s |
| b_d | driver base (car, driver and track state together) | s |
| o_c | compound offset | s |
| k_c | linear wear rate | s/lap |
| q_c | quadratic wear | s/lap² |
| a_i | tyre age | laps |
| f | fuel effect | s per lap of fuel remaining |
| r_i | laps remaining = T − lap_i | laps |
| σ | residual noise | s |

Dimensional check: each term is in seconds. ✓

Fit (`PLAN.md:470`): `β = (XᵀX + Λ)⁻¹ (Xᵀy + Λβ₀)`, with Λ = `prior_strength` on tyre and fuel terms and 0 on bases.

**Derivation of the coupling inside a stint.** Within one stint starting at lap s, a = lap − s and r = T − lap, so a + r = T − s, a constant. Then

```
k·a + f·r = (k − f)·a + f·(T − s)
```

The second term is constant within the stint and is absorbed by b_d. **Only k − f is identified from one stint.** The split between k and f comes from (i) the reset of a at a stop while r carries on, which is the reason `PLAN.md:470` gives, or (ii) the prior. Likewise, a driver who has used only one compound has b_d + o_c identified, but not each term separately.

**Consequence for an early cut:** before anyone has stopped, the field-wide design has four null directions (C3, check 3): three compound offsets confounded with driver bases, and one wear–fuel direction. In those directions the ridge prior *is* the answer. `priors_dominant` (`PLAN.md:462`) flags a compound only when it has fewer than `min_clean_laps` laps, so it **does not detect** this. A compound can have 60 clean laps and still have its wear rate set by the fuel prior.

### C2. Vehicle level (not in the plan)

**Longitudinal, on a straight at full throttle, no braking, no lateral load:**

```
m_e·dv/dt = P_w(t)/v − ½ρ·C_dA·v² − C_rr·m·g − m·g·sin θ
```

Divide by m and take m_e ≈ m:

```
dv/dt = π(t)/v − κ_D·v² − C_rr·g − g·sin θ,    π = P_w/m,   κ_D = ρ·C_dA/(2m)
```

| Symbol | Meaning | Unit |
|---|---|---|
| m, m_e | mass; effective mass including rotating inertia | kg |
| P_w | power at the wheels | W |
| ρ | air density | kg/m³ |
| C_dA | drag area | m² |
| C_rr | rolling resistance coefficient | 1 |
| θ | road gradient | rad |
| π | specific power | W/kg = m²/s³ |
| κ_D | specific drag | 1/m |

Dimensional checks: π/v → (m²/s³)/(m/s) = m/s² ✓. κ_D·v² → (1/m)(m²/s²) = m/s² ✓.

**Scale invariance:** multiplying m, P_w and C_dA by the same λ leaves dv/dt unchanged. Mass is therefore unidentifiable from speed alone. Only π, κ_D and C_rr are identifiable in principle.

**Top speed** (dv/dt = 0, flat, C_rr small): v_max³ ≈ π/κ_D = 2P_w/(ρ·C_dA). One speed gives only the ratio. The `st_speed` trap measures speed at a fixed point, which is not necessarily v_max.

**Steady cornering** with curvature κ and downforce coefficient κ_L = ρ·C_LA/(2m) (1/m):

```
v²·κ = μ·(g + κ_L·v²)   ⇒   v² = μ·g / (κ − μ·κ_L)
```

This is the same lateral limit as `references/librecorsa-mit/src/lib/sim/speed-profile.ts:4`, without banking. μ and κ_L can be separated only across corners of different curvature: at low speed v² ≈ μg/κ, and at high speed the downforce term matters. μ also depends on load (`speed-profile.ts:41-44`, `references/apex-f1/src/physics/vehicle.js:579`), which adds a parameter.

**Lap time from a speed profile:** t_lap = ∫₀^L ds / v(s), so ∂t_lap/∂θ = −∫ v(s)⁻² ∂v(s)/∂θ ds. Slow sections weigh most, by 1/v².

**Link to C1:** the lap-level fuel term is f = (∂t_lap/∂m)·ṁ_lap, where ṁ_lap is fuel burnt per lap (kg/lap). Public data has no fuel (D), so lap times identify only the product f, never ∂t/∂m and ṁ separately. Vehicle identification cannot supply ṁ either. **It gives no independent check on the fuel effect.**

### Constraints and boundary conditions

- C2 holds only on segments with throttle at maximum, brake 0 and low curvature. Each segment must be selected, and the selection rule is itself an assumption.
- **2026:** P_w(t) is not constant along a straight under the 2026 energy rules (clipping, deployment). `config/regimes.yaml` as planned (`PLAN.md:416-420`) records a mid-season change on 2026-05-01. A constant π is a wrong model for 2026, and priors must not cross the era boundary (invariant 5).

### C3. Computations run in this session

All ran with `uv run --no-project --with numpy python -I` on scripts in the session scratchpad. The parameter values are illustrative inputs to test structure, **not evidence about real cars**.

| # | What | Result |
|---|---|---|
| 1 | One driver, one compound, columns [base, k, f], laps 2 to 30, T = 30. One stint vs two stints (stop after lap 15). | One stint: rank 2 of 3, condition 6.8e16. Two stints: rank 3, condition 61.8. |
| 1b | Same single stint, data simulated with k = f = 0.05 and noise sd 0.15 (seed 0), ridge strength 5, fuel prior set to 0.03 and then 0.07 | Fitted (k, f) = (0.0395, 0.0405) and then (0.0595, 0.0605). k − f ≈ −0.001 both times. **The prior alone decides the split.** |
| 2 | Straight, v from 40 to 90 m/s, model C2, scaled Jacobian in (m, P, C_dA, C_rr) | Singular values [145, 27.1, 0.0545, 0]: rank 3 of 4, so mass is unidentifiable. In (π, κ_D, C_rr): [117, 19.5, 0.0545], condition 2.1e3, so C_rr is weakly identifiable. |
| 2b | Noise in dv/dt from a two-point difference at 3.7 Hz, *assuming* speed is rounded to 1 km/h | sd ≈ 0.42 m/s². Pointwise differentiation is unusable; fitting the whole segment is required. |
| 3 | Field-wide Task 8 design at cut lap 12: 6 drivers, 3 compounds, 13 columns (6 bases, 3 offsets, 3 linear wear rates, 1 fuel) | No stops before the cut: rank 9 of 13. One driver stopped M→H on lap 6: rank 10 of 13. |

## D. Data and evidence

OpenF1 fields were checked against openf1.org/docs on 2026-11-21 through a fetch agent. Items marked [summary] came from a summarised part of the page, not verbatim text.

| Need | OpenF1 source | Status |
|---|---|---|
| Speed, throttle, brake, gear, rpm, DRS | `car_data` (about 3.7 Hz; speed in km/h; throttle is "percentage of maximum engine power"; brake is 0 or 100) | Exists. **Not in Task 6's endpoint list** (`PLAN.md:352`). |
| Position x, y, z | `location` (about 3.7 Hz; units not stated; origin arbitrary; "lacks details about lateral placement") | In the plan, used only for `track_outline` and `track_position` |
| Sector times, trap speeds | `laps.duration_sector_1..3`, `i1_speed`, `i2_speed`, `st_speed` | Exists. Task 6's `laps` gold table keeps none of them (`PLAN.md:314`). |
| Pit lane time | `pit.lane_duration`; `pit_duration` is deprecated and removed at the end of 2026; `stop_duration` exists from the 2024 US GP | Plan's `pit_lane_s` should map to `lane_duration` |
| Starting grid | `starting_grid` [summary] | **Not in Task 6's endpoint list**, yet `grid` "comes from the starting-grid endpoint" (`PLAN.md:364`) |
| Weather | `weather`, updated every minute [summary] | In plan |
| Fuel, tyre temperature, ERS state, setup, mass | none | Confirmed absent |

**Resolution:** at 300 km/h, 3.7 Hz is one sample per 22.5 m, which is coarse for a minimum corner speed. A 1.5-hour race gives about 3.7 × 5400 ≈ 20,000 samples per car per channel table, about 400,000 rows for 20 cars per race. That is an estimate, and it bears on snapshot size. Distance has to be integrated from speed, as `references/librecorsa-mit/scripts/compare-real-lap.ts:49-53` does, and it drifts. `car_data` and `location` are separate streams that must be aligned on time. The location scale "≈ 0.1 m" in `compare-real-lap.ts:40` is a game author's note, **unverified**. Speed resolution (whole km/h or finer) is **not stated** in the documentation, so 2b is conditional on it.

**Observed vs assumed:** everything in this section about OpenF1 is from its documentation, not from inspecting real data. No real snapshot exists.

## E. Identifiability

| Quantity | Classification | Reasoning |
|---|---|---|
| Lap time, sector times, trap speeds | directly observed | OpenF1 `laps` |
| Tyre age, compound | directly calculable | stints joined to laps (Task 6) |
| b_d + o_c for a driver on one compound | statistically estimable | intercept of that driver's laps |
| o_c separately from b_d | inferable under assumptions | needs drivers who used several compounds, or the prior; null direction before stops (check 3) |
| k_c − f within one stint | statistically estimable | slope in a stint (C1) |
| k_c and f separately | weakly identifiable early, estimable after stops | needs a reset of a with r carrying on; otherwise set by the prior (checks 1 and 1b) |
| q_c (quadratic wear) | weakly identifiable | collinear with k_c over short stints; not tested here |
| π = P_w/m, κ_D = ρC_dA/(2m) | statistically estimable under assumptions | full-throttle straight segments, assumed flat, constant π (false in 2026) |
| C_rr | weakly identifiable | smallest singular value 0.0545 (check 2) |
| m, P_w, C_dA separately | unidentifiable from public data | scale invariance (C2, check 2) |
| μ, κ_L | weakly identifiable | needs corners of different curvature, curvature from noisy location, load sensitivity |
| Fuel mass, burn per lap | unidentifiable | no fuel data; only f = (∂t/∂m)·ṁ |
| Tyre temperature, setup, ERS state | unidentifiable | not in data; must not be invented (`CLAUDE.md` data rules) |

## F. Predictive interpretation

- **The lap-level model predicts** the next lap times from (driver, compound, tyre age, laps remaining). It is linear in parameters and, with q_c, quadratic in age. Before the first stops the prediction is fine, because k − f is what matters inside a stint. **Extrapolation fails** for a new stint: after a stop, k and f contribute differently, and their split came from the prior. Pit-timing decisions depend on exactly that extrapolation.
- **A vehicle-level model could predict** trap speeds and straight-line speed profiles from π and κ_D, and minimum corner speeds from μ and κ_L. It is nonlinear: v_max ∝ (π/κ_D)^(1/3), and lap time weights slow sections by 1/v². Predicting these is not recovering the mechanism, since a whole family of (m, P, C_dA) values predicts the same trace.
- Neither layer predicts anything that needs fuel, temperature or setup.

## G. Validation and falsifiability

Each item is written so it can become an automated test.

1. **Rank check (lap-level):** at a cut where no driver has stopped, the fit must report wear and fuel as prior-dominated for every compound, *even with many clean laps*. Fails today by design: `priors_dominant` counts laps (`PLAN.md:462`).
2. **Prior sensitivity:** refit with the fuel prior at two values. If fitted k_c moves by more than a tolerance, k_c must be reported as prior-dominated.
3. **Scale invariance (vehicle):** feed traces generated with (m, P, C_dA) and (2m, 2P, 2C_dA). The estimator must return identical (π, κ_D) and must never return m.
4. **Synthetic recovery:** an independent generator (not importing the estimator, as `make_fixtures.py` must not import the engine) plants π and κ_D. Recovery must fall within tolerance at 3.7 Hz with realistic rounding.
5. **Holdout:** fit on laps up to the cut and predict `st_speed`, `i1_speed`, `i2_speed` and sector times after it. Mean absolute error is the metric; residuals are plotted against speed and against laps since the stop.
6. **Leak test:** identical outputs when telemetry after the cut is scrambled, as in Tasks 9 and 12.
7. **Era test:** any function that pools vehicle parameters across 2025 and 2026 must raise, or must say why it is allowed.
8. **Strategy relevance (falsifies the case for building it):** if adding vehicle-level terms does not reduce holdout lap-time error on 2025 against Task 8 alone, the engine does not belong in the strategy path.

Alternative explanations for any fitted π or κ_D change: wind, slipstream (traffic), DRS, gradient, ERS deployment, track evolution, lift-and-coast. Clean-segment selection must exclude or model each of them.

## H. Relationship to the project

| Item | Detail |
|---|---|
| Upstream | Task 4 store (every gold table needs `event, session, lap` for cut visibility), Task 6 ingest (only network code), Task 7 eras |
| Already addressed | Lap-time identification: **Task 8 entirely.** Pit loss: Task 9. Race outcomes: Task 10. Track shape: Task 6 `track_outline` and Task 21 `normalise`. |
| Not addressed | Telemetry ingest, sector times, any sub-lap or vehicle model |
| Potential consumers | Roadmap Energy ("clipping detection from car data", `PLAN.md:1390`); Lap and aero simulation (what-if tool, `PLAN.md:1394`); engineer tools; Driver wet-pace profile ("in which sectors", `PLAN.md:1387`) |

**Duplication risks:**

1. A second lap-time fit beside Task 8 would give two sources of truth for wear and fuel.
2. A second OpenF1 client would break "`openf1.py` is the only network code".
3. A second track representation beside `track_outline`.
4. A vehicle lap simulator producing race outcomes would compete with the Task 10 engine.
5. Putting any of it in `parc/core` would break invariant 9.

**Is implementation justified?** Not now. Nothing exists; `CLAUDE.md` forbids starting work before predecessor tasks are merged; `SPEC.md` excludes aerodynamic simulation and energy from v1; and no evidence yet shows vehicle terms improve strategy (G8).

## I. Findings

**Established** (read from documents or the API docs):

- Only documents exist. The folder is not a git repo. There is no `docs/DECISIONS.md`.
- The plan is lap-level only. Lap-time identification is Task 8.
- Task 6 fetches neither `car_data` nor `starting_grid`. The latter is a plan inconsistency, since `grid` depends on it.
- OpenF1 `car_data` and `location` are about 3.7 Hz. There is no fuel, tyre temperature, ERS or setup data. `pit_duration` is deprecated at the end of 2026.

**Derived:**

- Within a stint only k − f is identified.
- From speed alone only π, κ_D and C_rr are identified; mass is not.
- The fuel effect is a product, (∂t/∂m)·ṁ, so vehicle identification cannot validate it.

**Estimated (computed this session on toy designs):**

- Single-stint rank 2 of 3, and the prior decides the split (check 1b).
- Early-cut field rank 9 of 13 (check 3).
- About 0.42 m/s² differentiation noise under a 1 km/h rounding assumption.
- About 400,000 telemetry rows per race per channel table.

**Hypotheses:**

- Lap-count-based `priors_dominant` underreports prior dependence early in races.
- Practice laps fitted together with race laps (`PLAN.md:529`) bias f and b_d, because `laps_remaining` has no meaning for practice fuel loads, which are unknown.
- Vehicle terms will not improve pit-strategy accuracy enough to justify their cost in v1.

**Unknowns:**

- What the request meant by "engine" (see the opening section).
- OpenF1 speed resolution and location units.
- Whether `car_data` exists for every session from 2023.

**Not established:** nothing about any real car or race. No validation has been done. A derivation is not a validation.

## J. Implementation implications (a recommendation, not permission)

1. **Lap-time identification:** do not build a separate engine. Improve Task 8 through the plan:
   - (a) Decide `priors_dominant` by identifiability (rank, or posterior variance under the ridge) rather than lap count.
   - (b) Decide whether practice laps enter the fit, and how fuel is handled for them.

   Both change a planned interface or test, so they need a person's decision before Task 8 is built.
2. **Vehicle identification:** if pursued, make it its own roadmap module with its own plan, after Phase 3 accuracy on 2025 is known. Placement:
   - Ingest: extend Task 6 `fetch` with `car_data`, behind an opt-in, because of snapshot size. Add a gold `telemetry` table carrying `event, session, lap, driver` plus samples.
   - Estimator: `parc/f1/model/vehicle.py`. It returns (π, κ_D) per team, event and era at a `Cut`, as `INFERRED` figures with caveats. It never returns mass, power or drag area.
   - Consumers: the Energy module and the aero what-if tool. It should not feed the Task 10 engine unless test G8 passes.
3. **Plan fixes worth deciding now**, independent of identification: add `starting_grid` to Task 6's endpoint list; map `pit_lane_s` from `lane_duration`; create `docs/DECISIONS.md`; `git init`.

# Decisions

What a person has decided. Each entry states the outcome and the documents it changed. Reasons and the alternatives considered are in `docs/MATHEMATICAL_MODEL.md` and the reviews it cites, not here. An entry changes only through a new entry that names the one it replaces.

Cheap, reversible build choices and any field or unit difference found against openf1.org go in the build log at the end, one line each (`BUILD_PROMPT.md`, `CLAUDE.md`).

### Parc Fermé platform decisions (2026-12-05)

| ID | Decision | Rationale and boundary |
|---|---|---|
| D81 | World owns simulation; Play is its interactive mode; HPC is compute infrastructure | Keep one source of World physics across interactive and headless execution. Replay is a World presentation mode to be added later. See `ARCHITECTURE_CURRENT.md`. |
| D82 | Rust is the control plane; Lab Python and World own computation | Rust validates, tracks lifecycle, indexes artifacts and provenance. It does not perform scientific calculations, vehicle simulation, or transport large traces. |
| D83 | First platform Lab graph is narrow and pinned | Execute one registered World-GGV → Lab-envelope → QSS graph with allow-listed functions, enumerated parameters and catalog-pinned inputs; do not expose arbitrary code or paths. |
| D84 | Lab is independent of Pit Wall | Lab-generated and World-generated data remain usable without measured telemetry. Pit Wall imports are optional and source-labelled. |
| D85 | Graph provenance retains fixture evidence honestly | The first checked-in World capability is labelled `MODELLED`; the track-line fixture is `SYNTHETIC`. This integration proof does not claim a fresh HPC export or measured result. |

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

## 2026-11-25: Part 1 simulation architecture

Decided by Parth from the document "Parc Fermé simulation architecture (Part 1)" (25 November 2026), now `docs/SIMULATION_ARCHITECTURE.md`; its reasons and sources are there. Two choices were made when it was merged: the fork lives in `world/` in this repository, and CLAUDE.md invariant 12 allows the World's generic car body. Neeti's Part A and `docs/MATHEMATICAL_MODEL.md` are unchanged.

| ID | Subject | Changed |
|---|---|---|
| D13 | The World: a LibreCorsa fork | docs/HLD.md 1, 3, 5, 6, 8, 9; docs/LLD.md 1, 3.3; PLAN.md Architecture, Tech Stack, Global Constraints, References, File Structure, Phases, Part B1, After the build; CLAUDE.md; BUILD_PROMPT.md; docs/SPEC.md; docs/AGENTS.md; docs/README.md; docs/RESEARCH_REGISTRY.md |
| D14 | The Lab: ideal driver, styles and reduced models | docs/HLD.md 6, 9; docs/LLD.md 3.1, 3.3; PLAN.md Tech Stack, Part B1; CLAUDE.md; docs/RESEARCH_REGISTRY.md |
| D15 | The 2026 car in the World | docs/LLD.md 3.3; PLAN.md Part B1 |
| D16 | Circuits for the World | docs/LLD.md 3.3; PLAN.md Part B1 |
| D17 | Race weekend and strategy in the World | docs/LLD.md 3.3; PLAN.md Part B1 |
| D18 | Tests and splits without telemetry | docs/LLD.md 3.3, 15; PLAN.md Global Constraints, Part B1; CLAUDE.md; docs/AGENTS.md |
| D19 | The World is the 3D view | CLAUDE.md invariant 12; PLAN.md Global Constraints, Phase 5, Task 21; docs/HLD.md 6; BUILD_PROMPT.md |
| D20 | Hooks for Part 2 and the build order | PLAN.md Phases, Part B1, Part B2; docs/HLD.md 8; docs/LLD.md 3.3 |

### D13 The World: a LibreCorsa fork

Part 1's simulated 2026 world, the World, is a fork of LibreCorsa at `70b4bf7` (MIT), kept in `world/` with its licence, and never merged with newer upstream code (AGPL-3.0 since 15 November 2026). It carries only RISE Motordrome (CC BY-NC-SA 4.0) and the 2026 prototype body (CC BY 4.0, Qvist Designs), taken from the commit with their notices. Parc Fermé's changes sit in a few new modules (race weekend, rules, exports, strategy hook), and LibreCorsa's `npm run verify` stays green on every change. The World is the test world, not a second race simulator: the Lab's race engine (PLAN.md Tasks 10 to 13) stays the only race simulator, and in Part 1 the World plays the part real races play in Part 2 and has the last word. Every World number is `MODELLED` and never evidence about real cars. HLD §1's "not a racing game" now allows a playable World. The World's physics gets its own specification, `docs/WORLD_MODEL.md`, written from the fork's code; `docs/MATHEMATICAL_MODEL.md` stays frozen as the reference for the Lab's reduced models and the checks on the World.

### D14 The Lab: ideal driver, styles and reduced models

The ideal driver is the solution of a minimum-lap-time optimal-control problem, and a driving style (qualifying, race pace, tyre saving, energy saving, attack, defend) is the same problem with a different objective or constraint, never a lap-time offset. It is built in three stages, each used only once the one before works: free-trajectory quasi-steady optimal control on the World's g-g-v envelope (2D, then 3D once circuits carry elevation); tyre-thermal and multi-lap optimal control; transient optimal control only if a consistency test needs it. The stack is CasADi with IPOPT, and a solution is called optimal only once the World drives it and its time matches. The Lab writes the racing line and speed targets into each circuit's `track_data.json`; a World driver's skill, reaction time and errors are how closely it tracks them. PLAN.md B1.1 moves: the lap solver of D09 runs on the World's g-g-v envelope, and the point mass and axle car of `docs/MATHEMATICAL_MODEL.md` section 4 are the Lab's reduced models, fitted to the World and checked against it. Transient physics exists only in the World; the Lab never keeps a tyre model of its own. D09 stands.

### D15 The 2026 car in the World

The World's 2026 car is corrected from section 10 of `docs/MATHEMATICAL_MODEL.md`, in order: the C5.2.8 ERS-K caps (normal, Overtake, race-sector); recharge per lap (C5.2.10); fuel as energy flow (C5.2.3 to C5.2.5) with a race load near 70 kg; mass (C4.1); five dry compounds C1 to C5, three nominated per event (plausible values, not Pirelli data); wear tuned so stint lengths and the soft-versus-hard gap fall inside public ranges, a target fixed before any strategy result is seen; and the deployment and harvest schedule from the Lab's optimal-control solution per circuit and style. Each correction lands with a test that fails without it. Rule values live only in the shared rule file `config/series/f1_2026*.yaml` (PLAN.md Part 0), placeholders marked unconfirmed until Part A2 fills it. No CFD, new tyre model or new suspension without a failing test that the World's models cannot pass.

### D16 Circuits for the World

F1 circuits come from our own track generator, fed by the pinned TUMFTM clone, and keep TUMFTM's licence notice; LibreCorsa's other venues are not ours to use. Elevation comes from Part A's published track models (A4), built only from sessions outside the comparison side, else flat with a note; banking is zero and kerbs and run-off are placed by rule, both stated; pit lane, sectors and speed traps are published static geometry. The generator writes `track_data.json` and a collider mesh. A circuit is used only once its line closes, its length is within 1 % of the official length and the World's AI completes a clean lap. First set: RISE Motordrome, Monza, Silverstone, Spa-Francorchamps, Catalunya, Red Bull Ring; Monaco waits for a source we can use.

### D17 Race weekend and strategy in the World

The World gains a full grid and race distance with falling fuel mass; a pit lane (80 km/h, 60 at Monaco, a stationary time, a tyre change); tyre sets per driver (2 hard, 3 medium, 8 soft, at most 13 dry sets used), the two-compound rule and D06's special event rules; SC and VSC as race-control states; and an AI car per strategy plan from the Lab, re-planned at a neutralisation. Safety cars, incidents and style-dependent errors stay on by default; races are dry and red flags stay out (CLAUDE.md invariant 10). D01 to D12 apply unchanged, on World data in Part 1: D03's safety-car weights are checked against known truth, D04's pit loss is measured exactly, D05's pass model is tuned on World races with the fixed rule as fallback, and D08's stop-lap regret is exact because the World replays the same seed with the other strategy. The search runs on two levels: the Lab's Monte Carlo ranks strategies on the fitted model, the top few are re-run in the World over several seeds, and a disagreement in order is reported as the fitted model being wrong for that race.

### D18 Tests and splits without telemetry

Part 1 is tested by five kinds of test, each able to fail: invariants and rules, analytic oracles, metamorphic tests, cross-solver tests and plausibility bands. Public figures are plausibility bands only, never fitted and never called validation. Physics needs no split. Anything fitted on World races names its split of seeds and circuits before fitting, checks it with `check_disjoint`, and uses nothing it is scored on; tuning knobs such as wear rates are frozen before any strategy is scored. A World snapshot records `origin: world`; every figure from it is `MODELLED` with the World caveat; it is never pooled with OpenF1 data; and nothing fitted or tuned on it tunes or chooses anything on real data. The era rule, the circuit split and D11 apply from the first real lap; every read still takes a `Cut`, on World data too, and the leak tests run on every change.

### D19 The World is the 3D view

PLAN.md Task 21 is replaced: the World is the 3D view, because two renderers of one race would drift apart. Tasks 19 and 20 are built as written; how `web/` shows the World is set at W8. CLAUDE.md invariant 12 now allows the generic 2026 prototype body (CC BY 4.0, Qvist Designs, credited) in the World. Still no team logos, liveries, sponsor marks or F1 branding, and LibreCorsa's livery folders are not carried.

### D20 Hooks for Part 2 and the build order

Part 1 builds five hooks so Part 2 needs no rewrite: one race-table schema (the World writes Task 5 and Task 6 tables); one trace format (`car_data`- and `location`-shaped, about 3.7 Hz, whole km/h, given to Part A to test its estimator, never to tune it); one car sheet that Part 2's calibration edits before re-running the World; the `MEASURED`, `INFERRED` and `MODELLED` labels; and the real-data split rules switching on with the first real lap. Part B1 is built in milestones W0 to W8, each closed by a gate that could fail (PLAN.md Part B1); the Part 1 core is done at W6. Part 2 (B2) starts once W6 is done and Part A has published A4, A5 and A6. The first measurement, at W0, is full-physics races per minute run headless.

## 2026-11-25: one platform, two tracks

Decided by Parth from the architecture pack of 25 November (HLD v2, LLD v2 and the executable Lab foundation) and Track A's build prompt. D21 to D34 come from the pack, D33 and D34 amended; D35 to D40 answer Track A's H1 questions and divide the work. Scope: Track B is Parth's simulation; Both binds both tracks.

| ID | Subject | Scope | Changed |
|---|---|---|---|
| D21 | One platform, two fidelities | Track B | docs/HLD.md 2; docs/LLD.md 3, 4; PLAN.md; replaces D13's "only race simulator" sentence |
| D22 | PLAN.md is Track B only | Both | PLAN.md; docs/archive/; docs/TRACEABILITY.md |
| D23 | Tyre-set inventory in Track B's strategy search | Track B | changes D06 for Track B only; PLAN.md W3, W6 |
| D24 | One run record for every engine | Track B | docs/LLD.md 4; PLAN.md W0 |
| D25 | Versioned definitions and cross-language schemas | Track B | docs/LLD.md 2, 4, 6; PLAN.md W0, W1 |
| D26 | No transient physics in Python | Track B | docs/HLD.md 2; PLAN.md W6, W7 |
| D27 | Track B owns the 2026 rules bundle | Track B | config/rules/2026/; replaces D15's "until Part A2 fills it" |
| D28 | A caveat per origin | Both | CLAUDE.md invariant 6; docs/HLD.md 2.3 |
| D29 | The World's physics specification is a gated deliverable | Track B | docs/WORLD_MODEL.md; PLAN.md W1, W2 |
| D30 | A 22-car field is a system-level test | Track B | PLAN.md W3 |
| D31 | Ideal-driver tolerances fixed by a registered study | Track B | PLAN.md W5 |
| D32 | Local-first infrastructure | Track B | docs/HLD.md 8; docs/LLD.md 10 |
| D33 | Runtimes | Both | pyproject.toml; docs/HLD.md 8 |
| D34 | Front end | Track B | docs/HLD.md 8; docs/LLD.md 3; PLAN.md W8 |
| D35 | One package rooted at `src/parc/` | Both | pyproject.toml; src/parc/; CLAUDE.md layout |
| D36 | Shared types built once | Both | PLAN.md W0; docs/OWNERSHIP.md |
| D37 | Five provenance labels | Both | CLAUDE.md invariant 1 |
| D38 | `StrategyBackend` is the runtime meeting point | Both | PLAN.md W9; docs/LLD.md 12 |
| D39 | Track A's version one has no 2026 energy | Both | docs/OWNERSHIP.md |
| D40 | Each track keeps its own plan and build prompt | Both | BUILD_PROMPT_TRACK_A.md; BUILD_PROMPT.md; docs/archive/; docs/OWNERSHIP.md |

### D21 One platform, two fidelities

Parc Fermé has one simulation platform (one request and run record, one registry, one artifact store) with two execution fidelities: the full-physics World, and the Lab's reduced-order engines (quasi-steady solver, optimal control, race surrogate). World runs are authoritative for outcomes inside the simulated world. Lab runs optimise and rank, never silently replace a World outcome, and their finalists are replayed in the World. The archived plan's race engine (Tasks 10 to 13) is the Lab race surrogate. This replaces D13's sentence that the Lab's race engine stays the only race simulator, and HLD v1 decisions 5 and 10.

### D22 PLAN.md is Track B only

Root `PLAN.md` holds Track B's work only: the World and its extensions, the Lab, shared simulation contracts, run orchestration and storage, the simulation API, agents and front end, and the bridge. Track A's tasks are not copied, edited or sequenced in it; Track A keeps `PLAN_TRACK_A.md`. The previous shared plan is archived verbatim at `docs/archive/PLAN-2026-11-25.md`, and the W phases reuse its task interfaces and tests where `docs/TRACEABILITY.md` says so. Track B reaches Track A only through its versioned publication and `StrategyBackend` (D38); Part 1 runs without either. Where D16 and D20 name Part A tasks (A2, A4, A5, A6), they now mean Track A's versioned publication, whichever task of `PLAN_TRACK_A.md` produces it; D20's start condition for Part 2 is W9's dependency on that publication.

### D23 Tyre-set inventory in Track B's strategy search

In Track B, strategy candidates receive each driver's actual tyre sets and the event's allocation and mandatory-compound rules. The World validates legality last. An unavailable set makes a candidate illegal and is never substituted. This changes D06 for Track B's World and Lab only; Track A's baseline backend on real races follows D06 as decided, because real tyre inventories are not public.

### D24 One run record for every engine

World, quasi-steady, optimal-control, strategy, calibration and comparison runs share one lifecycle and manifest (`SimulationRequest`, `SimulationRun`; `docs/LLD.md` section 4). Engine outputs are separate artifacts. Completed inputs, manifests and results are immutable and content-hashed; a retry or replay is a new attempt or child run.

### D25 Versioned definitions and cross-language schemas

Car, tyre, rule, event, track and driver-style definitions and run schemas are versioned data with canonical hashes. JSON Schema is the cross-language source; the TypeScript and Python models are generated from it or checked against it in CI. No physics or rule value is a constant in code.

### D26 No transient physics in Python

The Lab may fit reduced surrogates from World experiments (g-g-v response surfaces, tyre temperature and wear transitions), but never keeps its own transient tyre, suspension, rigid-body or aero model. Adding one needs a reproducible test showing the World cannot provide the response or export.

### D27 Track B owns the 2026 rules bundle

Track B maintains the dated 2026 rules bundle in `config/rules/2026/` directly from the FIA documents and event overrides, without waiting for Track A. Track A keeps its own rule files for the seasons it covers. The rule-file format is a shared interface reviewed by both. This replaces D15's statement that placeholders stay until Part A2 fills the file.

### D28 A caveat per origin

World: `MODELLED`, origin `world`, caveat "Generated by the Parc Fermé full-physics simulated World; modelled scenario, not real-car telemetry." Lab quasi-steady and optimal control: `MODELLED`, with a caveat naming the reduced envelope and optimisation assumptions. Lab race surrogate: `MODELLED`, origin `lab_surrogate`, caveat "Fast reduced-order strategy estimate; finalist strategies require full-physics World replay." Real measurements: `MEASURED`. Estimates from measurements: `INFERRED`, with method, uncertainty and identifiability. The old universal caveat ("ignores tyre temperature, damage and driver error") no longer applies to World runs.

### D29 The World's physics specification is a gated deliverable

`docs/WORLD_MODEL.md` is completed from the pinned source at W1 and W2. Until every equation, state variable, update order, unit, clamp, parameter source and test is traced to code, it stays marked incomplete.

### D30 A 22-car field is a system-level test

A 22-car field is done only when grid creation, arrays, racecraft, collision broad-phase, exports, standings, front end and the headless runner pass a 22-car full-distance integration test.

### D31 Ideal-driver tolerances fixed by a registered study

W5's acceptance tolerances come from a convergence and controller-tracking study registered before the candidate result is seen. Mesh convergence, lateral path error, speed error and lap-time gap are reported separately.

### D32 Local-first infrastructure

One API process, process-isolated engines, filesystem artifacts and SQLite metadata. PostgreSQL, object storage and a durable queue are added only when measured concurrency, durability or team access needs them. DuckDB is for analytics, never for run metadata.

### D33 Runtimes

The repository pins Python 3.11 for both tracks (`.python-version`, `pyproject.toml`); the Lab code is also tested on 3.13, and an upgrade is a joint decision. The World uses Node 22 as the source-compatibility pin for `70b4bf7`; a newer LTS is adopted only after the World's suites pass on it. Dependencies are locked in `uv.lock` and change through CI. This amends the pack's Python 3.13 baseline.

### D34 Front end

The front end stays React: the strategy cockpit in `web/` (archived PLAN Tasks 19 and 20) and the World's inherited viewer. Whether they become one browser application is decided at W8. No second physics renderer is built (D19), and `web/` moves off Node 20 to a supported LTS. This amends the pack's decision to make the World's Next.js app the only application now.

### D35 One package rooted at `src/parc/`

One Python package, `parc`, rooted at `src/parc/` (Track A's H1). Track B owns `parc.lab` and, from their phases, `parc.runs`, `parc.world` and `parc.bridge`; Track A owns the packages `PLAN_TRACK_A.md` names. A new top-level name under `src/parc/` is claimed in `docs/OWNERSHIP.md` before it is created. The Lab foundation moved from `parcferme` to `parc.lab`. The project is named `parc-ferme`, with one optional dependency extra per track; the earlier `dspy` experiment is an optional extra.

### D36 Shared types built once

Shared types (`Cut`, provenance labels, figures) are built once, by Track A in its first task, and adopted by Track B at W0. Until then Track B's Lab keeps its local contract models and never forks the shared ones. Changing a shared type is a reviewed interface change by both owners.

### D37 Five provenance labels

Provenance has five labels: `MEASURED`, `INFERRED`, `MODELLED`, `CITED` (a value taken from a named source, such as an FIA document) and `ASSUMED` (a chosen input with no source). CLAUDE.md invariant 1 lists them (Track A's H1).

### D38 `StrategyBackend` is the runtime meeting point

Track A's `StrategyBackend` (`src/parc/strategy/protocol.py`) is frozen when Track A's task A2 merges. It is the one runtime meeting point between the tracks: Track A's what-if engine and decision auditor call it, Track A ships its own baseline backend, and Track B implements a second backend over the Lab and the World at W9. Neither track changes the protocol alone.

### D39 Track A's version one has no 2026 energy

Track A's version one covers real races up to 2025 and leaves 2026 energy out (Track A's H1). The 2026 car, rules and energy live in Track B's World and Lab. If Track A later covers 2026 energy, it reads the same 2026 rules bundle (D27).

### D40 Each track keeps its own plan and build prompt

Track B: `PLAN.md` and `BUILD_PROMPT.md`. Track A: `PLAN_TRACK_A.md` and `BUILD_PROMPT_TRACK_A.md`, the prompt stored verbatim as Neeti wrote it. Superseded documents (the shared plan, the old build prompt, HLD v1 and LLD v1) are archived verbatim in `docs/archive/`. `docs/OWNERSHIP.md` divides the work and lists what is still open between the tracks.

## 2026-11-25: review of the Track B foundation

Decided by Parth from an external review of the foundation, after each point was checked the same day against the code, the pinned upstream commit and its asset credits (`docs/IMPLEMENTATION_STATUS.md`, `docs/WORLD_INTEGRATION.md`). Scope: Track B.

| ID | Subject | Scope | Changed |
|---|---|---|---|
| D41 | How the fork is brought in, and which of the car's assets it carries | Track B | PLAN.md W0; docs/WORLD_INTEGRATION.md; docs/LLD.md 18; CLAUDE.md data rules; BUILD_PROMPT.md; docs/RESEARCH_REGISTRY.md |
| D42 | World–Lab conventions are part of the export contract | Track B | docs/LLD.md 5.5, 15.3; PLAN.md W1; BUILD_PROMPT.md |
| D43 | The base layer closes on a one-lap Lab–World agreement | Track B | PLAN.md W2, 7; BUILD_PROMPT.md |
| D44 | W0 starts with Lab hygiene | Track B | PLAN.md 5, W0, W5; docs/IMPLEMENTATION_STATUS.md; docs/LAB_MATHEMATICS.md 6, 7; docs/LLD.md 7.1 |
| D45 | The field is 12 cars until compute allows more | Track B | PLAN.md 1, W0, W3, 8 |
| D46 | Newer LibreCorsa may be read, never copied | Track B | none; adds to D13 |

### D41 How the fork is brought in, and which of the car's assets it carries

`world/` is a plain snapshot of `70b4bf7fb42e410c91782687f49af1bb3ae0161b`, not a GitHub fork, submodule or subtree that tracks upstream. `world/UPSTREAM.md` records its URL, SHA, date, `LICENSE` hash, the paths left out and every modified inherited file; `world/ASSETS.md` lists each carried asset with its source, creator, licence, commercial status, changes and attribution. Of the 2026 car, only the body (Qvist Designs) and its AM26 steering wheel (DeX), both CC BY 4.0, are carried; its liveries, its ported sound and the Pirelli tyre art LibreCorsa hosts are not. While RISE Motordrome (CC BY-NC-SA 4.0) is carried, the World is non-commercial. This adds to D13 and replaces nothing in it.

### D42 World–Lab conventions are part of the export contract

Units, distance, which lap carries a stop, pit-loss timing, race-control state per lap, energy accounting and what resets when are written at W1 from the pinned source as a versioned part of the export contract (`docs/LLD.md` 5.5) and tested on both sides. Until then the Lab follows that section's defaults: a stop on lap N enters the pit lane on lap N and is charged under the race-control state at pit entry.

### D43 The base layer closes on a one-lap Lab–World agreement

W0 to W2 are the base layer. It closes when one pinned car, rules version and World lap on RISE Motordrome are set against the Lab's prediction of the same lap: the conventions checks (energy-ledger replay, lap distance) agree to numerical tolerance, and the model gap in lap time, speed profile and energy state, and the runtime, are reported. PLAN.md section 7 holds the full definition. W5 starts only after the base layer's validation report names its commits, configurations and known limitations.

### D44 W0 starts with Lab hygiene

Before W0's World work, the Lab defects found on 25 November are fixed: pit loss under the state of the lap the car pits on; a one-stop search that skips only illegal plans, with reasons, and raises on any other error; a charge-sustaining end condition for the deployment optimiser; a grid-convergence test. The quasi-steady integrator is settled in the same task: either the code follows D09 (explicit Heun at 1 m), or a new decision replaces D09's integrator with the implicit trapezoidal step the code uses, once the halving test has been run on it. Speeding the solver up waits until a phase needs many solves (PLAN.md section 10).

### D45 The field is 12 cars until compute allows more

For now the World races 12 cars, the inherited runner's limit, because of compute limits on the HPC. W3's build, tests and exit gate and the release gate use 12 cars. D30's system-level test applies to any later increase, and raising the field needs a new decision. Decided by Parth on 26 November 2026. Scope: Track B.

### D46 Newer LibreCorsa may be read, never copied

Upstream LibreCorsa after `70b4bf7` (AGPL-3.0) may be read to learn and get ideas. Parc Fermé writes its own code and never copies code from it; D13's ban on merging it stands. Decided by Parth on 26 November 2026. Scope: Track B.
## 2026-11-26: Track A scope

Decided by Neeti. D45 changes a shared invariant (CLAUDE.md invariant 5), so Parth confirms it; until he does, Track A chooses nothing on 2022.

| ID | Subject | Scope | Changed |
|---|---|---|---|
| D45 | Seasons 2022 to 2025, and 2022 as a tuning year | Shared (CLAUDE.md invariant 5) | CLAUDE.md invariant 5 and data rules; PLAN_TRACK_A.md Data and eras, Signed metrics, A2b, A7, Human inputs; BUILD_PROMPT_TRACK_A.md |
| D46 | Track A's dashboard is React, in `ui/` | Track A | PLAN_TRACK_A.md Tech stack, File structure, Make targets, A5, A7; CLAUDE.md layout; docs/OWNERSHIP.md; BUILD_PROMPT_TRACK_A.md |

### D45 Seasons 2022 to 2025, and 2022 as a tuning year

Track A supports every eligible dry Grand Prix of 2022 to 2025, read from FastF1 caches. 2022 is the first season of the current car rules, so 2022 to 2025 is one rule era. Tuning and every other choice use 2022 to 2024; every eligible 2025 race is the holdout, run once after `docs/FREEZE.md` exists; 2026 stays untouched. This replaces "Tuning uses 2023 and 2024 only" in CLAUDE.md invariant 5, which followed from OpenF1 starting in 2023.

### D46 Track A's dashboard is React, in `ui/`

Track A's Pit Wall Replay dashboard is a React application built with Vite and TypeScript in `ui/`, replacing Streamlit. `web/` stays Track B's cockpit; neither track builds in the other's folder, and nothing in `src/` imports either.

## 2026-11-27: Track A plan review

Decided by Neeti after the lead's read of `PLAN_TRACK_A.md` against the shared invariants. Scope: Track A, except D47 (confirms a shared decision) and the parts of D49 and D50 that touch `parc.core`, which Parth reviews before A1 merges (D36).

| ID | Subject | Scope | Changed |
|---|---|---|---|
| D47 | D45 confirmed by Parth | Shared | docs/OWNERSHIP.md; PLAN_TRACK_A.md H10 |
| D48 | The holdout opens on `docs/FREEZE.md`, written once, at A7 | Track A | PLAN_TRACK_A.md A2b, A7 |
| D49 | `Figure` carries its mode; result models live in `protocol.py`; one `ex_post` module | Shared type (`parc.core`) and Track A | PLAN_TRACK_A.md Global constraints, A1, A2, import rules |
| D50 | Strategy may import rules; `ScriptedLLM` in `parc.core`; the publication bundle is built in A7 | Track A, shared (`ScriptedLLM`) | PLAN_TRACK_A.md import rules, A1, A6, A7; docs/OWNERSHIP.md |
| D51 | Sealed stack topology | Track A | PLAN_TRACK_A.md A6 |
| D52 | What-if and auditor semantics | Track A | PLAN_TRACK_A.md A2, A4 |
| D53 | Number guard rules; playbook call limit | Track A | PLAN_TRACK_A.md A6 |
| D54 | History by circuit and layout; rules in config; eligibility is catalogue-level | Track A | PLAN_TRACK_A.md A1, A2 |
| D55 | Test and lint scope, the extra, import contracts, dependencies, gate-break, reports | Track A | PLAN_TRACK_A.md Tech stack, Make targets, A1, A7 |

### D47 D45 confirmed by Parth

Parth confirmed D45 on 2026-11-27 (reported by Neeti). 2022 is a tuning year for Track A; H10 is closed. CLAUDE.md invariant 5 stands as written.

### D48 The holdout opens on `docs/FREEZE.md`, written once, at A7

A2b writes its comparison rule to `docs/COMPARISON_RULE.md` before any variant runs. `docs/FREEZE.md` is written once, in A7, and embeds the SHA-256 of `COMPARISON_RULE.md`, the commit hash and the SHA-256 of `config/gate.yaml`. `scripts/fetch_fastf1_cache.py --holdout` and the holdout run refuse unless `FREEZE.md` exists and its recorded `gate.yaml` hash matches the file. The holdout run writes `reports/holdout.lock` and refuses a second run. "The holdout is untouched until `FREEZE.md` exists" is therefore a check in code, not a convention.

### D49 `Figure` carries its mode; result models live in `protocol.py`; one `ex_post` module

`Figure` gains `mode: Literal["ex_ante", "ex_post"] | None = None` (None for figures that are not strategic) and is frozen (immutable). A strategic figure with no mode is invalid in `parc.strategy`. The result models (`RaceModelState`, `DecisionAuditResult`, `WhatIfResult`, `TracePoint`) are defined in `src/parc/strategy/protocol.py` and freeze with it at A2. `src/parc/strategy/expost.py` is the only module that may call `actual_strategy` or `actual_sc_windows` (invariant 4); an import-linter contract enforces it. This changes a shared type before Track B adopts it, so Parth reviews it before A1 merges.

### D50 Strategy may import rules; `ScriptedLLM` in `parc.core`; the publication bundle is built in A7

`parc.strategy` may import `parc.rules` (which imports only `parc.core`), so the backend reads its legal-strategy rules from `load_rule_config`. `ScriptedLLM` lives in `parc.core` (`core/scripted_llm.py`) so Track B never imports `parc.agent`. Track B keeps `Split`, `check_disjoint` and `OverlapError` in `parc.runs` (its PLAN.md W6 allows it); Track A has no fit and compare split. Task A7 builds the publication bundle (fields in `docs/LLD.md` section 12). Two fields are written as explicit `null` with the stated reason: the calibration and comparison split hash (Track A has no split) and the deployment estimates (D39).

### D51 Sealed stack topology

The model service and the app sit on a Compose network marked `internal: true`. A small reverse proxy sits on that network and on a second one, and publishes the API and UI ports on `127.0.0.1` only. The app container has no route out; `seal_break.sh` runs from it. The proxy forwards inbound requests only.

### D52 What-if and auditor semantics

`alt_stops` is the number of further stops after the cut, not the race total. At PIA's cut after lap 37, "one stop instead of two" is `alt_stops=0`. `run_what_if` raises `FutureOrPastLap` for an alternative pit lap not after the cut; the MCP and API layers turn it into `INVALID_ARGUMENT` with a hint. The exhaustive-enumeration test uses a brute-force reference written without importing the auditor, with the same common random numbers and the tie-break "lowest expected points loss, then earliest stop lap, then compound name".

### D53 Number guard rules; playbook call limit

`core.guard.find_unsourced_numbers(text, allowed)` is the one guard (invariant 2). A number in model text is allowed if it is in that turn's tool payloads (compared after rounding to the payload's own precision), is an argument of the validated call (race, lap, cut, driver count), or sits inside a citation token that the citation check validates separately. Years and article numbers are allowed only in those two places. `number_guard` in `parc.agent.policy` wraps it. A playbook makes at most three tool calls in all and no extras: this reads invariant 7's "at most two extra calls" as a bound on calls beyond the playbook, and the plan sets that bound to zero.

### D54 History by circuit and layout; rules in config; eligibility is catalogue-level

`circuit_history` is keyed on circuit and layout (from `config/circuits.yaml`) and ordered by race date, so a layout change ends the pool. D06's hard-coded table of special event rules is not used in Track A: the same rules live in `config/events/` rule files, `ASSUMED` until a person approves them. Eligibility judges the whole race, so a refused race is refused at every cut, and a refusal can name a condition that happens late. This is stated in the UI and the handover as a property of the race list, not of any cut.

### D55 Test and lint scope, the extra, import contracts, dependencies, gate-break, reports

- Track A's optional extra is `track-a` (its test and lint tools included); `pytest` for Track A is always called with explicit directories (`tests/core`, `tests/data`, `tests/strategy`, `tests/rules`, `tests/mcp`, `tests/agent`, `tests/api`, `tests/test_features.py`), never bare.
- Import-linter contracts live in `.importlinter`, not in `pyproject.toml`.
- Dependencies Track A adds beyond the plan's list: `uvicorn`, `PyYAML`, `pytest-asyncio`, and on the UI side `openapi-typescript` (to generate API types). Versions are resolved and recorded at A1.
- `make gate-break` plants its regression in a temporary copy of the repository, never in the working tree.
- `reports/` holds generated evaluation output and is gitignored, except `reports/holdout.json` and `reports/eval_summary.json`, which the owner commits with the freeze.
- Tests that need the FastF1 cache or the clean Monza and Miami tables carry the `needs_cache` marker and are skipped without them; `make test` never runs them.

## 2026-11-27: Track A, A1 build

Scope: Track A, except D56, which refines how invariant 3 is read and is shared in effect (Parth is told).

### D56 The knowledge cut is a time cut at the leader's lap end

Decided by Neeti, 27 November, after the independent A1 review found that a cut by lap number lets a rival's lap-N row (its tyre, pit-in and track status) be seen at the leader's cut N although it ended after the leader crossed the line. The cut moment of `Cut(race_id, lap=N)` is the session time at which the first car completes lap N. Every race table shows only rows that ended at or before it: a lap row by `lap_end_s`, car data and quality counts by the lap they belong to, positions by `session_time_s`, race control and weather by `time_s`. Cut 0 shows no race rows. Weekend sessions are visible at every cut. This amends PLAN_TRACK_A.md line 273 ("race rows with lap <= cut.lap") and line 285; the plan's decisions-use-the-lap-before rule is unchanged. The leak test changes every raw event after the cut moment, rebuilds, and requires identical reads at the cut.

### D57 Units, telemetry rules, neutralisation laps and A1 thresholds

- FastF1 position data is in decimetres; the clean tables are in metres, rotated by the circuit information's `rotation`. Samples with X, Y and Z all zero have no fix and are dropped.
- Throttle above 100 (only 104 is seen) is missing, not full throttle. A frozen span (speed and RPM unchanged for at least 3 consecutive samples above 80 km/h) is dropped. Nothing is interpolated across a gap over 1 s.
- Position and gaps come from lap-end session times, not FastF1's `Position` column.
- A lap's `track_status` is one code chosen from the codes in its window by priority 5, 4, 6, 7, 3, 2, 1; a lap is neutralised when it is 4, 5, 6 or 7. For Miami 2024 FastF1 marks the VSC on laps 22 and 23 (OpenF1 race control says lap 23) and the safety car on laps 28 to 32; the track-status convention is used, the OpenF1 one is not.
- Eligibility and quality thresholds in `params.yaml` are `ASSUMED`: lap coverage 0.90, misaligned laps 0.15, 10 reconstructable results, weekend session coverage 0.70 and red-flag share 0.50, long runs `min_laps` 6 and `max_ratio` 1.07, and the quality alert thresholds. They are chosen on 2022 to 2024 only. The quality `act` thresholds other than closure error are not set until the coverage run shows the distributions.
- Classification uses the FIA 90% of winner's laps; it is a code constant until the rules config carries it (to be `CITED` once a person approves the rule).

### D58 Race distance in force, misaligned laps and the circuit alias map

- `scheduled_laps` is the first `TotalLaps` in FastF1's lap-count data; `total_laps_at_start` is the last `TotalLaps` at or before the session start (FastF1's first "Started" status). FastF1's `session.total_laps` is not used: it is the last announced value. Checked on 2023 Monza (53, at start 51), 2022 Monaco (78, 77) and 2024 Interlagos (70, then 69 after the start: shortened).
- Misaligned laps are read from FastF1's "Lap timing integrity check failed" warnings, plus untimed laps in a race or sprint (lap 1 excluded unless it is a car's only lap). Repaired stints are read from "Fixed incorrect tyre stint information" warnings.
- `config/circuit_aliases.yaml` maps FastF1's event `Location` to the circuit key, so no circuit name lives in code. An unknown location raises and writes nothing.
- When neither distance is known the race is `INSUFFICIENT_DATA`, never assumed complete.

### D59 Details of the time cut

- At the final cut (`cut.lap == total_laps`) the cut moment is still the leader's finish, so rivals' final laps stay hidden although `results` is shown. Stricter, and nothing is decided after the flag.
- `positions_at_cut` marks a car retired when its last lap ended more than `STOPPED_FOR_S = 30` s before the cut moment and it has not moved more than `STOPPED_WITHIN_M = 10` m since, or has sent no sample since (both `ASSUMED`). A car cannot be known to "never return" at the cut.
- An in-lap's `pit_lane_s` is blank until its out-lap has ended, because the pit exit happens during the out-lap. A `pit_out_s` column would show it sooner and is left out of version one.
- `features.parquet` is cut by `lap_end_s` like the laps table. `long_runs.parquet` is built from weekend sessions only, which all end before the race starts, so it is read through `weekend_table` and is not cut.

### D60 Known limits of the time cut

The independent review of D56 found these. None is hidden; each is stated so a result can be read with it.

- **FastF1's invented laps are dropped.** FastF1 adds a "retired on track" lap (last lap end plus 150 s) only if a later "Finished" status exists, and a lap 1 for a car with no timing laps. Both depend on events after the cut, so rows with `FastF1Generated` are removed before anything is derived. Retirement is judged from position samples at the cut instead.
- **`results` at the final cut.** `results` is shown at `cut.lap == total_laps`, which is after the leader's finish, so finishing gaps and statuses of other cars are events after the cut moment. This is the one table that breaks D56's rule: the race is over at the final cut and no decision follows it. `results` is hindsight (`ex_post`) and is never read by `ex_ante` code.
- **FastF1's session clock.** FastF1 sets its time-zero from telemetry samples across the whole session (`t0_date`), so times can shift by the spread of the feed delay (a fraction of a second). The size on real races is measured in the coverage run and is a fixed offset, not information about later laps.
- **Tyre information is FastF1's corrected version.** FastF1 applies tyre corrections received later to the whole stint, so `compound`, `tyre_age`, `fresh_tyre` and `stint` can include corrections that arrived after the cut. It happens upstream of our data and cannot be undone from a cache. `repaired_stints` counts only the stint-counter repairs, and the figure carries the caveat.
- **Lights out is the first "Started".** With a status sequence of Started, Aborted, Started, a red flag between the two starts refuses the race, and positions before the first Started are dropped. This is conservative and matches how clean finds the race start; if the first Started is a formation-lap start, formation-lap samples before it are not shown.
- **Known low-severity gaps in eligibility.** A race stopped by a red flag and never resumed, with no known distance and the red after every timed lap, is refused as `INSUFFICIENT_DATA` instead of `UNSUPPORTED_RACE_CONDITION` (it is still refused; with a known distance the shortened check gives the right code). A race-control RED message with no time is ignored when the racing span is known; the track status normally shows the same red. Weekend-session coverage is measured on `Time`, race coverage on `LapTime`.
- **Eligibility is judged on the whole race (D54).** A late red flag or a single intermediate tyre on the last lap refuses the race at every cut, because the set of races is chosen in hindsight. The recommendation for an eligible race is identical whatever happens after the cut.

## 2026-11-28: Track A, A2 build

Scope: Track A. Decided by Neeti and the lead during the A2 build of `parc.strategy.baseline`.

### D61 How the baseline backend reads D01 to D07 and D52 in version one

- **Verdict mapping.** Over the N runs of one seed (each run is one draw of the fit's parameter posterior, the pit loss, the safety-car draws and the lap noise), regret per run is points(best alternative) − points(actual decision). A mode is poor when P(regret ≥ threshold) ≥ 0.8 and sound when it is ≤ 0.2 (`config/strategy.yaml`), and `protocol.classify_verdict` maps the pair (D07). The headline verdict is at 1 point, with 0.5 and 2 points in `threshold_verdicts`. `ci_90` is the central 90% of the per-run regret. The audit uses `what_if.n_runs` (500) and `what_if.seed` (42), the same draws the brute-force reference uses.
- **The actual decision** is only the stop made at the decision lap, or none. It is scored with its best legal continuation: the best alternative whose first stop is that stop, or, for a driver who stayed out, the best alternative with no stop on that lap. Later decisions are therefore not judged in this decision's audit, and a stay-out that would be illegal with no later stop is still judged.
- **Tie-break (clarifies D52).** Highest expected points. Alternatives within 1e-9 points of the best are tied, and the first in enumeration order wins: fewest further stops, then the stop laps lexicographically (earliest first), then the compound names. "Fewest further stops" is the added first step: a stay-out plan has no stop lap to compare.
- **What-if baseline.** The driver's real plan after the cut cannot be known ex ante. The baseline is the model's best legal plan whose number of further stops differs from the alternative's (an explicit `alt_pit_lap`/`alt_compound` counts as one stop). If no legal plan has a different count, the baseline is the best legal plan other than the alternative. If the alternative is the only legal plan, the baseline is the alternative itself, with delta 0, `distinguishable` False and a caveat. The caveats of `baseline_exp_pts` and `delta_pts` say the baseline is not the driver's actual plan. Every legal alternative is scored on the same draws, so the target is never shortlisted.
- **What-if statistics.** `mc_se` is sd(per-run delta)/√N. `ci_90` is the central 90% of the per-run deltas, widened to include the mean when a skewed, discrete distribution leaves the mean outside it (the protocol requires lo ≤ delta ≤ hi). `distinguishable` is False when that interval contains 0 or lies within ±0.5 points. `param_se` replays each run's parameter and pit-loss draw with no lap noise and a green race, and is sd/√N of that delta. `inventory_unverified` is True when an action has more further stops than the stops made so far plus two, the literal reading of "more fresh sets than used so far plus one" (D06).
- **Simplifications** (each stated in the result's caveats): a ridge fit with iid Gaussian residuals, not D01's AR(1) Student-t ECM. In the kernel, rivals keep fixed strategies (their best isolated plan at the cut, ex_ante), every car runs the same number of laps (no lapped cars), a safety car already running at the cut is not carried on, and t_seg is 0, so a stop under a neutralisation gets no discount.
- **Hidden tyre at the cut.** A target whose last visible lap is an in-lap (`TyreUnknownAtCut`) is `unavailable`, with the reason. A car that is not the leader and pitted on the cut lap or the lap before is therefore unavailable for up to two laps. This limit belongs with those in D60. A rival in that state runs on the reference compound, `ASSUMED`.
- **Action not visible.** When `expost.actual_action_at` raises `ActionNotKnown` (normal at `view_lap == decision_lap`), the audit is `unavailable` with "the actual action is not visible yet at this view; scrub to at least decision lap + 2". Before the flag, `actual_action_at` at the view cut is the only `expost` read.
- **Hindsight half.** At the flag the backend reads the real race only through `expost.ex_post_inputs`. It refits at the last lap and uses that fit's parameters, noise and pit-loss range in the decision cut's spec. It puts rivals on their real stops after the cut, imposes the realised SC and VSC laps through `sim.draw_common(..., forced_neutral=...)`, and scores the same alternatives on the same seed. A rival's fitted compound reported as `UNKNOWN` is the reference compound, `ASSUMED`, with a caveat. The caveats also say that the model is fitted on the whole race (hindsight) and that rivals' later positions are realised, not reacted to.
- **Brute-force check.** `tests/strategy/brute_force.py` shares the kernel (`parc.strategy.sim`), the fit and the spec builder (`parc.strategy.fitting`), the config and the points table with the baseline. It owns the enumeration (its own loops and legality predicate) and the tie-break, so it checks enumeration completeness and the tie-break, not the simulator.
- **Latency** (this Windows laptop, one cold backend per call, N = 500, seed 42). On the synthetic 53-lap, 3-car Monza fixture: what-if 0.3 to 1.5 s, an audit before the flag 2.4 s, an audit at the flag 4.4 s. On the real clean 2024 Monza table (20 cars): what-if 0.9 to 3.2 s, an audit before the flag 5.0 s, an audit at the flag (both halves) 8.3 s. All are within the 60 s budget of `enumeration.budget_s`.

### D62 Owner rulings on the baseline's interval, the actual decision's scoring and the inventory flag

Scope: Track A. Decided by Neeti on 28 Nov 2026 after the A2 baseline build. D62 supersedes the interval and `distinguishable` wording of the "What-if statistics" bullet of D61; the rest of D61 stands.

- **`ci_90` is the 90% confidence interval of the mean.** The plan says `SE(delta) = sd(P_alt - P_base)/sqrt(N)`, a 90% interval, and `distinguishable = False` when the interval straddles 0 or lies inside +/-0.5 points. So `ci_90 = delta_pts +/- z * mc_se` with z the standard normal quantile of `what_if.ci_level` (1.6449 at 0.9, from `statistics.NormalDist`, no new dependency). `distinguishable` is False when that interval straddles 0 or lies within +/-`indistinguishable_band_pts` (0.5, unchanged), or when the baseline is the alternative. For `evaluate_decision`, `ci_90` is the same interval of the mean ex_ante regret (the protocol says "interval of `ex_ante_regret_pts`"). `p_alt_better` and `p_poor_*` stay per-run fractions. Why: the earlier interval was the central 90% of the per-run deltas (widened to include the mean). Per-run deltas are discrete points, so when most runs tie it straddles 0 and `distinguishable` was False whatever the mean, even with a small `mc_se`. That measured spread, not the uncertainty of the mean the plan asks about. No threshold changed.
- **The audit's actual decision** is still scored as the best legal continuation whose first stop is the actual stop (or no stop at the decision lap). The regret figures now say so in one sentence: "the driver's later stops are not known at the cut, so the actual decision is scored with its best legal continuation".
- **`inventory_unverified`** keeps the literal reading of D06: true when an action has more further stops than the stops made so far plus two. The reading is `ASSUMED`; both results carry the caveat "Inventory is not public; tyre-set availability is not checked, D06. ..." (`caveats.inventory_assumed` in `config/strategy.yaml`, not a string in code, because the no-constants test reads D06 as a fixture driver code). `fitting._chol_psd` is now the public `fitting.chol_psd`, so the baseline does not import a private name.

### D63 Protocol amendments awaiting Parth, the baseline definition, and the owner rulings after the independent A2 review

Scope: Track A. Decided by Neeti after the independent review of A2. Append-only; D62's `inventory_unverified` bullet is superseded by ruling 1 below, the rest of D61 and D62 stands.

**Protocol amendments to the frozen `StrategyBackend` interface: awaiting Parth under D38.** They must be signed off before this branch is merged.

- `DecisionAuditResult` carries `reason`, `race_id`, `driver`, `decision_lap` and `threshold_verdicts` (a `dict` keyed "0.5", "1", "2"; `None` when unavailable).
- `RaceModelState` carries `backend_name`, and `prior_influence` is a `dict[str, Figure]`. Its figures are labelled with their true evidence (`INFERRED`, `ASSUMED`, and `MODELLED` for the prior influences), not only `MODELLED`.
- `WhatIfResult` carries `baseline_action`, `alt_action` and `reason`.
- `classify_verdict` is exported from the protocol module, so every backend maps the verdict table the same way.
- (Corrected by D64.) `weekend_prior` is not a protocol field: it is a config setting, `StrategyConfig.weekend_prior` in `src/parc/strategy/config.py` (a `Literal["off", "best_session", "all_sessions"]`, read from `config/strategy.yaml`, quoted there because YAML reads bare `off` as false). It needs no sign-off under D38.
- An unavailable result has `None` in every figure and action field (and no recommendation); only `status`, `refusal`, `reason`, the backend name and the caveats are filled.

**The what-if baseline is not the driver's actual plan.** The driver's real plan after the cut is not knowable ex ante. The baseline is the model's best legal plan whose number of further stops differs from the alternative's (then the best other plan, then the alternative itself with delta 0). Results and caveats say so (D61).

**Rulings.**

1. **`inventory_unverified`** (supersedes D62's reading). The version-one baseline never checks tyre-set inventory (D06), so the flag is `True` whenever the alternative or the baseline plan includes at least one further stop, and `False` for a plan with no further stop. The caveat in `config/strategy.yaml` (`caveats.inventory_assumed`) now reads "Inventory is not public and not checked".
2. **Evidence labels in `fitting.to_state`.** A coefficient listed in `priors_dominant` is labelled `ASSUMED` (its caveat says the prior sets it), as is one with no clean lap or an unidentified offset. `sc_hazard` is `ASSUMED` unless the hazard's source includes earlier same-circuit races (`circuit_history`), then `INFERRED`.
3. **`Alternatives.max_stint_laps`** is the longest stint from the cut on: the current stint (from `stint_start_lap`) plus the new stints, excluding completed earlier stints, so a legal alternative never reports a value above the cap. A current stint already over the cap yields no legal alternative; the caller reports `unavailable` with that reason.
4. **Hidden rival tyres, ex_ante.** Rivals whose tyre is hidden at the cut run on the reference compound, `ASSUMED`; the what-if and audit caveats now name them (`fitting.rivals_with_assumed_tyre`), as the ex_post note already does.
5. **Unavailability limits.** `TyreUnknownAtCut` (a target whose last visible lap is an in-lap) and `ActionNotKnown` (the actual action is not visible at the view lap) make a result `unavailable` with a reason. D61 states both; they are limits of the time cut and belong with D60.

### D64 Pit loss from visible laps: in-lap plus out-lap minus twice the reference lap

Scope: Track A. Decided by Neeti (option A) on 30 Nov 2026 after the gate demo on real 2024 Monza. Append-only; it amends D04's source of `t_lane` and the "Simplifications" bullet of D61 ("the pit loss is the pit-lane time itself"), and corrects D63's `weekend_prior` bullet.

- **The change.** `fitting.fit_at_cut` no longer takes the median of `pit_lane_s` with t_seg = 0 as the pit loss. A stop's loss is lap_time[in-lap n] + lap_time[out-lap n + 1] − 2 × ref, where ref is the median of that driver's reference laps (`features.is_clean_lap`, and not an in-lap, out-lap, lap 1 or neutralised lap) within `pit_loss.reference_window_laps` (5, `ASSUMED`, `config/strategy.yaml`) laps either side of the in-lap/out-lap pair; else the driver's whole median; else the field's; with none, the stop is skipped. A stop whose in-lap or out-lap is neutralised (track status 4, 5, 6 or 7) is not in the green sample (D04 treats neutralised stops separately); so is a stop with its in-lap on lap 1, or a lap that is both an out-lap and an in-lap. This is D04's cross-check, used as the estimate in version one. One definition, `parc.data.history.green_stop_losses`, serves both sources.
- **Why.** The pit-lane time is not the loss: the car also skips the stretch of track the pit lane bypasses (t_seg), which version one does not estimate. With t_seg = 0 the demo's first visible Monza stop (HUL, lap 5, pit-lane time 38.8 s, a long stationary time) gave a 38.8 s loss at cut 10, so every stop looked far too costly. The lap-time definition uses only lap times, which are visible at the cut, and needs no telemetry.
- **Sources, unchanged in order.** This race's green stops visible at the cut (`race`, `INFERRED`); else earlier races at the same circuit, layout and era (`circuit_history`, `INFERRED`), now with the **same definition** on those complete races (`CircuitHistory.pit_stop_losses`; `pit_lane_losses` stays as the pit-lane times); else the era default 22 s (`default`, `ASSUMED`). The range rule (MAD based, default half-width below 3 stops) is unchanged. `circuit_history` now reads only `role == "race"` rows of an earlier race's laps table.
- **Leak rule.** A stop counts only when its in-lap and out-lap rows are both in `store.table("laps", Cut(race, cut))`, and its reference laps are visible laps. History reads strictly earlier races only, as before.
- **Not separated.** `t_seg` remains unestimated (0, `ASSUMED`), so the safety-car discount of a stop stays off. Tyre effects are not separated either: an in-lap on a worn set and an out-lap on a fresh, different compound move the estimate. On the synthetic fixture a stop after a 33-lap soft stint into fresh hards reads about 1.3 s high; on the 2024 Monza clean table the estimate at cut 37 (25 green stops) is 26.2 s against a 24.8 s pit-lane median.
- **Caveat** of `pit_loss_s`: "Pit loss is the in-lap plus out-lap time minus twice the driver's median green lap, for the N green stops visible at the cut (the in-lap and out-lap cross-check, used as the estimate in version one); the time over the bypassed stretch is not separated, so the safety-car discount is off." The caveat names no decision id: the no-constants scan reads D01 to D20 as the synthetic driver codes.
- **Addendum (Neeti, 30 Nov 2026): a minimum stop count.** This race's visible green stops are the source only when at least `pit_loss.min_green_stops` (3, `ASSUMED`, `config/strategy.yaml`) are visible; with fewer, earlier races at the circuit (same definition), else the 22 s default. `FitResult.n_race_green_stops` counts this race's visible green stops whether or not they are used, and the caveat says when they were too few ("only N green stops visible, fewer than 3, so earlier races at this circuit were used", or "the era default was used"). Why: on 2024 Monza the single stop visible at cut 10 (HUL, lap 5) gave 41.2 s; with the rule, cut 10 uses the 44 green stops of 2022 and 2023 (25.6 s), and cut 37 (25 stops) is unchanged at 26.2 s.

### D65 The real-data Monza expectation test runs at n_runs=1000

Scope: Track A. Owner ruling (Neeti), 30 Nov 2026, after D64. Append-only.

The real-data Monza expectation test calls `run_what_if` with `n_runs=1000`. After D64 (pit loss from visible laps, minimum of three green stops) the Monte Carlo standard error of PIA at cut 37 with `alt_stops=0` was 0.203 points at the protocol default `n_runs=500`, above the plan's 0.2 ceiling (it was 0.187 before D64). The owner ruled to raise the test's `n_runs` rather than loosen the ceiling or edit `eval/decision_expectations.yaml`. The protocol default of 500 is unchanged (frozen, D38). The direction (alt better, delta about +3 points, distinguishable) is unchanged at 500.

### D66 The weekend prior: evidence labels and fuel add-back (A2b)

Scope: Track A. Built under PLAN_TRACK_A.md A2b; the switch ships `off` (`config/strategy.yaml`, `ASSUMED`) and `docs/COMPARISON_RULE.md` is written before any variant is run.

- **Labels (amends D63 ruling 2 for the switch on).** A coefficient whose prior the weekend sets (`prior_sources` starts with `weekend`) is `INFERRED` in `fitting.to_state` even when it is in `priors_dominant`; its caveat says its prior is the weekend's practice long runs, with fuel load and engine mode unknown. With the switch off nothing changes: a prior-dominated coefficient stays `ASSUMED`.
- **Fuel add-back.** A long run's slope is net of the fuel it burns, so the wear rate is the pooled in-run slope plus the era fuel effect (`fuel.f_prior_s_per_lap`, `ASSUMED`), floored at `weekend_params.wear_floor_s_per_lap` (0). Without it a practice slope would read about 0.055 s/lap too low.
- **Review changes (items 1 to 5).** The wear sd is `sqrt((se * transfer_sd_mult)^2 + tau_f^2)` (the sd of the fuel add-back, `prior_sd.tau_f_s_per_lap`), with the floor. A compound whose slope plus add-back falls below `wear_floor_s_per_lap` gets no weekend wear prior and keeps the A2 default, named in `prior_sources` (track evolution or mode noise): the `INFERRED` label above applies only to non-floored weekend coefficients. The offset sd adds an `ASSUMED` `offset_run_mismatch_sd_s` (0.3 s, fuel or engine-mode difference between a driver's two runs) in quadrature. The fuel-sensitivity solves rebuild the weekend prior at the low and high fuel effect, so the weekend k moves with f; the switch-off path is unchanged. The generic priors-dominant caveat keeps its original wording unless a weekend source is used; `to_state` notes that a weekend k includes an `ASSUMED` fuel add-back.
- **Settings.** `StrategyConfig.weekend_params` (all `ASSUMED`; the compounds, reference and fuel effect are copied from their own sections). Sprint qualifying is treated as qualifying: set usage only, never pace. The data records no tyre allocation, so compounds are grouped by label.

### D67 FIA rules retrieval: dependencies, versioning, citations, time zones and approval (A3)

Scope: Track A. Built under PLAN_TRACK_A.md A3; owner rulings (Neeti) of 30 Nov and 1 Dec 2026 and the independent review's findings. Append-only.

- **Dependencies.** `rank-bm25`, `fastembed` and `pypdf` join the `track-a` extra (the plan named the first two; it named no PDF parser). The embedding model is placed by a person (H6) and loaded with `local_files_only`; no code downloads it. The copy fastembed supplies for `BAAI/bge-small-en-v1.5` is the quantised ONNX build (`Qdrant/bge-small-en-v1.5-onnx-Q`), so embeddings differ slightly from the full-precision model; checked to load offline (384 dimensions), 1 Dec 2026.
- **Amendments to the plan's interfaces.** `ArticleVersion.issue_dates` (issue to its effective instant) so a citation names the issue in force on the date. `answer_rules` takes an optional `guard` hook; `find_unsourced_numbers` does not exist yet and A6 wires it, so until then rule numbers in `RuleAnswer.text` are unchecked. `rag_metrics` takes an optional `llm` (citation validity and three error modes need a model). `build_index` takes an injectable embedder and `event_starts`. The rules config class is `RuleItems` (the name `RuleConfig` is the strategy backend's).
- **Versioning.** The passage unit is the numbered sub-article (`30.5`), as the plan's tests assume. A renumbered article ends the old-number version and starts a new one rather than being merged by heading (owner: keep). Versions are compared on a key that drops whitespace, because the PDF text extractor splits words; stored text keeps the splits.
- **No future in retrieval.** BM25 is fitted at query time over only the versions in force at the moment, so a later issue cannot change a ranking. Filter: `valid_from <= moment < valid_to`, same season, event `None` or the queried event. 2026 versions are never returned for a season up to 2025. `event` and `on_date` together are an error. With neither, the moment is the end of the season (UTC) and the answer says so.
- **Citations checked in code.** Each `[Art. N]` or `[doc, Art. N]` must equal a version retrieved in that call; a bare article shared by two documents is ambiguous and refused; any other `Art`/`Article` reference with a number invalidates the reply. One regeneration, then the template. A reply that quotes injected text but carries a valid citation passes this check; the guard and the policy gate (A6) are the defence there.
- **Time zones (owner: yes).** Every rules date-time is timezone-aware and held in UTC; naive values are rejected. Date-only regulations start at 00:00 UTC that day. Event-note times must carry the circuit's offset in the manifest. Race starts come from the offline FastF1 cache (`parc.data.schedule.race_starts`: the session start plus the circuit's UTC offset); 2025 stays closed until `docs/FREEZE.md` exists (D48).
- **Approval (owner: M2 yes, M9 enough).** `approve` lives in `parc.rules.approval`, which nothing may import (import contract and an AST test). A `CITED` item requires a citation, an approver, a note and a date, and `load_rule_config` rejects `CITED` without a matching line in `approvals.log`. `approve` refuses a citation whose issue took effect after the season's first race (`first_race_start`), and writes the log line before the file is replaced. Rule files carry no moment: a mid-season value change cannot be represented. Checked for the shipped values: 2 dry compounds and 80 km/h did not change within 2022 to 2025 (item letters shift), and each season file cites the issue in force at its first race. The 2025 first-race date is for a person to supply.
- **Deleted text is not in force (found from the golden set, 1 Dec).** The FIA marks deleted text with thin coloured bars drawn over ordinary text, so plain extraction keeps it. `parse_pdfs` drops a glyph when a saturated-colour bar (at most 1.5 pt tall, at least 2 pt wide, centre 0.08 to 0.45 of the font size above the baseline) crosses its horizontal centre; glyph widths come from pypdf's font data (private module `pypdf.generic._font`, so a pypdf upgrade must re-run `tests/rules/test_pdfs.py`). Known limit: the geometry cannot tell a deletion from a thin coloured rule through the letters, and a black strike would not be caught (none seen). Text is NFKC-normalised (ligatures).
- **2026 Section B.** Contents pages (before the first body `ARTICLE B1`) are skipped; the appendix titled for approved changes for subsequent years (2027 and later, not in force) is cut and the other appendices are kept with ids such as `APPENDIX B2:7.1`. 2026 issues 1 to 4 reuse some numbers, so a citation of B3.4.1 can mean a different rule in issues 1 to 4 than in 5 to 8. The 2026 files map the `ff` ligature to a curly quote ("o‘icial"); not repaired. Heading-only versions (80) stay in the corpus.
- **Approval, tightened after review.** `approve` compares the cited issue with the race start in `config/events/race_starts.yaml` (generated by `scripts/make_race_starts.py` from the offline cache; the season's first race for a season file, the event's own race start for an event file; 2025 is added by hand). The log line carries a hash of the approved item and loading fails if the item changed after approval.
- **First measurements (retrieval only, no model; not tuned toward targets).** BM25: nDCG@10 0.725, recall@5 0.800; hybrid: 0.761 and 0.875; zero wrong-issue results. The parser was changed after golden failures showed bugs (strike removal, the 2026 splitter); no ranking parameter, weight, model or threshold was changed, and `eval/rag_errors.md` records the runs before and after. The embedding model is the quantised copy; q36 (2025 fastest-lap point) cannot be found by wording because the deleted sentence is gone.
- **Not done here.** Citation validity and the three answer-time error modes need a model answering (A6); a dense similarity floor is not added (it would be tuning).

### D68 MCP tool server: codes, cut rule and cost (A4)

- **Extra error codes.** Besides a `RefusalCode` and `INVALID_ARGUMENT`, the server returns `UNAVAILABLE` (missing embedding model, rules index, language model, or an unbuildable backend) and `INTERNAL_ERROR` (anything unexpected, no detail). No refusal code fits those. Track B's bridge reads this set.
- **Views in `parc.mcp.views` (owner, 1 Dec).** `race_state` and `compare_laps` are pure functions of a `RaceStore` and a `Cut`, reusable by A5. `n_runs` outside 1 to 2000 is refused with `INVALID_ARGUMENT` (owner), not clamped; `run_what_if` needs `cut_lap` from 1 to total_laps-1.
- **Cut rule of `compare_laps` (decided by the owner, 3 Dec).** The cut is the largest selected lap + 1, capped at the race length (`parc.mcp.views.compare_cut_lap`, used by both the view and the server's pre-check). This is a deviation from the plan text "the cut is the largest lap": a rival's lap N has normally ended by the leader's end of lap N+1, so two cars on the same lap N can now be compared. At the last lap of the race only the leader's lap is visible. Reads still go through the `Cut` only: a lap that had not ended at that cut moment (such as a car two laps behind) is still `LapNotVisible` / `FUTURE_LAP_BLOCKED`, and a lap above the race length is still `FUTURE_LAP_BLOCKED`.
- **Cost on real Monza 2024 data (one stdio client, local, measured 3 Dec).** `get_race_state` 0.5 s, 212 to 239 KB (about 25 to 28k tokens, an ESTIMATE of chars/4); `compare_laps` (two laps) 72 KB, about 18k tokens; `run_what_if` 500 runs about 10.5 s, 2.9 KB; `evaluate_decision` 0.06 s, 2.7 KB; a refusal under 10 ms. `get_race_state` is large for a model's context: A6 should summarise it before use.

### D69 Real position samples between lap ends (Track A, A5 follow-up)

- **What.** `parc.mcp.views.position_samples(store, cut)` and `GET /api/race/positions?race_id=&cut_lap=` return every car's real position samples between the end of the leader's lap N-1 and the end of the leader's lap N, read at `Cut(lap=N)`. The window is open at its start and closed at its end (consecutive cuts share no sample); lap 1 starts at the first race sample, which `parc.data.clean` writes from the race start. Both bounds come from cut-filtered reads: the end is the store's cut moment (D56), the start the least `lap_end_s` of the visible lap-(N-1) rows. Samples come from `RaceStore.table("positions", cut)`. Same checks, error mapping, 2025 holdout refusal, LRU cache, metrics and lock policy as `/api/race/state`. It is an API-only function in `parc.mcp.tools` (`get_position_samples`), not a sixth MCP tool.
- **Why.** Stretch item S1, promoted to required by the owner on 3 Dec: the dashboard joined lap-end points with a dotted line. Measured samples close that line and let Play animate lap-to-lap transitions. This deviates from the plan's "smooth motion is not in v1". The UI may interpolate only between adjacent samples, for display, and never across a gap; at rest the map still shows the position at the cut moment.
- **Shape.** `{race_id, cut_lap, lap, from_lap, label, window_start_s, window_end_s, sampling: {max_samples_per_driver, gap_threshold}, drivers: [{driver, raw_count, stride, gaps_before, samples: {label, unit, evidence: MEASURED, source, caveat, mode: ex_ante, columns: [t_s, x_m, y_m], values: [[t, x, y], ...]}}], message}` plus the API envelope. `t_s` is seconds from the window start; x, y are in the track-outline frame. At cut 0, `drivers` is empty and `message` is "race not started"; with no positions table, "no position data for this race".
- **Payload cap and gaps (ASSUMED).** At most 150 samples per driver per window: when there are more, every k-th raw sample is kept (k = ceil(raw count / 150)), plus the last one and both samples around each gap. Samples are only dropped, never interpolated or moved; t is rounded to 1 ms and x, y to 1 cm. A step of more than 2.0 s between raw samples (real median about 0.24 s) is a gap, listed in `gaps_before` as the index of the sample after it.

### D70 Real-time Play and one-lap read-ahead while playing (Track A, A6 UI follow-up)

- **What.** Play animates each lap over its real duration (the API's window length) divided by a speed of 1x, 1.5x, 2x, 3x, 5x or 10x. While Play runs, the UI fetches the next lap's `/api/race/state` and `/api/race/positions` one lap ahead, holds them in memory, and shows nothing from them until the displayed cut equals their own cut. Pause, scrub, a new cut or a new race discards the buffer; a non-Play view requests only the shown cut. The lap-by-lap gap line grows from its lap N-1 point to its lap N point with the lap clock (display-only straight line between two adjacent API values).
- **Why.** Owner request, 3 Dec: lap transitions were visible gaps and resets. Without read-ahead every boundary waits on two round trips.
- **Reading of invariant 3.** Play is the person's explicit request that the cut advance; the API still enforces each request's own cut; the displayed cut never exceeds the user's cut. Neeti to confirm.

### D71 The rules index is a person-run cached build; Ollama context and model failures (Track A, A6)

- **What.** The rules index is built by a person with `scripts/build_rules_index.py` (`make rules-index`): about 16 minutes of embedding at batch 16, 1 GB peak, written to `data/models/rules_index`. A missing or stale cache makes `get_rules` answer UNAVAILABLE at once, with the build command in the hint. Any edit to `src/parc/rules/index.py` or `pdfs.py` makes the cache stale: rerun it before sealing the stack or building the container.
- **Context.** Ollama defaults to a 4096-token context, which a 10-passage rules prompt exceeds. `LiteLLMClient` passes `num_ctx` to Ollama models: `config/models.yaml` `num_ctx`, default 8192, override `PARC_LLM_NUM_CTX`. Qwen2.5 has no thinking mode, so none is set.
- **Model failures.** An exception from the language model inside `get_rules` (`LLMUnavailable` or any other) is UNAVAILABLE with the hint "The language model did not answer.", not INTERNAL_ERROR. `parc.mcp` does not import `parc.agent`; `tools.get_rules` wraps the model and converts any exception.
- **How `parc.mcp` gets the model without importing `parc.agent` (invariant 9).** The server loads `parc.agent.llm:make_llm` only through `--llm-factory` (`PARC_MCP_LLM_FACTORY`), a `module:callable` string resolved at run time by `importlib.import_module`; there is no static import of `parc.agent` anywhere in `parc.mcp`, so import-linter sees no edge. The agent and the API start the server with `McpToolClient(["--llm-factory", ...])`.
- **Concurrency.** `/ask` runs outside the API lock and the MCP SDK runs sync tools on worker threads, so `Service` builds its lazy parts (strategy settings, race stores, quality reports, the backend, the rules index, the model) once each, double-checked under its own lock; a failed build is not cached, and built parts are read without waiting, so read-only calls stay concurrent.
- **Rules prompt (4 Dec).** Bench showed small models omitting the `[Art. N]` token (qwen2.5:3b wrote "According to Article ...") or writing article numbers outside it (qwen2.5:7b). `build_prompt` now states the exact token `[<document title>, Art. <number>]`, one placeholder example with no rule content, an instruction to copy title and number from the passage header, to mention no article number or year outside the token, and to reply with exactly the template text when no passage answers. The parser, checks and retrieval are unchanged; the guard is not loosened.
- **Placeholder style (4 Dec, probe).** Models copied the angle-bracket placeholders (`[<FIA 2023 ... Art. 55.4>]` is rejected; the 7B model echoed `[<passage doc=...`). The prompt now writes the token as `[DOCUMENT TITLE, Art. NUMBER]`, says the capital words are placeholders to replace with the title and article number copied from the passage header, and has no angle brackets in our own text. Every other instruction stands; parser, retrieval and guard are unchanged.
- **Race ids as rules events (4 Dec).** A race id is `<year>_<circuit_key>` (config/races) and an event id is `<year>_<FastF1 location slug>` (race_starts.yaml, event rule files), so `2023_spa` was unknown although `2023_spa_francorchamps` has its start (nine races a year differ: spa, bahrain, albert_park, red_bull_ring, hungaroring, cota, interlagos, yas_marina, lusail and others). `get_rules` now keeps an event the index knows, and otherwise matches a configured race to its event by race date (`tools.match_event_start`: the start whose UTC date is the race date, else the one start within a day; two candidates is no match). The answer then uses that event: its own notes if it has any (`2023_lusail` finds `2023_qatar`), else the season rules in force at its start. A configured race with no recorded start is UNAVAILABLE, "The race start date is not recorded.", hint to run `scripts/make_race_starts.py`; a date is never guessed. An id that is no configured race stays INVALID_ARGUMENT. `ServerConfig.races_dir` (default `config/races`) names the races. 2025 has no starts until the freeze, so its races are UNAVAILABLE.

### D72 What the agent refuses to read at a cut (Track A, A6 review rulings)

Scope: Track A. Lead's recommendations after the independent A6 review; Neeti to confirm.

- **Compare through `/ask` (amends D68 for the agent).** `compare_laps` reads at the largest selected lap plus one, so at cut N a selection at lap N would read lap N of every car past the cut. The agent refuses (`FUTURE_LAP_BLOCKED`, no tool call) any compare whose selected lap is at or after the cut lap. The agent does not know the race length, so there is no final-lap exception.
- **Questions about the result.** `future_guard` runs after `scope_guard` and before routing. It refuses "won", "winner", "finish", "podium", "final result", "N laps to go", "end of the race" and similar words with `FUTURE_LAP_BLOCKED` only before the last lap (cut < total laps), because the model could answer them from memory of the real result. At the last lap (cut = total laps) they are answered from the final results (`ex_post`, D60); the number and name guards still apply. In version one `get_race_state` carries no `results` block, so the answer reads the timing tower at the end of the final lap (the order on the road, with the view's labels), and says it is not the official classification. The race length comes from the store (`RaceScope.total_laps`); unknown means refused at every cut. "Who is leading", "who led at lap N" and "how many laps are left" work at every cut. A rules question that uses such a word is refused before the last lap too (accepted cost). (Amended 4 Dec, Neeti.)
- **Lap words.** Lap references written as words or ordinals ("lap fifty", "the 50th", "L50") are read as laps and checked against the cut.
- **What the number guard checks against.** An answer's numbers must be in the summary the model saw (and the call arguments), and in the full payloads. Checking only the 220 KB payload let most invented one-decimal numbers pass.
- **Driver names.** Every driver code or surname in a model answer must be in that turn's facts; otherwise one regeneration, then the template.
- **Logs.** `policy_log` masks blocked numbers ("blocked 2 numbers").
- **Known limit.** The guard checks numbers and names, not meaning: a 3B model can write "VER was quicker with 84.964 s against 84.391 s" with every number in the payload. The verdict wording stays a model's judgement; a larger model may read better (bench shows only mechanical checks).

### D73 A refused catalogue race answers its refusal code even with no clean folder (Track A, A6)

Scope: Track A. Amends D54's wiring, not its rule.

- **Problem.** A refused race is built nowhere (the pipeline and the coverage run write no clean folder for it), so `Service.store` found no folder and answered `INVALID_ARGUMENT` "Race ... is not available" for a catalogue race such as `2024_montreal`; the picker listed the same race as `INSUFFICIENT_DATA`.
- **Rule.** `Service.catalogue_verdict(race_id)` reads the refusal from, in order: `data/clean/<id>.status.json` (the pipeline's clean stage), `data/eligibility/<id>.json` (its eligibility stage), then the coverage report (`reports/coverage.json` beside `data/`, or `ServerConfig.coverage_path`). Only `UNSUPPORTED_RACE_CONDITION` and `INSUFFICIENT_DATA` count. `Service.store` raises `RaceNotEligible(code)` for such a race before it tries to open clean data, so every tool and endpoint (state, positions, compare, what-if, audit, ask) answers HTTP 422 with the code, and `/api/ask` refuses before any tool call or model call. The race picker uses the same method, so it shows the same code. A race in no source stays `INVALID_ARGUMENT`; `check_season` and `check_holdout` still come first.
- **Difference to a refused race that has a folder.** What-if and the audit answer 200 with a refusal status for those (the backend reads the folder); with no folder they answer 422 with the code, like the other endpoints.
- **Clean clone.** `reports/` and `data/` are gitignored, so verdicts exist only after a person runs `make coverage` (writes `reports/coverage.json`) or the pipeline (writes the status and eligibility files). With none present the old behaviour stands.

### D74 Time-to-first-token target (Track A, A6 step 4)

Scope: Track A. Decided by Neeti, 4 Dec 2026, on the A6 benchmark (`reports/ledger.json`, 36 provisional cases, 3 runs per row, host GPU).

- **Decision.** The target of 1.5 s (`ttft_target_s` in `config/models.yaml`) stays as the **warm-path target on the GPU**. It is not met on the cold path or on the sealed CPU container, and both are reported separately in the handover instead of loosening the target.
- **Measured.** Mean time to first token on the last full run: qwen2.5:3b 2.1 s, qwen2.5:7b 2.7 s, gpt-6-luna 1.4 s (unsealed benchmark profile only). Earlier runs: warm prefix cache about 0.2 s, cold prefill 5 to 16 s. Sealed CPU container (3B): cold answer about 62 s, warm 3 to 14 s, warm time to first token 1.2 to 11 s.
- **How to apply.** The runbook says to warm the model with one question before the demo. A missed target is reported as missed.

### D75 F1 branding in the World's UI

The World is a local, non-commercial demo, so its menus, HUD and results may use real F1 team names, driver names, codes, numbers, team colours and "F1"/"Grand Prix" wording. They come from a display-only map (`world/src/data/team-looks.ts`) over the field's fictional names, so the field data, run ids and race hashes do not change. Logo and photo artwork appears only from files the owner puts in `world/public/brand/`. Asset licences (D41) still decide which models, liveries and textures the World may carry. Decided by Parth on 2 December 2026. Replaces the branding half of invariant 12. Scope: Track B, World UI. Renumbered from D47 on 4 December 2026, because D47 is Track A's plan-review decision (D47 to D55).

### D76 The gate, the deliberate break and the freeze check, as built (Track A, A7)

Scope: Track A. Changes behaviour and a threshold rule, so it is recorded.

- **`config/gate.yaml`** holds every metric with the plan's target copied unchanged, `needs_data` for those that read `reports/`, the FastF1 cache or the bench, and the break and holdout settings. `make gate` exits 1 on any MISSED metric, and on an UNMEASURED one unless it is marked `needs_data`; `GATE_ARGS=--strict` fails on those too and is the freeze run. A pytest metric that ran fewer than `min_tests` tests is UNMEASURED, so an empty selection cannot pass. Targets still to be confirmed or adjusted by the owner after the baseline (H8) are changed only in this file, before the freeze, with an entry here.
- **`make gate-break`** copies the paths named in `gate_break.copy` to a new temp directory, checks that `parc` imports from the copy, runs the leak tests there unbroken (control, must pass), plants the regression (the cut filter removed in `RaceStore.table`), and requires them to fail. Exit 1 means caught, 0 not caught, 3 setup error or crash. CI requires exactly 1 (a bare `! make gate-break` would also pass on 3). It runs a quick subset of the leak tests by default (about three minutes); `GATE_BREAK_ARGS=--full` runs the whole selection.
- **Freeze check** (`scripts/freeze_lib.py`, standard library only): `--holdout` and `make eval-holdout` refuse unless `docs/FREEZE.md` records `gate_yaml_sha256` and `comparison_rule_sha256` and both match the files. The plan names the gate hash; the comparison-rule hash is added because the A2b header says the freeze records it. Hashes are taken over LF-normalised bytes (the working tree is CRLF on Windows). `make eval-holdout` creates `reports/holdout.lock` exclusively before anything runs, so a crash still uses up the run; a person who deletes the lock records why here. `holdout.steps` in `gate.yaml` lists the commands that score the 2025 races; none exist yet and none can be added after the freeze.
- **Dependency audit:** `scripts/audit_check.py` fails on a pip-audit or `npm audit --omit=dev` finding unless a line `ACCEPTED-VULN: <id> <reason>` in this file accepts its id.

### D77 H8 signed-metric targets confirmed; two misses accepted (Track A, A7)

Scope: Track A. Decided by Neeti, 4 Dec 2026. Changes how the gate treats a named miss, so it is recorded.

- **Decision.** All 18 targets of `config/gate.yaml` are confirmed unchanged against the 2022 to 2024 baselines (H8). 16 are met. Two are missed and accepted as reported misses. They are not loosened.
- **RAG nDCG@10 (hybrid).** 0.761 against a target of 0.80 (source `eval/rag_errors.md`).
- **Local-model time to first token.** 2.09 s against a target of 1.5 s (source `reports/ledger.json`). D74 keeps 1.5 s as the warm-GPU target.
- **How the gate treats them.** A metric may carry `accepted_miss: D77` in `config/gate.yaml`. It is still measured, still printed, listed in the summary as "MISSED (accepted, D77)" and recorded under `accepted_misses` in `reports/eval_summary.json`. It does not fail `make gate`, with or without `--strict`. A miss without the field still fails. An id with no `### D<n>` heading in this file fails the gate. On a metric that is not missed the field is ignored and a warning is printed. Only `rag_ndcg_at_10` and `ttft_local_s` carry it, and a target is never changed to get a gate through.
- **Review-driven behaviour changes of A7.**
  - `make eval-holdout` and `scripts/write_freeze.py` refuse while `holdout.steps` in `config/gate.yaml` is empty, so a run that would score no 2025 race cannot use up the one run.
  - `reports/holdout.lock` is tracked, so a clone keeps it. `make eval-holdout` also refuses if `reports/holdout.json` exists.
  - The freeze also hashes `params.yaml` and `config/strategy.yaml`, besides `config/gate.yaml` and `docs/COMPARISON_RULE.md`. `make eval-holdout` requires HEAD to equal the freeze commit.
  - The publication manifest labels hindsight blocks `ex_post`. Its `manifest_modes` are `ex_ante`, `ex_post`, `integrity` and `race_level`.
  - Coverage quarantines a race whose leak check fails.
  - A query of over 2000 characters (`ASSUMED`) is `INVALID_ARGUMENT`.
  - Scope text is normalised (NFKC, format characters, lookalike letters) before the rule-write check.
  - The number guard reads full-width digits and punctuation as ASCII.

### D78 The Pit Wall Replay's track replay is drawn in three.js; its style follows the front-door site (Track A, A5)

Scope: Track A, `ui/` and the race-state view. Adds a dependency and changes an API payload, so it is recorded. Decided by Neeti on 4 December 2026. The Track A / Track B split below is proposed and waits for Parth's agreement.

- **Dependency.** `three` 0.187.0 (and `@types/three` 0.187.0), the version the front-door site (`site/`) already uses, so both pages share one renderer and one visual language. Fonts are bundled with `@fontsource` (Chakra Petch, Share Tech Mono, Inter), never fetched at run time, so the sealed stack (D51) still needs no egress.
- **What changes.** Only the track replay moves from 2D Plotly to a three.js scene: the track drawn with its elevation, cars as generic primitives in the neutral driver palette (`ui/src/palette.ts`), each with a short trail, driven by the existing lap clock, with a toggle between the 3D view and a plan view. The gap, stint and pace charts stay 2D in Plotly, as the plan names. The UI still computes no numbers: every shown value comes from the API with its evidence tag and mode. Placing a car at the height of the nearest outline point is drawing, not a shown figure.
- **API.** The race state's `track_outline.outline` gains a third column, `z_m` (FastF1 position Z, tenths of a metre to metres, `MEASURED`), from the clean `track_outline` table. A store built before this change has no `z_m`; the API then sends `columns: ["x_m", "y_m"]` as before and the UI shows the plan view only. A data rebuild is needed for the 3D view to have height.
- **Split with Track B (D19).** The World stays the 3D view of a simulated race. Track A's scene is a replay of measured position samples over a measured outline: no car model, no physics, no World assets, no branding (invariant 12; D75 applies to the World's UI only). Neither track imports the other's code; the site and the dashboard only share a version number and a style.
- **Amendment, 5 December 2026 (Neeti approved the glass prototype).** The dashboard is rebuilt around one full-screen track scene. Style: the front-door site's (black page `#030507`, Chakra Petch and Share Tech Mono only, hairlines, one floating glass navigation pill, glass panels), with Neeti's mood-board colours as the only accents: periwinkle (Neon Navy) for navigation and selection, raspberry (Red Inferno) for the live cut, playback and primary actions, satin green (Pine Grove) for model output. Sector lights use the same three. The track is lit by sector in the manner of formulanights.com (implemented independently from its author's public write-up); cars are glowing orbs in the neutral driver palette, never team colours. Layout: the scene stays fixed behind the page in Replay and scrolling only scrolls; the timing tower is pinned left and collapsed by default; the Auditor is a right drawer opened from a large Ask control; the other modes keep the race as a mini player with working playback. No content of the earlier dashboard is dropped; secondary sections are collapsible. Backend changes are limited to data the frontend needs and the API did not return: the race state's `track_outline` gains the sector ends on the outline and a pit-lane polyline, both derived only from samples at or before the cut, both `INFERRED`, and both null when the data cannot give them (the scene then draws one colour and no pit lane; it never divides the outline itself).

### D79 Ask and what-if explanations use the OpenAI API model for the demo; the sealed local stack stays (Track A, post-A7)

Scope: Track A, the API's `/api/ask` and the tool server's rules playbook. Changes A6's default for the demo run, so it is recorded. Decided by Neeti on 5 December 2026. Parth to note.

- **Decision.** The API runs Ask with the `api` model in `config/models.yaml` (`PARC_LLM_MODEL=api`, set in `.claude/launch.json` for `parc-api`), because it scored better in `make bench`.
- **What leaves the machine.** The question text and the tool payloads (public timing data and simulation outputs, no private data) are sent to the provider. Free text typed into the question box also leaves, so the demo should not take personal data.
- **What does not change.** The number guard, cut guard, scope guard and refusals are unchanged. Every number still comes from the simulator or the tools, and the model's text still goes through `find_unsourced_numbers`.
- **Where the key lives.** Only in the git-ignored `.env`, read by `load_api_key` in `parc.agent.llm`. The tool server inherits `OPENAI_API_KEY` (and nothing else non-PARC) so the rules playbook can call the model. If no key is found, `/api/ask` answers `UNAVAILABLE`, as with no model.
- **The sealed profile stays.** `make seal-check` and the `local_3b` and `local_7b` profiles remain. `PARC_LLM_MODEL=local_7b` selects the sealed local model and is also the fallback without network. The plan's sealed claim (A6, D51) holds for the sealed profile; the demo run is not sealed.

### D79 SQLite remains the v1 platform store

Scope: `platform/`. Keep SQLite for the single-instance local portal and its run registry. The versioned SQL migrations remain portable, but the service does not need a shared database while there is one platform process and one local operator. Revisit PostgreSQL when multiple platform instances or shared multi-user writes are required; that change must include driver/configuration work, migration rehearsal and concurrency tests. Artifact payloads remain files under the configured outputs root, with checksums and manifest rows in SQLite.

### D80 The Lab workspace is independent of measured-data services

Scope: Track B Lab workspace and platform. The Lab may generate, register, browse and use its own synthetic/modelled results and World simulation results without Track A or measured data being online. Measured data is an optional comparison/calibration source and crosses into Track B only through Track A's published interface. The first workspace combines a generated read-only historical catalog with platform-registered runs and their checksummed artifacts; artifact promotion into a curated dataset requires a validated dataset manifest and explicit units/provenance. Neither missing catalog data nor missing measured data is presented as a successful empty import.

### D81 The 2025 holdout is redone with per-race eligibility; the first run is recorded as incomplete (Track A, A7)

Scope: Track A's holdout (PLAN_TRACK_A.md A7; D48). Decided by Neeti on 6 December 2026. Parth to note.

- **The first run.** `make eval-holdout` at commit `60fb008` (freeze written 5 December 2026) ran all 120 pipeline steps without failure and built 24 eligibility records for 2025. No metric scored the 2025 races: `eligibility_agreement_pct` reads the 2022 to 2024 coverage report, and the other gate metrics are repository-wide. Its 16 MET and 2 MISSED lines are therefore not 2025 results. The lock is spent. Its files are kept under `reports/holdout_run1/`.
- **The redo.** The holdout runs `python -m parc.data.coverage --holdout` as its last step. That path refuses unless `docs/FREEZE.md` exists, scores 2025 only, and writes `reports/holdout_coverage.json` with each race and the pooled agreement. The new gate metric `holdout_eligibility_agreement_pct` reads its pooled figure. The 2022 to 2024 coverage run is unchanged and still refuses 2025.
- **Not in this holdout.** Decision-direction checks (no code exists, and no 2025 cases are written) and strategy accuracy. Neither is reported as a 2025 result. Each needs its own task and, if it is to be frozen, a further holdout.
- **The 2025 expectations.** The 24 rows in `eval/eligibility_expectations.yaml` are committed in the same change, so the holdout's expectations are in git. They were drafted from Wikipedia race articles and reviewed by Neeti line by line. Several flags rest on article summaries rather than verbatim text; the notes say which. Austria's aborted start is not counted as shortened, following the file's rule.
- **Superseded.** The freeze at `60fb008` is replaced by a new `docs/FREEZE.md` written at the commit that carries this change. The old file remains in git history.
- **Not included.** The `parc.data.quality` empty-table change is parked in `git stash`, not in the frozen code. Whether 2025 needs it is open.
- **Result (redo, run at commit `0f7d773`, `reports/holdout.json`).** All 121 steps succeeded. 2025 eligibility, per race and pooled (`reports/holdout_coverage.json`): 24 races, 21 built, 3 refused (Australia, Silverstone and Spa, wet tyres), no errors; 24 of 24 agree with the expectations; pooled agreement 100%. The check compares verdicts, not reasons: Miami, Montreal and Marina Bay were built with `rain_on_slicks` against dry expectations and pass. Two repository-wide gate lines are MISSED and accepted under D77 (`rag_ndcg_at_10`, `ttft_local_s`). Neither is a 2025 result.
- **Closed.** The holdout as planned is not complete. Decision-direction and strategy accuracy on 2025 were not measured, and no 2025 cases or metric exist for them. Measuring them needs a new freeze and a new decision. The lock is written, so 2025 cannot be re-run under this freeze.

### D82 The front door is a night lap of Shanghai in a liveried FW19

Scope: Track B, `night-lap/` (formerly `portal/`) only. Decided by Parth on 7 December 2026.

- **Decision.** The portal's landing page is a scroll-driven night lap of the Shanghai International Circuit, with stops at the Pit Wall, the World and Halo Spark. The car is the 1997 Williams FW19 with its livery, sponsor marks and the circuit's sponsor hoardings, from two CC BY 4.0 Sketchfab models by Dave Love, credited on the page and in `portal/public/models/README.md`.
- **Invariant 12.** This is an exception for the front door only, in the same spirit as D75: the World keeps its generic 2026 body and its fictional field data, and no branding passes from the portal into the World, the Lab or Track A's dashboard.
- **Changed from the sources.** The FW19's tobacco wordmarks are painted out, because tobacco advertising is restricted. The circuit is cut down to road, kerbs, barriers, stands, buildings and some hoardings, relit, and its centre line traced (5416 m against the official 5451 m). The models are built by `portal/scripts/build_night_models.sh` from the owner's copies and are not committed.
- **The night.** The Chinese Grand Prix is a day race. The night is the page's own look, said so in its credits.
- **No numbers.** The page shows turn names and lap progress only, with no simulator or timing figures.

## Build log

One line per entry: date, task, choice.

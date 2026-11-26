# PLAN.md: Parc Fermé Track B, the simulated World and its Lab

**Date:** 25 November 2026
**Owner:** Parth (Track B: simulation)
**Scope:** Track B only (D22). Track A, Neeti's telemetry and real-race investigation, keeps its own plan, `PLAN_TRACK_A.md`, and build prompt, `BUILD_PROMPT_TRACK_A.md`; nothing here copies, edits or sequences it. [`docs/OWNERSHIP.md`](docs/OWNERSHIP.md) divides the work and names the two interfaces where the tracks meet.

**Precedence when documents disagree:** `CLAUDE.md` invariants, then this plan, then [`docs/DECISIONS.md`](docs/DECISIONS.md), then [`docs/HLD.md`](docs/HLD.md) and [`docs/LLD.md`](docs/LLD.md), then the frozen [`docs/MATHEMATICAL_MODEL.md`](docs/MATHEMATICAL_MODEL.md). A disagreement is a bug: stop and record the fix as a decision.

## 0. Goal

Build Parc Fermé's simulation side as a reproducible motorsport engineering system: a full-physics simulated 2026 World, a fast optimisation and strategy Lab, one engine-neutral run platform, and later a bridge that explains the difference between the simulated World and the real races Track A publishes.

A run is started by a person or an agent through the same control plane. It is stored with its inputs, engine version, configuration hashes, seeds, solver settings, provenance, outputs and validation report. Lab finalists are replayed in the World, which has the last word inside the simulated world.

## 1. The World in one page

The World is a fork of LibreCorsa at commit `70b4bf7` (MIT), kept in `world/` and never merged with newer upstream code, which has been AGPL-3.0 since 15 November 2026 (D13). It is TypeScript on Node 22. As described by its authors, and to be verified line by line against the pinned source at W1 (D29), it steps a 6-degree-of-freedom car at 500 Hz with thermal tyres (slip, load, tread and carcass temperature, pressure, wear), ride-height-sensitive aero with active modes and dirty air, suspension, brakes, a differential, a powertrain with an MGU-K and battery, AI drivers and racecraft. It is playable.

What it lacks, and Track B adds: the 2026 rules (W2), a 12-car field (D45) over full race distance with pit stops, tyre sets, the safety car and the VSC (W3), F1 circuits (W4), and a driver that follows an optimal line, speed and energy schedule from the Lab (W5).

```text
                  config/: dated 2026 rules, car, compounds, event, track, driver styles (hashed)
                                 |                                   |
   World (world/, TypeScript) ---+                                   +--- Lab (src/parc/lab, Python)
   500 Hz full physics, race control         -- exports -->          g-g-v envelope, traces, race tables
   12 cars, pits, tyre sets, SC/VSC          <-- plans ---           ideal line and speed, energy schedule,
   validates every plan; rejects illegal ones                         legal pit and compound plan
                                 |                                   |
                  run platform (src/parc/runs): one SimulationRequest and SimulationRun for every engine,
                  immutable artifacts, a run registry (W0)
                                 |
                  API, agents and the React front end (W8)
                                 |
                  bridge (src/parc/bridge, W9): Track A's publication in, StrategyBackend out
```

Every World or Lab number is `MODELLED`, with the caveat of its origin (D28), and is never evidence about real cars. The full system map, subsystem by subsystem, is [`docs/WORLD_OVERVIEW.md`](docs/WORLD_OVERVIEW.md); the source-traced physics specification is [`docs/WORLD_MODEL.md`](docs/WORLD_MODEL.md) (incomplete until W1 and W2); how the fork is brought in and patched is [`docs/WORLD_INTEGRATION.md`](docs/WORLD_INTEGRATION.md); the Lab's executable mathematics is [`docs/LAB_MATHEMATICS.md`](docs/LAB_MATHEMATICS.md).

## 2. Non-negotiable architecture

1. **The World owns transient physics.** No second transient tyre, suspension, rigid-body or aero model in Python (D26).
2. **The Lab owns reduced optimisation and search.** Quasi-steady lap solving, optimal control, energy-schedule optimisation, reduced pace response and vectorised Monte Carlo strategy search, each labelled with its fidelity (D21).
3. **One run platform.** One request and result lifecycle, run registry and artifact store across World, Lab, calibration and investigation jobs (D24).
4. **One canonical configuration family.** Dated rules, car, compounds, event, track and driver styles are versioned and hashed; no physics or rule value is a constant in code (D25, D27).
5. **No telemetry dependency in Part 1.** W0 to W8 run on the World and synthetic scenarios only. Track A's publication is read only at W9.
6. **No silent repair.** Invalid configuration, mismatched hashes, illegal tyre inventory, an illegal plan or an unsupported condition fails with an explicit reason.
7. **Evidence before expansion.** A new engine or system needs a test and a gate. RL, CFD, Rust and distributed infrastructure are not introduced speculatively.

## 3. Ownership boundary

Track B builds:

- the World fork and its extensions: rules, race weekend, track packs;
- the Python Lab: optimal control, reduced pace and strategy models and their evaluation;
- shared simulation contracts, run orchestration, the run registry and the artifact store;
- the simulation API, tools, agents and the simulation-facing front end;
- the bridge: calibration and sim-versus-real investigation over Track A's publication, and a `StrategyBackend` that lets Track A's what-if engine call Parc Fermé simulations.

Track A is an independent producer with its own plan, milestones, code and design. Track B never implements its acquisition, reconstruction, estimators, replay, retrieval or agent, never imports its code, and never fetches raw real-world data. It reaches Track A at two points only (D38): the versioned publication bundle (`docs/LLD.md` section 12) and Track A's `StrategyBackend` protocol in `src/parc/strategy/protocol.py`, frozen when Track A's task A2 merges. Shared types (`Cut`, provenance labels, figures) are built once by Track A in its task A1 and adopted by Track B at W0 (D36). World traces may be given to Track A to test an estimator, never to tune one.

## 4. Target stack

| Area | Baseline |
|---|---|
| World | TypeScript; Node 22 as the source-compatibility pin for `70b4bf7` (D33); inherited LibreCorsa, Next.js, React and Three.js |
| Lab | Python 3.11, the repository pin shared with Track A, also tested on 3.13 (D33); `uv`; NumPy, Pydantic v2, PyYAML now; SciPy, PyArrow and pandas when a phase needs them |
| Optimal control | CasADi with IPOPT; solver and options pinned in each run manifest |
| Contracts | JSON Schema as the canonical source; TypeScript and Pydantic models generated from it or checked against it |
| Files | Parquet for tables and traces; JSON for manifests, configuration and small arrays; NPZ for dense arrays where useful |
| Analytics | DuckDB over Parquet; never the run database |
| API | FastAPI with Pydantic v2 |
| Storage | local content-addressed artifacts and SQLite run metadata; PostgreSQL, object storage and a durable queue only when measured load needs them (D32) |
| Front end | React: the strategy cockpit in `web/` and the World's own viewer; whether they become one application is decided at W8 (D34) |
| Tests | pytest, Hypothesis, Vitest, Playwright, schema contract tests, the inherited `npm run verify` |
| Quality | GitHub Actions, lockfiles, Ruff, a type checker, ESLint, strict TypeScript, dependency and licence audit |

## 5. Where Track B starts (25 November 2026)

The executable Lab foundation is in the repository as `src/parc/lab/`, with its tests in `tests/lab/` and its configuration in `config/rules/2026/` and `config/lab/`. It holds the dated 2026 ERS-K rules, the battery ledger, the g-g-v envelope contract, the fixed-line quasi-steady solver, the CasADi energy optimal-control problem, a free-trajectory solver, the reduced pace model and a baseline race and strategy search. All of it runs on a synthetic envelope and is labelled `SYNTHETIC_DEMO_ONLY`. `make lab-verify` runs its 46 tests, Ruff, the synthetic demo and the architecture checks ([`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) has the latest output). The World source is not in the repository yet; every World gate below is open. A review on 25 November found defects in the race surrogate and the energy optimiser, and a solver whose documents and code name different integrators; [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) lists them, and W0 fixes them first (D44).

## 6. Build milestones

The phases below are Track B's only build order. Each is written task by task when it starts, using the archived task specifications that section 9 maps to it, and closes on a gate that could fail.

### W0: repository, fork and reproducible execution foundation

**Build**

- Inspect the repository, `git status`, uncommitted work and package boundaries before changing files.
- Then, before any World work, the Lab hygiene task (D44) on the defects listed in [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md): charge a pit stop under the race-control state of the lap the car pits on (the stop-lap convention of `docs/LLD.md` section 5.5); let the one-stop search skip only an illegal plan, recording why, and stop on any other error; give the deployment optimiser a charge-sustaining end condition; make the quasi-steady solver's code and documents name the same integrator and step, settling D09's integrator in the same task; add a grid-convergence test. The person commits the working tree before this task starts.
- Fetch LibreCorsa at exactly `70b4bf7`; verify the full SHA, the licence and every asset notice. Keep the MIT licence and asset terms; carry only RISE Motordrome and the 2026 prototype body (D13). Never merge later AGPL code. Bring it in as a plain snapshot of that commit, not a fork that tracks upstream, and write `world/UPSTREAM.md` and `world/ASSETS.md`. Of the car, carry the body and its steering wheel only, never its liveries, sound or tyre art (D41; [`docs/WORLD_INTEGRATION.md`](docs/WORLD_INTEGRATION.md)).
- Populate `world/` from that commit; run `npm ci`, the inherited `npm run verify` and the headless RISE Motordrome race before any patch.
- Write an interface map of headless execution, simulation state, race data, driver control and output format.
- Adopt `parc.core` (`Cut`, provenance, figures) from Track A's task A1 once it is merged; until then the Lab keeps its local contract models and never forks the shared ones (D36).
- Create `src/parc/runs/` (`SimulationRequest`, `SimulationRun`, engine protocols, a local run store with atomic content-hashed artifacts and SQLite metadata) and `src/parc/world/`, and claim them in `docs/OWNERSHIP.md`. The JSON Schema location is `contracts/jsonschema/v1/`.
- Implement a thin `WorldEngineAdapter` that starts only an allowlisted headless command and captures logs and results. It rewrites no physics.
- Run one deterministic race through the orchestrator and persist its full manifest and output.
- Benchmark one car and the inherited maximum: runtime, memory, trace volume, deterministic replay, and full-physics races per minute. The full-distance 12-car benchmark waits for W3.

**Tests first**

- the same commit, configuration and seed produce the same race within a documented same-platform tolerance;
- an invalid or missing hash is rejected;
- a completed run needs all its artifacts and a passing validator;
- a failure or timeout keeps its logs and can never become `COMPLETED`;
- a stop on lap N costs the reduced pit loss when lap N is under a safety car, and the green loss when only lap N + 1 is;
- an error while scoring a candidate is raised; an illegal candidate is skipped with its reason;
- the quasi-steady lap time changes by less than 0.05 % when Δs is halved (the halving test of `docs/MATHEMATICAL_MODEL.md` section 5);
- a charge-sustaining deployment schedule ends the lap with the energy it started with;
- the SHA and `LICENSE` hash in `world/UPSTREAM.md` match the tree, and every file under `world/public/` has a row in `world/ASSETS.md`;
- a headless World run makes no network request;
- artifact writes are atomic and content hashes verify.

**Exit gate.** One pinned headless race is reproducible and stored; the inherited verification stays green; throughput is measured. No claim of full-distance readiness. The Lab hygiene task is merged, and `world/UPSTREAM.md` and `world/ASSETS.md` match the tree.

### W1: World source audit, export contract and physics provenance

**Build**

- Complete `docs/WORLD_MODEL.md` from the pinned source: frames, units, state variables, equations, integration, update order, clamps, parameters, source files and tests (D29).
- Add World exporters for lap, sector, pit, status, interval, grid, weather, high-rate traces and g-g-v envelopes. The race tables follow the archived plan's Task 5 schema, so one race-table schema serves World and real races (D20).
- Add canonical JSON Schemas with TypeScript and Pydantic validation. Export metadata carries the World commit, car, rule and track hashes, the seed, the timestep and the schema version.
- Write the World–Lab conventions of `docs/LLD.md` section 5.5 from the pinned source (units, distance, which lap carries a stop, pit-loss timing, race-control state per lap, energy accounting, what resets when) and carry their version in every export, so a World number and a Lab number are compared only when they measure the same thing (D42).
- Keep high-rate traces; downsampled traces shaped like the public `car_data` and `location` channels are separate derived artifacts (D20).
- Add `MODELLED`, origin and caveat fields, so World figures can never be pooled with real measurements by accident (D28).
- Define the context keys for g-g-v extraction (track, car, compound, temperature, setup, aero mode, dry). A context-free envelope is allowed only when documented as conservative.

**Tests first**

- World output parses through the Python schema;
- mixed World commits or configuration hashes are rejected;
- time and distance are monotonic; lap, grid and trace keys are unique;
- unit and range checks;
- a conventions fixture (one stop, one lap, one energy ledger) reads the same in TypeScript and Python;
- g-g-v shape, finite values and the expected monotonic capacity properties.

**Exit gate.** One complete World race export and one g-g-v export pass cross-language contract validation. `WORLD_MODEL.md` has a source-backed entry for each active subsystem or marks each detail unverified. The conventions are written and tested on both sides.

### W2: rule-correct 2026 vehicle and energy configuration

**Build**

- Extend the dated rules bundle in `config/rules/2026/` from the primary FIA documents and event overrides (D27), and make the World read it.
- Apply the corrections of `docs/MATHEMATICAL_MODEL.md` section 10 in D15's order: the C5.2.8 ERS-K curves for normal, Overtake and restricted-sector running; recharge per lap (C5.2.10); fuel as energy flow (C5.2.3 to C5.2.5); mass (C4.1); five dry compounds; the Lab's deployment schedule. Verify each against the FIA text before freezing it.
- Enforce the 350 kW machine ceiling, 500 Nm MGU-K torque, the 4 MJ store window, the per-lap recharge ceilings and the event and qualifying exceptions.
- Enforce fuel-energy flow and partial-load limits, with the fuel's lower heating value configured before conversion to mass flow.
- Model mass components and fuel mass explicitly; separate minimum regulatory mass from operating mass; the indicative 70 kg fuel load is a target, not a regulation.
- Add C1 to C5 as modelled compound definitions with three nominated per event; their coefficients are synthetic model parameters, not Pirelli data.
- Keep every rule and configuration value outside code and hash it into each run.
- Close the base layer with a one-lap Lab–World agreement on RISE Motordrome (D43): one pinned car, rules version and World lap, and the Lab's prediction of the same lap from the World's g-g-v export and the line the World drove. The conventions checks must agree to numerical tolerance: the Lab's battery ledger, replayed on the World's deploy and harvest trace, reproduces the World's energy-store trace, and the lap's distance matches the track length. The model gap in lap time, speed profile and energy state, quasi-steady against full physics, and the runtime of each are reported, not tuned.

**Tests first**

- exact boundary sweeps at every ERS breakpoint, sector and operating mode;
- no deployment, torque, energy-window or recharge violation at any simulation step;
- an energy-conservation residual within the configured tolerance;
- fuel-flow and mass-decrease consistency;
- ruleset effective-date and event-override tests;
- the Lab's battery ledger replayed on one World lap stays within the configured energy tolerance of the World's store trace;
- a full-race rule audit with zero violations.

**Exit gate.** A full World race completes with zero power-unit or rule violations. An open FIA interpretation blocks only the affected mode or event and is labelled `OPEN`; it is never guessed. The one-lap agreement report is written and its conventions checks pass.

### W3: full race weekend and a 12-car World

**Build**

- Keep the field at 12 (D45); any later increase first audits every dependent array, the collision broad-phase, racecraft, the viewer and the serializers (D30).
- Add full race distance, grid and starting order, fuel state, the pit lane, pit speed control, stationary tyre service, release and rejoin, and measured pit loss.
- Add per-driver tyre-set inventory and usage state, with the standard allocation and event rules configured from their sources (D17).
- Candidates receive each driver's actual set IDs and the mandatory-compound rules; the World validates legality last (D23).
- Add safety-car and VSC state machines: bunching and delta control, changed pit loss, restart and reordering.
- Add incident and driver-error processes on named random streams, keeping a deterministic ideal-driver mode for baselines.
- Return `UNSUPPORTED` for wet and red-flag states (CLAUDE.md invariant 10).

**Tests first**

- 12 unique drivers and grid positions survive from start to finish in the outputs and the viewer;
- no driver uses an unavailable or over-allocated tyre set;
- two-compound and mandatory-compound legality;
- pit-lane speed and pit-loss decomposition;
- safety-car and VSC enter, hold, exit and restart transitions;
- the same seed gives the same event sequence;
- a full-distance 12-car dry race with pit stops passes a race-control audit.

**Exit gate.** A 12-car full-distance dry race with legal pit stops runs headless and writes complete exports; the race-control state machine is covered by tests.

### W4: F1 track packs and geometry pipeline

**Build**

- Pin a TUMFTM racetrack-database revision, keep its LGPL notices, and use only geometries cleared for use (D16).
- Implement a track generator that writes the World's `track_data.json` and a collider mesh.
- Add circuit metadata, centreline, widths and boundaries, sectors, pit lane with entry and exit, and speed traps.
- Take elevation from a published track model when one exists; otherwise flatten with an explicit `flat_elevation=true` caveat. Banking unavailable is zero with a note; kerbs and run-off are placed by rule and labelled approximate.
- Benchmark set: RISE Motordrome, Monza, Silverstone, Spa-Francorchamps, Catalunya and the Red Bull Ring. Monaco waits for permitted geometry.

**Tests first**

- a closed, non-self-intersecting lap line;
- lap length within 1 % of the official length;
- pit-lane entry and exit topology and the speed-limit segment;
- valid sectors and coordinate frame;
- the AI completes a clean lap on every enabled circuit;
- a licence and source manifest for every asset.

**Exit gate.** Every enabled benchmark circuit passes the geometry, length, licence and clean-lap checks.

### W5: ideal driver and control optimisation

**Build**

- Consume the World's g-g-v export: the fixed-line quasi-steady solver with cyclic forward-drive and backward-brake passes, Heun in squared speed (already in the Lab on the synthetic envelope).
- Implement the 2D free-trajectory quasi-steady optimal-control solver in CasADi with IPOPT: path, speed and longitudinal and energy controls, with track-boundary and g-g-v constraints (D14).
- Move to 3D once a track pack carries elevation and the formulation supports it.
- Define the styles (qualifying, race pace, tyre saving, energy saving, attack, defend) as objectives or constraints, never as lap-time offsets.
- Build the World adapter for reference line, speed and energy schedule; if the World has no direct target input, add the smallest isolated hook.
- Register a convergence and controller-tracking study and freeze W5's tolerances before reporting any ideal-lap result (D31).

**Tests first**

- the quasi-steady solver against closed-form straight and skidpad cases and a mesh-refinement oracle;
- no lateral or longitudinal envelope violation;
- several optimal-control initialisations and mesh convergence;
- a feasible plan is accepted by the World;
- World path and speed tracking errors and the lap-time gap are reported separately;
- a race-pace energy schedule is charge-sustaining over the lap; only a qualifying lap may end with less energy than it started with (D44);
- a plan whose hashes do not match the World configuration is rejected.

**Exit gate.** A solver candidate is driven in the World and its path, speed and lap-time tolerances pass the frozen study. It is called an accepted ideal-driver solution, not a proven global optimum.

### W6: Lab pace model, race strategy search and World regret (Part 1 core)

**Build**

- Generate a World experiment corpus with controlled one-factor and combined sweeps: fuel only, wear only, thermal only, compound, energy, pit loss, safety car and VSC, traffic and driver error.
- Fit the reduced pace and tyre response models on World runs, keeping the wear and fuel identifiability warning, robust residuals and the prior-dominance report (archived Tasks 8 and 9; D01 to D05).
- Implement the vectorised full-field Lab race surrogate on World-derived parameters (archived Task 10).
- Enumerate legal candidates from actual tyre-set inventory, with pit, compound, safety-car, VSC, passing and traffic effects the World supports (archived Task 11; D23).
- Use common random numbers and paired comparisons; report expected points and time, win probability, regret, uncertainty and "too close to call" (archived Tasks 12 and 13; D07, D08).
- Re-run the top candidates in the World over held-out seeds (D17).
- Freeze the train, validation and test split of World seeds and circuits before fitting and check it with `check_disjoint`; never split randomly by lap (D18). `check_disjoint` comes from `parc.core` if Track A's task A1 provides it; otherwise Track B writes one in `parc.runs` for World seeds and circuits, and moving it into `parc.core` is agreed with Track A (D36).

**Tests first**

- recovery on an independent synthetic generator (the archived Task 5 race stays the unit-test fixture);
- a one-stop analytic oracle in a restricted case with no traffic and no safety car;
- held-out World seed prediction and ranking;
- inventory and legality cross-checked between Lab and World;
- paired Monte Carlo standard-error coverage and seed repeatability;
- strategy regret on same-seed counterfactual World re-runs;
- Lab rankings against World rankings, with a disagreement threshold and a diagnostic report.

**Exit gate.** On held-out World seeds, the Lab's ranking and regret meet the criterion declared before the run. If they do not, report the failure and narrow the Lab model's validity envelope; never tune on the held-out set.

### W7: multi-lap tyre, energy and driving-style depth

**Build**

- Add reduced thermal and wear transitions fitted only from World experiments; no second transient tyre model (D26).
- Add multi-lap tyre-temperature and wear optimal control and per-lap energy balance.
- Add a segment-level deployment and harvest optimal-control problem on World-derived seconds-per-MJ sensitivities.
- Add style trade-offs and stochastic driver-error models; drivers stay fictional and styles stay mathematical (CLAUDE.md invariant 11).
- Add 3D free trajectories on elevation-enabled circuits if W5's validation supports them.
- Add stochastic strategy scenarios for incidents, neutralisations and traffic.
- Compare rule-based and optimal-control deployment policies on the same car (HLD section 14); a learned policy comes only after this phase's contracts are stable.

**Tests first**

- style ordering under controlled conditions;
- more grip or power never worsens an unconstrained ideal lap;
- a heavier otherwise identical car never improves it;
- a tyre-saving constraint reduces wear at a quantified time cost;
- a deployment schedule obeys the rule limits and energy conservation;
- the Lab's multi-lap prediction matches held-out World stint experiments.

**Exit gate.** Styles and multi-lap energy and tyre control are reproducible, the metamorphic tests pass, and held-out World response stays within the declared uncertainty.

### W8: run-driven agents, strategy cockpit and World viewer

**Build**

- Expose every run type through FastAPI endpoints and engine-neutral typed tools.
- Agents start World or Lab runs, inspect manifests, compare candidates, replay results and explain them (archived Tasks 14 to 18, re-specified on runs). Agents are read-only over car, rule and track configuration; only a person promotes a version.
- Build the strategy cockpit in React: the archived Tasks 19 (shell, chat, the team's working) and 20 (charts). Task 21 is replaced by the World's 3D view (D19).
- Decide here whether the cockpit and the World viewer become one browser application or stay two linked React applications (D34). Either way there is one physics renderer, and `web/` moves off Node 20 to a supported LTS.
- Show fidelity (World or Lab), seed, configuration, run status, provenance and caveat, result charts, trace selection, the race-control timeline and replay.
- Keep chat, strategy options, reviews and run history linked to persistent IDs.
- Show the caveat of each figure's origin (D28).
- Build the evaluation and the gate on run IDs (archived Tasks 22 and 23).

**Tests first**

- every button submits a typed action and shows the actual run result or status;
- agent tool outputs have capped payloads and carry provenance;
- no number written by a language model (CLAUDE.md invariants 1 and 2);
- a person can reproduce a displayed value from its run and artifact;
- the World viewer shows the same World run ID as the strategy panel;
- API and front-end integration tests cover failed and unsupported runs.

**Exit gate.** A person or an agent starts either engine, follows its progress, replays the stored output and can tell which fidelity produced every number.

### W9: sim-versus-real calibration, investigation and the Track A bridge (Part 2)

**Depends on:** Track A's versioned publication and its frozen `StrategyBackend` protocol. This phase does not implement or alter Track A's work.

**Build**

- Implement a read-only `TelemetryPublicationAdapter` over Track A's publication bundle; verify its manifests, quality flags, cuts, split hashes and rule-era metadata.
- Implement `ParcStrategyBackend` in `src/parc/bridge/`: Track A's `StrategyBackend` over the Lab and, for finalists, the World, registered so Track A's code never imports Track B (the mechanism is agreed with Track A at the time). Every result carries Track B's origin and caveat (D28, D38).
- Define an immutable `WorldComparisonCase` matching circuit, era, session, fuel, tyre and energy assumptions and the available context.
- Fit only on circuits declared for calibration and call `check_disjoint` before every fit and comparison (CLAUDE.md invariant 13).
- Calibrate versioned car, tyre, driver and rule parameters within declared physical bounds, reporting identifiability, priors and uncertainty; each calibration is a new candidate configuration hash, and a person approves promotion.
- Grade on untouched comparison circuits and races: lap, sector, stint, tyre, energy and position residuals and coverage (archived LLD section 5).
- Build residual attribution and missing-mechanism investigations (degradation, thermal response, dirty air, energy control, setup, geometry): a real race from Track A beside its World replay at the same cut, every difference explained by agents that only read tool outputs.
- Store every calibration, comparison and investigation as a `SimulationRun` with its source and model hashes.

**Tests first**

- overlap between calibration and comparison circuits hard-fails;
- any record after the cut is invisible;
- a calibration is reproducible from the publication hash and model version;
- changing the comparison set after results invalidates the evaluation declaration;
- promotion of a candidate configuration requires a person;
- `ParcStrategyBackend` passes Track A's protocol tests unchanged;
- results label measured, inferred and modelled figures separately;
- a residual finding includes its supporting segments, uncertainty and sources.

**Exit gate.** A complete sim-versus-real report is reproducible from its publication bundle, World run manifests, calibration bundle and frozen comparison split, and a what-if in Track A's product runs on Parc Fermé's backend. Remaining discrepancies are findings, not tuned away.

## 7. Completion

- **Base layer:** W0 to W2 (D43). Done when the pinned World and the Lab run through one versioned, deterministic contract that fixes units, distance and coordinate conventions, vehicle, tyre and energy accounting, race-control states and reset behaviour; every upstream file and asset has a recorded SHA, licence, date and attribution; executable checks exist for configuration reproducibility, split disjointness (`check_disjoint`) and number provenance; the Lab solvers' analytic, metamorphic and grid-convergence tests pass; a clean checkout reproduces the reference scenarios within documented tolerances; and the one-lap Lab–World report gives lap-time, speed-profile, energy-state and runtime errors. W5 starts only after a validation report names the exact commits, configurations and known limitations.
- **Part 1 core:** W0 to W6. The full-physics World, its exports, the rule-correct 2026 car, the race weekend, circuits, the ideal driver, and strategy ranking checked against World truth.
- **Part 1 depth and product:** W7 and W8. Multi-lap control, styles, agents and the front end.
- **Part 2:** W9. Calibration and investigation over Track A's publication, and Track B's `StrategyBackend`.
- **After the first complete model:** the accuracy roadmap, R0 to R10, in [`docs/ROADMAP.md`](docs/ROADMAP.md). It is not a build order for this plan; each R phase gets its own task list when it starts.

No phase is complete because code exists. It closes only when its gate has test output, configuration hashes, run IDs and a short report.

## 8. Quality gates

Every change that touches the World or the Lab runs the relevant set:

1. lint and type checks (`make lab-lint` today);
2. unit and property tests (`make lab-test` today);
3. schema and code-generation drift tests (from W1);
4. the inherited `npm run verify` for any World patch (from W0);
5. the synthetic full-pipeline test (`make lab-demo` today);
6. determinism and reproducibility where stochastic code changes;
7. configuration and licence audit where assets or rules change;
8. `make architecture` for any change to documents, ownership or package layout.

The release gate is a 12-car dry race with legal pit stops, complete exports, a deterministic same-seed replay and zero rule violations.

## 9. Archived tasks reused by each phase

The shared plan of 24 to 25 November is archived at [`docs/archive/PLAN-2026-11-25.md`](docs/archive/PLAN-2026-11-25.md). Its task texts are specifications to re-use, not a second build order; [`docs/TRACEABILITY.md`](docs/TRACEABILITY.md) says what changed in each.

| Phase | Archived tasks | Use |
|---|---|---|
| W0 | 1 to 4 | the run platform's store, atomic writes and hashing; `Cut` and core types come from Track A (D36) |
| W1 | 5 | the race-table schema the World writes |
| W2 | none | `docs/MATHEMATICAL_MODEL.md` section 10 and D15 |
| W5 | B1.1 | the lap solver of D09, now on the World's g-g-v envelope |
| W6 | 5, 8 to 13 | fixture, lap-time model, event models, race engine, candidates, reviews, measured accuracy, on World races; the World is a single 2026 era until W9, so archived Task 7's era handling is not needed before real races enter |
| W7 | B1.2 | the energy lab's deployment policies |
| W8 | 14 to 20, 22, 23 | agents, the React cockpit, evaluation, gate and CI; Task 21 replaced (D19) |
| W9 | archived LLD sections 5 to 8 | correlation, calibration and the sim-versus-real agents |

Archived Task 6 and its sub-tasks (real-data ingest, synthetic telemetry, real-lap reconstruction, the real-data split) are Track A's, or retired; Track B reads their successors only through the publication at W9.

## 10. Deferred

- Wet tyre physics and wet strategy, until a milestone defines the model and its tests.
- Red flags, until race control and the sporting rules for them are implemented and verified.
- RL policy training, until the deterministic simulator and the reward and observation contracts are stable.
- CFD, new aero, a new suspension or a new tyre model, unless a failing test shows the World is insufficient.
- Rust or native acceleration, until profiling shows a Lab hot path is CPU-bound.
- A distributed queue, cluster or observability stack, until measured throughput or concurrency needs it.
- Formula E and other series, as later model-only configurations.

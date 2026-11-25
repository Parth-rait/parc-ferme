# Parc Fermé — High-Level Design (HLD)

**Version:** 2.0  
**Date:** 25 November 2026  
**Status:** Authoritative design (decisions D13 to D40 in [`DECISIONS.md`](DECISIONS.md)). Replaces HLD v1, kept at [`archive/HLD-v1-2026-11-25.md`](archive/HLD-v1-2026-11-25.md). Statements about the World's internals stay provisional until [`WORLD_MODEL.md`](WORLD_MODEL.md) is completed from the pinned source at W1.

**Companion specifications:** [`WORLD_OVERVIEW.md`](WORLD_OVERVIEW.md) describes the World subsystems; [`WORLD_MODEL.md`](WORLD_MODEL.md) is the source-audit template; [`LLD.md`](LLD.md) defines contracts and implementation boundaries; [`../PLAN.md`](../PLAN.md) is Track B's build sequence (Parth). The frozen `MATHEMATICAL_MODEL.md` remains the reduced-model research reference; [`LAB_MATHEMATICS.md`](LAB_MATHEMATICS.md) is the executable Lab mathematics; [`OWNERSHIP.md`](OWNERSHIP.md) divides the work between Track A (Neeti) and Track B (Parth).

---

## 1. Product definition

Parc Fermé is a motorsport engineering and race-strategy system built around a reproducible simulated 2026 F1 world. It runs races, investigates why its own simulation differs from observed races, evaluates strategy choices under uncertainty, and explains the evidence behind each result. A human remains the final decision-maker.

The product has four connected capabilities:

1. **Build and run the World.** A playable, full-physics simulated racing world produces its own car states, tyre states, lap times, race control events and race outcomes.
2. **Search in the Lab.** Fast reduced-order solvers explore ideal driving, energy schedules, tyre plans and race strategy across many scenarios.
3. **Store and replay every run.** A run is reproducible from its request, engine version, configuration hashes, track, seed(s), solver settings and input artifacts.
4. **Compare the World with observed motorsport.** An independently produced telemetry publication is consumed through a strict interface. Calibration uses one pre-declared set of circuits; comparison uses a disjoint untouched set. The residual gap is investigated and explained, not hidden.

The simulation is not required to reproduce a proprietary real team's car. In Part 1, a simulated G-force is internally correct when it follows from the World car, tyres, track and driver inputs. World outputs are labelled modelled. Calibration and held-out comparison later quantify how the simulated World differs from reality.

### 1.1 Success criteria

Parc Fermé is working when it can:

- run a deterministic, repeatable full-distance race with a 22-car field;
- enforce the configured 2026 rules, event conditions, tyre allocations and race-control states;
- export complete, versioned race data and physically meaningful traces from the World;
- compute a g-g-v capability envelope from the World and use it in reduced Lab models;
- solve ideal-driver and energy-allocation problems, then verify candidate controls in World;
- search many strategy candidates quickly and replay the finalists in World;
- store all World, Lab, calibration and investigation runs with immutable manifests;
- compare simulated and observed outcomes on held-out circuits and explain systematic residuals;
- preserve provenance, uncertainty, costs, cuts, model versions and source references for every reported figure.

### 1.2 Users and questions

The primary user is a race or performance engineer, or a researcher, working after a session.

| Question | Answered by |
|---|---|
| "What happens to this strategy if the safety car comes out on lap 30?" | Lab strategy search, finalists replayed in the World |
| "What is the ideal lap here for this car and style, and where is the time?" | Lab ideal driver, driven by the World |
| "Where should energy be deployed, and how much time does it buy?" | Lab energy optimisation, checked in the World |
| "Why is the simulated race faster than the real one, and where?" | The sim-versus-real bridge (W9) |
| "How did this happen in the real race?" | Track A's investigation and replay tools, with Track B's simulations behind its what-if (D38) |

### 1.3 What it is not

Not a digital twin of any real team's car or battery, not a live race tool, and not a source of real-car numbers: the World is playable, but its numbers are `MODELLED` and are never presented as telemetry.

## 2. Architecture decision: one platform, two fidelities

The system has **one logical simulation platform and one run contract**, with distinct execution backends. Do not describe it as two competing authoritative simulators.

### 2.1 World — full-physics reference execution

The World is a pinned LibreCorsa fork in `world/`, initially at commit `70b4bf7` as specified by D13. It is the only owner of transient physical vehicle state:

- rigid-body motion and attitude;
- suspension kinematics and dynamics;
- tyre slip, combined slip, load sensitivity and relaxation;
- tread/carcass/gas thermal states, pressure and wear;
- brakes and brake thermal state;
- differential and drivetrain behaviour;
- ride-height-sensitive aero, active aero modes and dirty-air effects;
- contact, damage, racecraft and driver-controller tracking;
- full-physics lap, stint and race evolution.

Parc Fermé extends the World around these systems: 2026 rule corrections, full grid, race weekend, actual pit-lane behaviour, tyre-set allocation, SC/VSC, F1 circuit packs, deterministic race exports and reference-control hooks.

The World is the authoritative executor for a candidate's physical feasibility and for the simulated outcome under a specified seed and configuration. It does not establish real-car truth.

### 2.2 Lab — reduced optimisation and strategy search

The Python Lab is not a second transient car. It receives World-produced envelopes, race exports, state summaries and sensitivity experiments. It contains:

- fixed-line quasi-steady-state (QSS) lap calculations over the World g-g-v envelope;
- free-trajectory optimal control for ideal driving;
- energy deployment/harvest optimisation;
- reduced multi-lap tyre/pace state transitions fitted from World experiments;
- a vectorised Monte Carlo strategy evaluator for broad candidate ranking;
- uncertainty, legality, regret and ranking-agreement evaluation;
- candidate-plan and reference-control generation for World replay.

The Lab may use reduced-order approximations to make broad searches tractable. Every approximation must name its training World commit/configuration, seed/circuit split and validity envelope. It never silently becomes the source of transient tyre, suspension or aero truth.

### 2.3 Fidelity ladder

| Engine | Purpose | Truth authority | Typical cost | Output label |
|---|---|---|---|---|
| World full physics | Detailed single race / finalist replay / controlled experiments | Authoritative within the defined simulated World | Highest | `MODELLED`, `origin=world` |
| Lab QSS / OCP | Lap profile, ideal line and energy-control optimisation | Candidate solver; checked by World replay | Medium | `MODELLED`, `origin=lab_qss` or `lab_ocp` |
| Lab race surrogate | Broad Monte Carlo strategy ranking | Approximation fitted to World results | Lowest | `MODELLED`, `origin=lab_surrogate` |
| Observed-race publication | Empirical comparison target | Measurement source, subject to its quality flags | Not a simulation engine | `MEASURED` |
| Calibration / residual analysis | Estimate parameters and explain gaps | Inference conditional on training data and model | Medium/high | `INFERRED` |

**Decision D21:** the World is the full-physics reference race executor; the Lab race model is a fast reduced-order scenario evaluator. A single orchestration and persistence system manages both. The World decides whether a candidate is physically executable; the Lab ranks the broad search space. The final ranking is based on World reruns whenever the decision is material.

## 3. System context and ownership

```mermaid
flowchart TB
  HUMAN[Engineer / Strategist / Researcher]
  AGENTS[Parc Fermé agents and tools]
  UI[Strategy cockpit and World viewer]
  API[Simulation API and Run Orchestrator]
  RUNS[(Run registry and immutable artifacts)]
  CFG[(Versioned car, rules, tyres, tracks, styles)]
  WORLD[World: TypeScript / Node / LibreCorsa fork]
  LAB[Lab: Python / QSS / OCP / race surrogate]
  PUB[Telemetry publication contract]
  REAL[Observed-race comparison and calibration]

  HUMAN --> UI
  HUMAN --> AGENTS
  UI --> API
  AGENTS --> API
  API --> WORLD
  API --> LAB
  WORLD <--> CFG
  LAB <--> CFG
  WORLD --> RUNS
  LAB --> RUNS
  API --> RUNS
  PUB --> REAL
  RUNS --> REAL
  REAL --> CFG
  REAL --> HUMAN
```

### 3.1 Ownership boundary

- **Track B, Parth (simulation):** World integration and extensions, Lab, shared simulation contracts, run orchestration and persistence, simulation agents/tools, the simulation-facing API/UI, and the later sim-versus-real bridge that consumes published telemetry artifacts.
- **Track A, Neeti (telemetry and real-race investigation):** an independently managed workstream with its own plan (`PLAN_TRACK_A.md`) and build prompt (`BUILD_PROMPT_TRACK_A.md`). It owns acquisition, reconstruction, telemetry estimation, its replay dashboard, what-if engine, decision auditor, rules retrieval and agent, and the publication of its outputs. Track B's documents do not reproduce, edit or sequence that work.
- **Shared contract:** changes to published telemetry interfaces, shared provenance types or car/rule schemas require a reviewed versioned interface change. A consumer never imports the producer's private modules.
- **The two meeting points:** Track A's `StrategyBackend` interface, which Track B implements at W9 so Track A's what-if engine can run Parc Fermé simulations (D38); and Track A's published telemetry bundle, which Track B's bridge reads at W9 (LLD §12).

Track A is a producer boundary, not a dependency of the World bring-up. Part 1 must build and run without telemetry. Part 2 can begin only when the required publication artifacts are available.

## 4. High-level components

| Component | Responsibility | Must not do |
|---|---|---|
| World runtime | Full transient vehicle and race physics | Fit real telemetry or own the strategy recommendation logic |
| World race-weekend layer | Grid, rules, pits, inventory, SC/VSC, race control and results | Implement a separate simplified tyre physics model |
| World export adapter | Export race tables, traces, events and g-g-v with hashes | Guess missing fields or silently normalise invalid data |
| Lab QSS/OCP | Optimise line, speed, longitudinal controls and energy on World surfaces | Reimplement suspension, tyre thermal or aero state equations |
| Lab race surrogate | Vectorised rollouts and strategy ranking | Claim its result is the full-physics World result |
| Run orchestrator | Validate, schedule, start and collect runs from engine adapters | Contain domain physics or make strategic decisions itself |
| Run registry/artifact store | Persist immutable input/output manifests, events, files and provenance | Mutate completed results in place |
| Calibration bridge | Fit allowed parameter bundles on calibration circuits and grade on untouched circuits | Ingest raw telemetry, change telemetry estimates or train on comparison circuits |
| Agent/tool layer | Ask engines for computations, compare and explain results | Generate numerical simulation results in an LLM response |
| UI / World view | Start runs, inspect configuration, replay runs and compare results | Rebuild a second independent physical world or renderer |

## 5. Primary end-to-end flows

### 5.1 Full-physics World run

1. Human or agent submits a typed `SimulationRequest` with `engine=world_full_physics`.
2. Orchestrator resolves immutable car, rules, track, compound and driver-style versions.
3. Orchestrator validates all hashes, event legality, field size, seed and requested output profile.
4. Run registry creates a `QUEUED` run and immutable input manifest.
5. World adapter starts the pinned headless command in an isolated process with a bounded resource budget.
6. World emits race state, events, traces and requested envelopes.
7. Export validator checks schema version, SI units, hashes, monotonic timestamps and rule invariants.
8. Artifacts are committed atomically; run status becomes `COMPLETED` only after validation succeeds.
9. UI/agents can inspect or replay the run. Replay uses the exact manifest or records a new child run.

### 5.2 Lab strategy search and World finalist replay

1. A request identifies a World baseline export, cut, legal candidate space, scenario count and run seed.
2. Lab validates that its fitted model bundle was trained on a disjoint World seed/circuit split and is compatible with the World/config hashes.
3. Lab uses common random numbers across strategy candidates, preserving paired comparisons.
4. Search returns a ranked candidate set with uncertainty, legality and surrogate caveats.
5. Orchestrator selects only the configured top K candidates for World replay; a human/agent may request more.
6. World verifies actual tyre inventory, sporting legality, control limits and pit feasibility. Illegal plans are rejected with reasons, never silently repaired.
7. World replays candidates on predeclared matched seeds. The system reports ranking agreement, paired regret and confidence intervals.
8. Disagreement is evidence of surrogate inadequacy and appears in the report; it is not hidden by switching results.

### 5.3 Ideal-driver / energy control

1. World exports a g-g-v envelope and track geometry for a specific car, tyre state, configuration and track.
2. Lab QSS produces a feasible initial speed profile.
3. CasADi/IPOPT solves the free-trajectory optimal-control problem on the World envelope.
4. Energy OCP optimises per-segment deployment/harvest using World-derived marginal sensitivities and dated rule constraints.
5. Lab writes a versioned `ReferenceControlPlan` containing target line, speed and deployment schedule.
6. World validates and executes the plan with its real transient physics/controller.
7. Acceptance uses tracking error, lap-time gap, rule compliance and convergence checks. IPOPT `Solve_Succeeded` alone is not proof of an optimal physical lap.

### 5.4 Sim-versus-real calibration and investigation

1. The telemetry producer publishes versioned outputs with data dictionary, source manifest, quality flags, cuts and predeclared split IDs.
2. Parth's bridge consumes only the published artifacts; it does not import producer implementation or fetch raw telemetry.
3. Real and World runs are matched by event/circuit, rule era, session/race state, compound/tyre age, fuel/energy treatment and available weather/traffic features.
4. Calibration fits only a declared `calibrate` circuit set. Parameter estimates and uncertainty form a new candidate `CarConfigurationVersion`.
5. A person approves promotion. The approved car config is used for held-out `compare` circuits.
6. The system attributes residuals by subsystem and segment, distinguishes identified from unidentified parameters, and publishes the remaining gap as a finding.
7. Comparison circuits remain untouched until the final evaluation is frozen. If a failed comparison is used to change parameters, it becomes calibration data only in a new version and a new untouched comparison set is required.

The gap is a product result: it can reveal missing or insufficient simulated mechanisms such as tyre degradation, energy control, dirty air, track geometry or driver behaviour.

## 6. Shared definitions and configuration

A single versioned set of definitions is consumed by World and Lab:

- `vehicle/car_2026.yaml` — mass components, inertia, geometry, engine/powertrain and aero parameter references;
- `vehicle/compounds_2026.yaml` — C1–C5 model parameters and event-nominated hard/medium/soft selections;
- `rules/2026/<issue>.yaml` — effective-dated technical and sporting constraints with article, source, issue, effective date and event overrides;
- `tracks/<track_id>/<version>/track.yaml` — geometry, sectors, pit lane, speed traps, elevation and evidence/licence;
- `drivers/styles.yaml` — fictional driver style objectives and tracking/error parameters;
- `simulation/defaults.yaml` — numerical solver defaults and deterministic run policy.

Every configuration is immutable once referenced by a completed run. Changes create a new version and SHA-256 hash. No rule or physical parameter may be a buried constant in executable code.

Modelled C1–C5 coefficients must be explicitly labelled as synthetic design parameters, not Pirelli data. The nominal tyre mass, operating fuel and other unavailable values require sourced inputs or declared assumptions; do not convert a lower regulatory bound into an actual configured car mass.

## 7. Run persistence and audit

Every execution has a canonical `SimulationRun` record, whether it is World, QSS, OCP, Lab strategy search, calibration or investigation.

A run manifest records at least:

- run ID, parent/replay ID, run type, engine and fidelity;
- request and scenario hashes;
- source commit and build/container digest;
- schema versions;
- car, tyre, rule, event, track and driver-style configuration hashes;
- world commit where applicable;
- input artifact references and hashes;
- random seed and RNG implementation per engine;
- solver name/version/options and termination status;
- start/end timestamps, hardware/runtime metadata and resource usage;
- output artifact references, content hashes, warnings and validation report;
- provenance origin and caveat.

Run input and output artifacts are immutable. Status/event records may progress, but completed result payloads are append-only. A new configuration, code commit, solver setting or seed means a new run. Retries create a new attempt or child run and never overwrite the prior evidence.

## 8. Technology architecture

### 8.1 Recommended stack

| Layer | Choice | Rationale / constraint |
|---|---|---|
| Full physics World | TypeScript + Node.js 22 runtime pinned to LibreCorsa commit | Preserve upstream compatibility first. A Node 24/26 upgrade is a separately tested migration, not an unreviewed runtime bump. |
| Browser front end | React. The strategy cockpit is the React app in `web/` (archived PLAN Tasks 19 and 20); the World keeps its inherited Next.js/React/Three.js viewer for the 3D race | Whether the two become one application is decided at W8 (D34). There is never a second physics renderer, and `web/` moves off Node 20 to a supported LTS. |
| Lab | Python 3.11, the repository pin shared with Track A; `uv` with a committed lockfile; the Lab code is also tested on 3.13 | One interpreter for the whole repository; an upgrade is a joint decision (D33). |
| Numerical arrays / optimisation | NumPy, SciPy, CasADi + IPOPT | Vectorised evaluation, numerical routines and nonlinear optimal control. |
| Data contracts | JSON Schema as language-neutral source; generated/validated TypeScript and Pydantic v2 models | Prevent TypeScript/Python schema drift. |
| Tabular artifacts | Apache Parquet + PyArrow; DuckDB for offline analysis | Columnar, typed and efficient for race traces and Monte Carlo outputs. |
| Control API | FastAPI + Pydantic v2 | One typed interface for UI, agents and the run orchestrator. |
| Run metadata DB | SQLite for single-user/local development; PostgreSQL when multi-user/concurrent deployment is required | Avoid operating distributed infrastructure before it is justified. The repository interface is the same. |
| Artifact storage | Content-addressed local filesystem first; S3-compatible object storage later | Atomic, immutable artifacts; no forced cloud dependency for the initial build. |
| UI / charts | The React front end; use existing chart library or a small chart layer | No duplicate frontend framework or renderer. |
| Tests | pytest, Hypothesis, Vitest, Playwright, JSON Schema contract tests | Unit, property, integration, UI and cross-language contracts. |
| Quality | Ruff, mypy/pyright, ESLint, TypeScript strict mode, formatting, dependency audit | Static checks before runtime tests. |
| Delivery | Docker/Compose for local parity; GitHub Actions CI | Repeatable World/Lab/API build and verification. |
| Observability | Structured JSON logs first; OpenTelemetry/Prometheus/Grafana after run volume warrants them | Every run is traceable without premature operations complexity. |

**Runtime note.** Node.js 22 is a compatibility pin for the selected LibreCorsa revision, not the preferred long-term Node target. As of 25 November 2026, Node 22 is Maintenance LTS; Node 24 and 26 are LTS lines. The World must first pass its source-specific verification under any candidate upgrade before the pin changes. The repository pins Python 3.11 for both tracks; dependency versions are locked and upgraded through CI, not floating production installs. See official release schedules: [Node.js releases](https://nodejs.org/en/about/previous-releases), [Python version support](https://devguide.python.org/versions/), [CasADi installation](https://web.casadi.org/get/).

### 8.2 Infrastructure deliberately deferred

Do not add Redis, Celery/Arq, Kubernetes, Slurm, MLflow, Postgres, S3 or Rust merely because they appear on a technology list. Add each when a measured need arrives:

- PostgreSQL when concurrent users, multi-process workers or access control exceed local SQLite's role;
- durable job queue when runs must survive worker restarts or multiple workers need scheduling;
- object storage when artifacts exceed the local storage/backup boundary;
- MLflow or a comparable registry when multiple approved model/config versions need lifecycle management;
- Rust/native acceleration only after profiling identifies a specific Lab hot path that Python cannot meet.

DuckDB is an analytics engine over data artifacts, not the run registry or operational transaction database.

## 9. Software engineering principles

1. **One owner per kind of truth.** World owns transient physical dynamics; Lab owns reduced optimisation/search; the dated rules package owns regulations; the run registry owns run lifecycle; schemas own cross-language data shapes.
2. **Ports and adapters.** Orchestration depends on engine interfaces, not TypeScript or Python internals. World and Lab are adapters behind the same run request/result contract.
3. **Modular monolith before distributed services.** Keep domain modules separated; use process boundaries only where runtime/language isolation or resource control requires them.
4. **Immutable inputs and reproducible outputs.** Runs are content-addressed and append-only.
5. **Fail closed.** Missing rule values, incompatible hashes, invalid units, illegal tyre allocations or unvalidated controls stop a run; they are never silently guessed.
6. **Dimensional analysis and named units.** SI in memory; units in names and schemas; conversions only at boundaries.
7. **Deterministic randomness.** Seed every stochastic component; record RNG and stream identity. Use common random numbers for paired Lab candidate comparisons.
8. **Numerical verification.** Analytic oracles, convergence tests, invariants, metamorphic properties, cross-solver comparison and World replay.
9. **Evidence-aware claims.** Derived, toy-checked, synthetic-recovered, calibrated, held-out validated and physical validation are separate claims.
10. **No LLM as a calculator.** Agents call deterministic tools and explain their outputs; all numerical outputs come from engines.
11. **Least privilege and review.** Agents cannot write car/rule/track configs or promote calibrations. Human approval is required.
12. **Small, isolated changes.** Preserve upstream verification and add new race-weekend/rules/export/driver-control modules before editing inherited vehicle physics.

## 10. Quality attributes and non-functional requirements

| Attribute | Requirement | Verification |
|---|---|---|
| Correctness | Physics and rules obey their invariants | Property tests, analytic checks, World integration tests |
| Reproducibility | Same engine/code/config/seed reproduces within documented tolerance | Repeated-run tests and manifest diff |
| Auditability | Every figure links to a run, artifact, model and source | provenance/guard tests |
| Safety of recommendations | Illegal/infeasible plan is refused, not edited silently | legality and race-control tests |
| Performance | Measure full-grid race throughput before deciding search breadth | W0 benchmark and load test |
| Extensibility | Add a new engine via adapter without changing core orchestration | adapter contract tests |
| Reliability | Partial/corrupt outputs never appear as completed runs | atomic commit and failure-injection tests |
| Calibration integrity | Fit and comparison sets remain disjoint | split contract and evaluation gate |
| Usability | Human can inspect inputs, uncertainty, engine fidelity and run history | UI acceptance tests |
| Licensing | Only pinned code/assets with compatible documented rights | licence inventory and release gate |

## 11. Security and licensing

- Treat uploaded or external data as untrusted input; validate schema, bounds and paths.
- Run the World process with bounded CPU, memory, file system access and no unnecessary network permissions.
- Agent tools use allowlisted commands and typed arguments; no arbitrary shell from a model.
- Keep secrets out of run manifests; record secret identifiers/versions only where needed.
- Preserve the LibreCorsa MIT licence and notices at the pinned commit; do not merge post-transition AGPL code unless the project deliberately changes its licensing decision.
- Audit every asset separately. Code licence does not grant track, body, audio or texture rights. RISE Motordrome's stated CC BY-NC-SA 4.0 terms are incompatible with a commercial product without replacement/permission; the generic body and any TUMFTM track data retain their own required notices.
- Do not include F1, FIA, team, sponsor or Pirelli marks without permission. Use generic fictional teams/drivers and mark the 2026 ruleset as a simulation configuration.

## 12. Main architectural risks and mitigations

| Risk | Mitigation |
|---|---|
| World is too slow for broad search | Benchmark W0; Lab does broad candidate screening; World replays top K; report ranking disagreement |
| 11-car inherited limit | Trace all assumptions; implement and test 22-car field, broad-phase collision and UI; never only change one constant |
| World physics cannot support required control/export | Add narrow adapter/extension and test it; do not duplicate the model in Python |
| 2026 rules are encoded incorrectly | One dated source file plus boundary/property tests and full-race audit |
| Lab surrogate drifts | World-generated training data, seed/circuit split, held-out World replay and explicit fallback |
| Strategy search recommends unavailable tyres | Inventory is part of candidate generation and World legality validation |
| Ideal OCP local optimum | Multiple initialisations/mesh refinement plus World replay; call it a candidate optimum, not a global proof |
| Circuit geometry/licensing unavailable | Own generator and licensed geometry only; report missing elevation/banking as explicit approximation |
| Calibration overfits comparison set | Pre-register split, immutable test artifacts, human-approved promotion, versioned holdout |
| Dependency/licence drift | Lockfiles, SBOM/licence audit, scheduled dependency review |

## 13. Architecture completion checklist

- [x] Resolve D21–D34 into the repository's canonical decision log (25 November 2026, with D35 to D40).
- [x] Reconcile this HLD with `SPEC.md`, `CLAUDE.md` and the v1 HLD and LLD (25 November 2026; v1 archived).
- [ ] Pin and verify the exact World commit and licences.
- [ ] Complete `WORLD_MODEL.md` from actual source.
- [ ] Generate/validate cross-language schema artifacts.
- [ ] Implement the run orchestrator and immutable store.
- [ ] Close W0–W9 gates in root `PLAN.md`.
- [ ] Consume the independently published telemetry bundle for the bridge without modifying its producer workstream.

## 14. Carried from HLD v1

These points of [HLD v1](archive/HLD-v1-2026-11-25.md) still hold and are not repeated above:

- The energy lab compares rule-based, optimal-control and, later, learned (RL) deployment policies on the same simulated car, and traces the time difference to the corners and straights where it arises (W7; RL only after W7's contracts are stable).
- Calibration and self-improvement use estimation and held-out validation, not reinforcement learning (v1 decision 1).
- Rust only for proven hot loops, through PyO3; no C++ (v1 decision 3).
- Formula E stays a later, model-only configuration (v1 decision 4).
- Fit and comparison never overlap, and a person confirms every car-version promotion (v1 decisions 6 and 9).
- The era rule for real data (v1 decision 8; CLAUDE.md invariant 5).

v1 decisions 5 and 10 ("one race simulator") are replaced by D21; v1 decision 7 (telemetry first) is now Track A's own ordering.

# Parc Fermé — Low-Level Design (LLD)

**Version:** 2.0  
**Date:** 25 November 2026  
**Status:** Implementation contract for Track B (decisions D13 to D40). Replaces LLD v1, kept at [`archive/LLD-v1-2026-11-25.md`](archive/LLD-v1-2026-11-25.md); section 19 says which of its parts still feed later phases.
**Companion specifications:** [`HLD.md`](HLD.md) for the design, [`WORLD_OVERVIEW.md`](WORLD_OVERVIEW.md) for the World's subsystems, [`WORLD_MODEL.md`](WORLD_MODEL.md) for its source-traced physics, [`LAB_MATHEMATICS.md`](LAB_MATHEMATICS.md) for the Lab's mathematics, and [`OWNERSHIP.md`](OWNERSHIP.md) for what each track owns.

## 1. Design rules

- The World is the only transient vehicle-physics implementation.
- The Lab works on World-exported data/surfaces and may use only reduced-order surrogates for search.
- All engines enter and leave through the run orchestrator and versioned contracts.
- World and Lab communicate through files/process contracts, not cross-language imports.
- The shared schema is the language-neutral source of truth. TypeScript and Pydantic types are generated or validated from it.
- SI units are used internally. Every field is unit-bearing in its name or schema metadata.
- No configuration or result is overwritten after it has been referenced by a run.

## 2. Repository structure

```text
.
├── CLAUDE.md                        # rules shared by both tracks
├── PLAN.md                          # Track B (Parth): W0 to W9
├── BUILD_PROMPT.md                  # Track B build prompt
├── PLAN_TRACK_A.md                  # Track A (Neeti): added and kept by her
├── BUILD_PROMPT_TRACK_A.md          # Track A build prompt, kept verbatim
├── pyproject.toml, uv.lock          # one Python 3.11 project; one optional extra per track
├── Makefile                         # lab-*, architecture; Track A adds its own targets
├── config/
│   ├── rules/2026/fia-section-c-issue-21.yaml   # dated 2026 rule values (Track B, D27)
│   ├── lab/model_assumptions.yaml               # labelled assumptions, never data
│   └── vehicle/ events/ tracks/ drivers/ simulation/   # added from W0 to W4
├── contracts/jsonschema/v1/         # canonical cross-runtime schemas (W1)
├── src/parc/
│   ├── lab/                         # Track B Lab: rules, powertrain, envelope, qss, ideal_driver,
│   │                                #   free_trajectory, energy_ocp, pace, race, track, contracts, cli
│   ├── runs/                        # Track B, W0: SimulationRequest, SimulationRun, registry, artifacts
│   ├── world/                       # Track B, W0 and W1: World adapter and export validation
│   ├── bridge/                      # Track B, W9: publication adapter, calibration, StrategyBackend
│   └── ...                          # Track A packages, named in PLAN_TRACK_A.md (e.g. strategy/protocol.py)
├── world/                           # Track B: LibreCorsa fork at 70b4bf7 from W0; a README until then
├── web/                             # React front end (archived PLAN Tasks 19 and 20; W8)
├── docs/                            # map in docs/README.md
├── scripts/verify_architecture.py   # document and ownership invariants
├── data/                            # never committed
└── tests/
    ├── lab/                         # Track B Lab tests
    └── ...                          # Track A tests
```

The Lab modules are flat today. They split into subpackages (envelope, qss, optimal_control, pace, strategy, calibration) only when one module grows past one concern. A new top-level name under `src/parc/` is claimed in `docs/OWNERSHIP.md` before it is created, so the two tracks never write the same package.

## 3. Dependency direction and process topology

```mermaid
flowchart LR
  UI[UI / Agents] --> API[FastAPI]
  API --> ORCH[Run Coordinator]
  ORCH --> PORTS[Engine Ports]
  PORTS --> WA[World Adapter]
  PORTS --> LA[Lab Adapter]
  WA --> WPROC[Node 22 World subprocess]
  LA --> PY[Python Lab worker]
  WPROC --> ART[Artifact Store]
  PY --> ART
  ORCH --> REPO[Run Repository]
  ART --> REPO
  CFG[Immutable Config Registry] --> WPROC
  CFG --> PY
  REAL[Published telemetry artifacts] --> CAL[Calibration / Compare]
  ART --> CAL
```

Allowed imports:

- `parc.core` (shared types; Track A builds them first, D36) imports no other `parc` package.
- `parc.lab` imports only `parc.core` and its own modules. It never imports `world/` or a Track A package.
- `parc.runs` imports engine protocols, the run repository and configuration interfaces; never World physics or solver internals.
- `parc.world` reads World files and starts the allowlisted headless command; it imports no TypeScript.
- `parc.bridge` imports `parc.lab`, `parc.runs` and Track A's `StrategyBackend` protocol module only. It reads Track A's published bundle, never Track A's internals.
- Track A packages never import `parc.lab`, `parc.runs`, `parc.world` or `parc.bridge`. They reach Track B only through `StrategyBackend`, at run time.
- `world/` imports no Python. It reads canonical JSON/YAML configuration and emits contract files.
- The API and agents depend on interfaces, never on engine internals.

The Python Lab and the TypeScript World run as separate processes. In development the adapter uses a local subprocess and filesystem exchange; a network boundary is unnecessary until the World must run remotely. The front end is React: the strategy cockpit in `web/` and the World's own viewer. Whether they become one application is decided at W8 (D34); neither ever contains a second physics renderer.

## 4. Runtime contracts

### 4.1 Canonical identifiers

- `run_id`: UUIDv7 or ULID; sortable and globally unique.
- `attempt_id`: unique execution attempt within a run request.
- `scenario_id`: immutable exogenous event/noise scenario identifier.
- `world_commit`: full Git SHA, not an abbreviated branch reference.
- `config_hash`: SHA-256 over canonical serialisation, not YAML text formatting.
- `schema_version`: semantic major/minor contract version.
- `track_id`, `car_id`, `ruleset_id`, `compound_id`, `driver_style_id`: stable domain identifiers, never display labels.

### 4.2 SimulationRequest

Canonical request fields:

```yaml
schema_version: "1.0"
request_id: "..."
run_kind: "world_race | lab_qss | lab_ocp | lab_strategy_search | calibration | comparison"
engine: "world_full_physics | lab_qss | lab_ocp | lab_race_surrogate"
fidelity: "full_physics | reduced_optimisation | reduced_monte_carlo"
created_at_utc: "..."
parent_run_id: null
cut:                         # required for any ex-ante decision
  mode: "ex_ante | ex_post | not_applicable"
  event_id: "..."
  session_id: "..."
  lap_number: 38
configuration:
  car_config_hash: "sha256:..."
  compound_config_hash: "sha256:..."
  rules_config_hash: "sha256:..."
  track_config_hash: "sha256:..."
  driver_style_config_hash: "sha256:..."
inputs:
  world_export_refs: []
  model_bundle_ref: null
  scenario_bundle_ref: null
execution:
  seed: 20261125
  replicate_count: 1
  max_runtime_s: 900
  resource_profile: "local_cpu"
  output_profile: "summary | race | traces | full"
solver:
  name: null
  version: null
  options: {}
```

Validation rules:

- engine and run_kind combinations must be enumerated; arbitrary commands are forbidden;
- all referenced configs and inputs must exist and their hashes must match;
- `ex_ante` requires a complete cut and forbids any input record later than it;
- world runs require a world commit and track/config hashes;
- lab surrogate runs require a compatible model bundle and declared seed/circuit split;
- OCP runs require a compatible World g-g-v artifact and explicit solver settings;
- unsupported conditions return `UNSUPPORTED` with a reason, not a partial fabricated result.

### 4.3 SimulationRun and manifest

A run record has lifecycle metadata; result artifacts are immutable.

```yaml
run_id: "..."
request_hash: "sha256:..."
status: "QUEUED | VALIDATING | RUNNING | EXPORTING | VERIFYING | COMPLETED | FAILED | REJECTED | CANCELLED"
engine: "world_full_physics"
fidelity: "full_physics"
origin: "world"
engine_version: "..."
source_commit: "..."
world_commit: "..."
config_hashes: {}
input_artifacts: []
seed: 20261125
rng:
  algorithm: "engine-specific-name"
  streams: ["neutralisations", "driver_errors", "traffic", "weather"]
solver: {}
started_at_utc: "..."
completed_at_utc: "..."
resources:
  wall_time_s: 0.0
  cpu_time_s: 0.0
  peak_memory_bytes: 0
outputs: []
validation_report_ref: "..."
warnings: []
provenance:
  level: "MODELLED"
  origin: "world"
  caveat: "Generated by the Parc Fermé full-physics simulated World; modelled scenario, not real-car telemetry."  # D28
```

The request hash is built from canonical request content plus immutable input/config hashes. An idempotency key can map an identical request to an existing run only when the caller explicitly asks for reuse. Default behaviour creates a distinct run record, even if the cached computation is reused.

Status transitions are one-way and validated. `COMPLETED` is reachable only after all expected outputs are present, hashed, schema-validated and rule-checked. `FAILED` preserves logs and partial artifacts under a separate incomplete namespace.

### 4.4 Engine protocols

Conceptual Python ports:

```python
class SimulationEngine(Protocol):
    engine_id: str
    supported_run_kinds: set[str]
    def validate(self, request: SimulationRequest) -> ValidationReport: ...
    def execute(self, request: SimulationRequest, run_dir: Path) -> EngineResult: ...
    def collect(self, run_dir: Path) -> list[ArtifactRef]: ...
```

`WorldEngineAdapter` starts an allowlisted Node command with a timeout, memory/CPU limits and a temporary run directory. It passes a `world_run_request.json`, captures stdout/stderr as structured logs, checks exit code and expected files, then validates the World export.

`LabEngineAdapter` dispatches to a deterministic Python callable/worker. It never shells out to arbitrary user-provided code. Both adapters return the same outer `EngineResult` metadata with engine-specific artifacts.

### 4.5 World control-plan contract

```yaml
schema_version: "1.0"
plan_id: "..."
world_compatibility:
  world_commit: "..."
  car_config_hash: "..."
  rules_config_hash: "..."
  track_config_hash: "..."
  ggv_export_hash: "..."
driver_id: "SIM_DRIVER_01"
objective: "minimum_lap_time | minimum_stint_time | tyre_saving | energy_saving | attack | defend"
reference_line_ref: "..."
speed_targets_ref: "..."
energy_schedule_ref: "..."
pit_plan:
  stops:
    - lap_number: 18
      compound: "C3"
      tyre_set_id: "SIM_DRIVER_01-C3-SET-02"
constraints:
  max_tracking_error_m: null
  max_speed_error_mps: null
solver:
  status: "Solve_Succeeded"
  primal_residual: 0.0
  dual_residual: 0.0
```

The World validates compatibility, inventory, rule legality and physical bounds before execution. A compatible plan must match exact hashes. No implicit rescaling, tyre substitution or pit-lap shift is allowed.

## 5. World export contracts

### 5.1 File set

A full `WorldRaceExport` contains a manifest plus separately stored tables:

- `manifest.json` — schema, commit, configs, track, event, seed, timestep, provenance;
- `laps.parquet` — one row per driver/lap;
- `pits.parquet` — pit entry/exit, stationary duration, compound/set transition and calculated loss;
- `race_control.parquet` — yellow/VSC/SC/red/chequered transitions and reasons;
- `intervals.parquet` — position and gap snapshots;
- `grid.parquet` — all starters and grid positions;
- `weather.parquet` — configured/observed environmental state for the run;
- `traces/` — high-rate or downsampled time-series partitions;
- `ggv.json` or `ggv.npz` — speed, lateral fraction, max lateral acceleration and longitudinal envelopes;
- `validation.json` — invariants and schema results.

Do not put millions of high-rate samples in the relational metadata database. Metadata lives in the registry; arrays live in Parquet/NPZ artifacts.

### 5.2 Required lap columns

`race_id`, `driver_id`, `lap_number`, `lap_time_s`, `sector_1_s`, `sector_2_s`, `sector_3_s`, `compound_id`, `tyre_set_id`, `tyre_age_laps`, `fuel_mass_kg`, `energy_start_mj`, `energy_end_mj`, `position`, `track_state`, `pit_in`, `pit_out`, `damage_state_hash`, `weather_state_id`.

Optional fields are nullable with documented missingness; required fields are never replaced by 0 when unknown.

### 5.3 Required trace columns

`race_id`, `driver_id`, `sample_index`, `elapsed_time_s`, `lap_number`, `distance_m`, `speed_mps`, `x_m`, `y_m`, `z_m`, `yaw_rad`, `roll_rad`, `pitch_rad`, `longitudinal_accel_mps2`, `lateral_accel_mps2`, `vertical_accel_mps2`, `throttle_fraction`, `brake_fraction`, `steering_input`, `gear`, `engine_rpm`, `ers_deploy_kw`, `ers_harvest_kw`, `energy_store_mj`, tyre temperatures by zone, tyre pressure, tyre wear, wheel loads, suspension travel and aero mode where exported.

The high-rate World trace is primary. Any 3.7 Hz / whole-km/h OpenF1-shaped resampling is a separate derived artifact with its own transform version and provenance. Never downsample the only stored copy.

### 5.4 g-g-v envelope

For each track/car/compound/temperature/setup context, export:

- ordered speed knots `speed_mps`;
- lateral fraction knots `lateral_fraction` in [0,1];
- `lateral_max_mps2` per speed;
- `drive_ax_mps2[speed, lateral_fraction]`;
- `brake_ax_mps2[speed, lateral_fraction]`;
- source World commit and config/context hashes;
- extraction method, test protocol and uncertainty/coverage note.

Required properties: finite values, strictly increasing speed knots, strictly increasing lateral fractions, shape consistency, non-negative capacities, no unexplained increase in drive/brake authority with greater lateral demand, and a valid maximum lateral envelope. A single context-free g-g-v table must not be reused across different tyre state, wetness, aero mode or setup unless the exporter explicitly states that it is a conservative envelope.

### 5.5 World–Lab conventions

A World number and a Lab number are compared only when they measure the same thing (D42). These conventions, version `0.1`, were written at W1 from the pinned source and accepted by the owner on 2026-11-26. They are carried as `conventions_version` in every export manifest and pinned by the executable fixture `contracts/fixtures/conventions_v0_1.json`, checked in TypeScript by `world/scripts/parc/verify-conventions.ts` and in Python by `tests/lab/test_conventions_fixture.py`. Source paths are under `world/`; short names: VP = `src/lib/sim/f12026-car/VehiclePhysics.ts`, CS = `src/lib/sim/f12026-car/F12026CarSim.ts`, CFG = `src/lib/sim/f12026-car/F12026CarConfig.ts`, AO = `src/lib/sim/ai-opponents.ts`, RS = `src/lib/sim/race-session.ts`. All values are for car profile `f12026-car` only (the fixture checks this); `lc26` has other ERS numbers (harvest efficiency 0.90) and needs its own fixture. Every World figure is `MODELLED`. The pinned World has no pit lane, no safety car and no race-control state, so those rows say what the World cannot yet supply.

| Item | World convention | Source | Lab must |
|---|---|---|---|
| Units | SI inside. At the boundary: lap times integer ms, energy J, tyre pressure psi, temperatures deg C, ERS speed axes km/h, telemetry power kW signed (deploy +, harvest -) | VP:973-975; AO:2046; CFG:1146-1167; CS:2552 | Convert once at the export boundary; the unit is in every column name; never mix ms and s in one table |
| Distance | Metres along the track pack's **centreline** from sample 0 (the timing line is s = 0 and s = L). The car's s is the projection of the centre of gravity's ground point. Race distance accumulates the wrapped change of s and is continuous across laps. L = 5340 m for `rwanda_official_short` | CS:2324-2338; RS:256-316; `public/tracks/rwanda_official_short/track_data.json` | Index every profile by centreline s. If the Lab's line has its own arc length, carry the map to s and report both lengths. The Lab's "reference line" is the centreline coordinate, not a racing line |
| Lap 1 | Starts at lights out (race time 0) from a standing start on a grid slot behind the line: slot 1 is 6 m behind (s = 5334). Lap 1 distance is **L + 6 m** (L + grid offset), later laps L. Race distance starts at s - L (negative) | RS:275-283, 296-304; AO:1114-1124; `spawnGrid` in the track pack; fixture `lap_clock` | Treat lap 1 as a standing start of L + grid offset; never compare its distance or time with a flying lap |
| Lap counting and timing | `lapsDone` rises when floor(distance / L) rises, tested once per field step (1/120 s); lap time is race time at that step minus the previous one; no interpolation, so lap times carry up to 8.33 ms (about 0.6 m at 75 m/s). Read race-level lap times, not `telemetry.lapCount` (1-based number of the lap in progress; the car's own timer starts at the first crossing) | RS:297-304; AO:2035-2046; CS:2423-2465 | Use race-level lap times; state `lap_time_resolution_s = 1/120`; do not compare lap times closer than that |
| Race finish | A car takes the flag at its first crossing after the race distance is reached or after any car has finished; the rest keep driving to their own crossing | RS:303-311; AO:2038-2045 | Count laps per car up to its own flag |
| Sector times | The World keeps only the latest sector times and does not set them for lap 1; the export times them from the sector changes at field-step resolution | CS:2383-2458 | Use exported sectors; they sum to the lap time within one step |
| Which lap carries a stop | No stop exists in the World. Geometry: pit lane entry s = 5086, exit s = 346, so a car in the lane **crosses the timing line inside the lane** and completes its in-lap there. Box positions are not in the data | `pitLane` in the track pack; fixture `stop_rule` | A stop belongs to the lap of **pit entry** (`pit_entry_lap`, `pit_in` on that lap, `pit_out` on the next). Export `stationary_lap` and `line_crossed_in_pit_lane` separately: a box before the line puts the stationary time in the in-lap, a box after it in the out-lap, and the stop stays on the entry lap either way. Never pool in-laps and out-laps with green laps |
| Pit loss | Not measurable (no pit lane). Compound swap is an instant field write that resets wear and heat at no time cost | CS:1270-1284 | Charge once per stop under the race-control state at pit entry, measured against the same-scenario bypass (LLD 8.4) |
| Race-control state | No state variable. `phase` is lights, racing or finished. Yellow is a per-frame list of local zones (a car that is retired, in an incident or very slow, 40 m after it); no SC, VSC or red. The export samples zone transitions into `race_control` rows marked `sampled_internal_state` | AO:1114-1124, 1835-1864, 2052; `overtaking-rules.ts:13` | Until W3 supplies a state, `track_state` is unavailable. Proposed labelling: `track_state` = most restrictive state during the lap (GREEN < YELLOW < VSC < SC < RED), plus `track_state_start`, `track_state_end`, `non_green_distance_fraction`; mixed laps are kept, flagged, and excluded from per-state fits |
| Energy: store ledger | Per sub-step, store side: deploy removes `P dt / 0.95`, harvest adds `P dt * 0.92`, with P the shaft-side MGU-K power; the store is clamped to [0, 4 MJ] and starts at 4 MJ at the race start | VP:3420-3439; CFG:1126-1131 | Define P at the shaft and apply the efficiencies, or define the Lab's P at the store terminals. LLD 7.3's `E + (P_h - P_d) dt` without efficiencies differs by about 5 % of deployed energy |
| Energy: counters | `lapDeployJ` and `lapHarvestJ` add the store-side amounts. **The harvest counter adds the full amount offered even when the store is full**; the part that does not fit is spilled (fixture step 2: 3.22 MJ counted, 0.46 MJ stored, 2.76 MJ spilled). Deploy counts what leaves the store | VP:3424-3439 | Ledgers must keep a spilled term. Conservation is `E_final - E_initial = (sum harvest counters - sum spilled) - sum deploy counters` within 1e-6 J; a counters-only balance holds only without clamping |
| Energy: caps | Deploy: the per-lap allowance (9 MJ plus any Overtake extra 0.5 MJ) scales the step's power down so the counter reaches the cap exactly, and a store that would run dry scales it too. Harvest: **the cap (8.5 MJ) is decided before the step** by the power decision, not by the ledger block, so a counter can read above 8.5 MJ (fixture: 9.66 MJ) | VP:3118, 3135, 3424-3429; CFG:1128-1129 | State both caps as store-side. The harvest cap is a request limit, not a clip of the ledger. Whether the rule text measures the cap on the same side is open (item 1 below) |
| Energy: resets | Counters reset when the car's centre crosses the timing line (progress from above 0.9 to below 0.1, checked each 2 ms) and at the race start. **The store does not reset** at the line or at a compound change | VP:1477-1478, 2135-2139; CS:1558-1559 | Reset counters per lap, never the store; allow a difference of up to one frame (about 0.6 m) between the counter reset and the lap clock |
| Tyre age | None. Wear is a fraction per wheel; a compound set resets wear and heat to 80 deg C | VP:1865-1885; CS:1270-1284 | The Lab and the race-weekend module own `tyre_age_laps` and `tyre_set_id`; the World's wear is a state, not a count |
| Tyre temperature | `tyre_temp_c_*` is `0.6 surface + 0.4 core`, integer; band columns are surface bands. The tread surface runs about 70 C while the core reaches 96-100 C after 8 laps; temperature grip is weak (0.98-1.00) | CS:2580-2586; VP:2465-2475, 3640-3720 (tyre report) | Never read the blend as the carcass temperature the window refers to; use the unrounded surface and core channels |
| Sampling | Field steps at 120 Hz; the 500 Hz internal ticks are not exported. Cars creep backward by micrometres (under 1 mm) for about 20 steps after lights out | AO:1114; `race-export.ts` | Monotonic distance is checked with a 1 mm tolerance |
| Resets summary | Per lap: energy counters (and the car's own lap timer). Per race: store, fuel (35 kg), damage, seeds. Per stint: only the tyre state, on a compound set | VP:1866-1885; CS:1199-1219, 1558-1559; AO:1012-1062 | Follow the same scopes; the fuel mass and the store's start are configured |


**Fixture-pinned numbers (version 0.1, `f12026-car`, dt 10 s synthetic steps).** Efficiencies 0.95 and 0.92; store 4 MJ; deploy cap 9 MJ; store after the nine steps 0.92 MJ; E_final - E_initial = -3,080,000 J = 7,824,210.53 J stored harvest - 10,904,210.53 J withdrawn deploy. Lap clock: start distance -6 m, laps of 80 s and 70 s, sum 150 s. The World config is checked against these values on every run of `verify-conventions.ts`.

**Decided 2026-11-26.** From W3, a lap that ends in the pits ends at the start of the pit lane, as C5.2.2 says (Section C Issue 21, p62); the per-lap counters then reset there, not at a line crossed inside the lane. C5.2.10 measures recharge at the CU-K HV DC Bus (p64); the World counts it store-side, and W2 adds DC-bus counting behind the rules profile. Section C states no per-lap deploy cap; the World's 9 MJ is dropped in the rules profile. W2 adjusts the tyre thermal settings and gives each compound its own temperature and wear behaviour.

**Open items.**

1. The line crossing inside the pit lane: the projection onto the centreline is expected to wrap correctly, but it was not run (W3 test).
2. Box positions are not in the track data; the stationary lap cannot be fixed until they exist.
3. How a lap with a change of race-control state is labelled (proposal above; the World cannot supply a state yet).
4. The `lc26` profile needs its own fixture (harvest efficiency 0.90, other deploy maps).
5. The AI field's cars ignore a compound set on the template car (they stay on soft); the cause is not found.

## 6. Rules and config design

Rules are executable data, not constants embedded in a controller. Each entry contains:

```yaml
rule_id: "C5.2.8.normal"
article: "C5.2.8(i)"
source_title: "FIA 2026 F1 Regulations — Section C Technical"
source_issue: "21"
source_date: "2026-10-19"
effective_from: "2026-01-01"
effective_to: null
scope: "race"
conditions: {}
value: {}
status: "SOURCED | ASSUMED | OPEN"
notes: []
```

A ruleset may not be promoted if any safety-critical `OPEN` value is required by the requested run. An assumption is allowed only where the relevant system supports assumptions and the run/report explicitly carries it.

### 6.1 Required 2026 power-unit rules

Use the project's latest supplied mathematics source as the current reference; independently verify all values against the dated FIA PDF before production freeze.

Normal ERS-K cap, with speed `v_kph`:

\[
P_{K,N}(v)=\begin{cases}
350,&v<290\\
1800-5v,&290\le v<340\\
6900-20v,&340\le v<345\\
0,&v\ge345
\end{cases}
\]

Overtake cap:

\[
P_{K,O}(v)=\begin{cases}
350,&v<337.5\\
7100-20v,&337.5\le v<355\\
0,&v\ge355
\end{cases}
\]

The specified restricted race-sector cap is applied as the regulation defines it; the current maths file records 250 kW below 310 km/h and the normal taper above. Store the sector scope as sourced event/sector configuration, not as a generic global switch.

Other constraints to implement from the dated rules bundle:

- ERS-K maximum power 350 kW DC and MGU-K torque limit 500 Nm;
- energy store usable window 4 MJ;
- recharge ceiling 8.5 MJ/lap, reduced to 7 MJ where the rule/event says so; qualifying-specific and low-grip SC exceptions need exact sourced interpretation;
- fuel-energy flow limits, including RPM and partial-load conditions;
- mass minima and session-specific differences, plus nominal tyre mass treatment;
- pit-lane speeds and event exceptions;
- standard dry tyre allocation and mandatory compound use;
- event-specific special rules and effective dates.

Do not encode the illustrative 70 kg race fuel target as an FIA rule. It is a scenario parameter, sourced/configured or labelled assumed.

## 7. Lab implementation contracts

### 7.1 QSS solver

Track distance `s` is the independent variable. The solver uses World-exported g-g-v capacities and track curvature. The state is squared speed `w=v²`:

\[
\frac{dw}{ds}=2a_x(v,a_y,s).
\]

At every sample:

1. compute lateral demand from `a_y=v²κ`;
2. cap speed by the World maximum-lateral envelope;
3. perform a forward drive pass using World `drive_ax`;
4. perform a backward brake pass using World `brake_ax`;
5. iterate until the cyclic start/end condition converges;
6. integrate segment time using \(\Delta t_i=2\Delta s_i/(v_i+v_{i+1})\).

Use Heun/RK2 integration in squared speed; document mesh spacing and convergence (as of 25 November the code solves the implicit trapezoidal step for each segment's end speed by bisection instead; W0's hygiene task makes code and documents agree, D44). A closed lap must have finite, positive speeds and no envelope violation.

### 7.2 Ideal-driver OCP

Use CasADi with IPOPT for direct transcription. Initial stage: 2D free-trajectory quasi-steady optimal control. Optimisation variables include path/line coordinate, speed, throttle/brake or longitudinal acceleration, steering/curvature representation and energy deployment. Constraints include track boundaries, curvature, g-g-v limits, powertrain rules, rate limits and continuity.

Objective is minimum elapsed time, with style-specific objective/constraints:

- qualifying: minimum lap time, fresh tyres and allowed energy use;
- race pace: minimum stint time with tyre-state consequences and energy balance;
- tyre saving: minimum time subject to wear/slip-power constraints;
- energy saving: minimum time with harvest target and lift/coast freedom;
- attack: gap closure and Overtake eligibility within legal constraints;
- defend: position/line constraints in defined zones.

IPOPT local optimality is not global optimality. Run multiple initialisations, mesh refinement and post-solve feasibility checks. An ideal lap is accepted only after World execution tracks the reference and the resulting lap time is within a tolerance fixed by a convergence/controller-tracking study.

### 7.3 Energy optimisation

Energy state `E_mj` is bounded by the 4 MJ usable window. For a step `dt_s`:

\[
E_{k+1}=E_k+\frac{(P_{harvest,kW}-P_{deploy,kW})dt_s}{1000}.
\]

Deployment is bounded by the speed/mode/sector rule cap, machine power, available energy and torque constraints. Harvest is bounded by machine limits, available store room, per-lap recharge allowance and applicable braking/engine conditions. Solver decisions use sensitivities measured through World perturbation runs (`seconds_saved_per_MJ` by segment); the OCP must not invent these sensitivities.

### 7.4 Reduced pace and strategy model

The frozen reference baseline for lap pace is:

\[
t_{d,c,a,r}=b_d+o_c+k_ca+q_ca^2+fr+\epsilon.
\]

Within a single green stint, tyre age and fuel remaining are collinear; only a wear/fuel combination is identified. Stops, compound variation or priors are required. The model must report prior dominance and uncertainty.

Use distinct model roles:

- `WorldPaceResponse`: measured from controlled World perturbations;
- `LabPaceModel`: fitted reduced lap/stint surrogate;
- `LabRaceModel`: vectorised full-field scenario evaluator.

The race evaluator models full driver/tyre inventory, pit loss, SC/VSC, traffic/passing/dirty air, stochastic driver errors and penalties to the level supported by World exports. Any unsupported condition returns an explicit status.

### 7.5 Monte Carlo comparison

For candidates A and B on the same scenarios, use paired outcomes:

\[
D_r = Outcome_{A,r}-Outcome_{B,r},\qquad SE(\bar D)=sd(D_r)/\sqrt N.
\]

Use common random numbers per replicate for neutralisations, traffic and other exogenous stochastic events. Keep random streams named and independent. Report distribution, expected points/time, probability best, regret, confidence/credible interval and Monte Carlo standard error. Do not force a ranking when the paired difference is not distinguishable.

## 8. Race-weekend systems in World

### 8.1 Grid and entrants

- 22 cars / 11 teams for the target 2026 field.
- Grid generation and starting state are separate from AI count limits.
- Validate unique driver IDs, team IDs, grid positions, car configs and strategy assignments.
- Audit all inherited array bounds, collision broad-phase, UI assumptions, serialization and headless runner capacities before increasing the inherited 11-car cap.

### 8.2 Fuel and mass

- Fuel mass is an explicit race state; car total mass changes as fuel burns.
- Fuel flow follows the effective ruleset and selected engine model.
- Starting fuel is a scenario parameter satisfying the configured race distance/strategy; it is not hardcoded from the illustrative 70 kg target.
- Record mass and fuel at each lap boundary and expose them to the Lab.

### 8.3 Tyre inventory and allocation

Every driver owns explicit tyre set IDs with compound, usage history, starting age, wear, temperature and availability. For standard dry events use the configured allocation (2 hard, 3 medium, 8 soft; maximum 13 dry sets used) only after verifying exact sporting-article scope. Special events override through dated event rules.

Candidate generation consumes actual set IDs, not abstract infinite compounds. The Lab must reject a candidate that cannot be executed with inventory or mandatory compound rules. World legality is final.

### 8.4 Pit stops

World pit stop includes pit entry, speed-limited lane, stationary service, tyre set change, release gap and pit exit. Pit loss is measured against a same-scenario bypass trajectory, not equated to lane duration. SC/VSC modify pit loss according to the simulated race state.

### 8.5 Race control

Implement finite-state transitions for `GREEN`, `YELLOW`, `VSC`, `SC`, `RED` (red remains unsupported in v1), `RESTART` and `CHEQUERED`. SC bunches field; VSC enforces delta; transitions, restart order and pit permissions are deterministic under the event config and seed.

Stochastic incidents, driver errors and neutralisation starts are explicit seeded event processes. Ideal no-error drivers without neutralisation are useful as a deterministic baseline, but stochastic settings remain enabled for strategy use-cases.

## 9. Circuit pipeline

Track pack includes:

- centreline, left/right boundary and widths;
- elevation/banking where sourced; missing values explicitly zero/flat with caveat;
- kerbs/runoff as labelled modelled geometry;
- pit lane, entry/exit, pit speed limit;
- sector boundaries, speed traps and DRS/active-aero-relevant zones where the simulation needs them;
- coordinate frames, direction, lap closure and geometry source/licence.

Generator starts from a pinned permitted geometry source (TUMFTM racetrack-database as proposed). A changed or stale circuit layout must fail the official-length check. Each generated track produces `track_data.json`, collider mesh and a validation report. Monaco is not included until an independently usable geometry/asset source is established.

## 10. Persistence and artifacts

### 10.1 Local layout

```text
runs/<run_id>/
  request.json
  manifest.json
  events.ndjson
  logs/stdout.log
  logs/stderr.log
  inputs/<content-hash>/...
  outputs/manifest.json
  outputs/laps.parquet
  outputs/pits.parquet
  outputs/race_control.parquet
  outputs/intervals.parquet
  outputs/grid.parquet
  outputs/traces/part-*.parquet
  outputs/ggv.json
  outputs/summary.json
  validation/report.json
```

### 10.2 Storage responsibilities

- Run repository stores metadata, status, parent/child links and artifact index.
- Artifact store stores immutable content-addressed files.
- Local development: filesystem + SQLite.
- Multi-user deployment: PostgreSQL metadata + S3-compatible artifact store.
- DuckDB reads Parquet for analytics/scorecards. It is not the transactional run registry.

All artifact writes use temporary paths and atomic rename/commit. Hash verification runs before a completed status is published.

## 11. API and agent tool surface

Minimum API:

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/v1/runs` | Validate and submit a run request |
| `GET` | `/v1/runs/{run_id}` | Read status and manifest |
| `GET` | `/v1/runs/{run_id}/artifacts` | List artifact refs/hashes |
| `GET` | `/v1/runs/{run_id}/artifacts/{artifact_id}` | Retrieve/download one artifact |
| `POST` | `/v1/runs/{run_id}/replay` | Create a replay child run from the exact manifest |
| `POST` | `/v1/runs/{run_id}/compare` | Compare compatible run outputs |
| `POST` | `/v1/strategies/search` | Start Lab Monte Carlo candidate search |
| `POST` | `/v1/strategies/replay` | Queue top candidates for World replay |
| `GET` | `/v1/configurations/{config_hash}` | Inspect immutable config and provenance |
| `POST` | `/v1/calibrations` | Start a calibration job on approved training split |
| `POST` | `/v1/calibrations/{id}/promote` | Human-approved config promotion only |

Agent tools should be wrappers over these routes:

- `run_world_race(request)`;
- `run_lab_qss(request)`;
- `solve_ideal_driver(request)`;
- `optimise_energy(request)`;
- `search_strategy(request)`;
- `replay_candidates(request)`;
- `compare_runs(request)`;
- `inspect_run(run_id)`;
- `investigate_sim_real_gap(request)`.

Tool outputs are bounded and typed. An agent cannot supply arbitrary shell commands, edit configs, bypass cuts or promote a calibration.

## 12. Telemetry publication boundary (producer-managed)

The telemetry workstream is not part of this implementation plan. Its only required interface to this system is a published immutable artifact bundle with:

- `publication_id` and semantic version;
- producer commit/version and generation timestamp;
- source/session manifest and quality report;
- typed event/session/lap/circuit IDs;
- `Cut` and `ex_ante`/`ex_post` definitions where relevant;
- published track and lap-trace artifacts plus provenance/uncertainty;
- frozen calibration/comparison circuit IDs and their split hash;
- versioned deployment estimates and their RQ/identifiability status if supplied.

Track B's bridge reads this bundle through a consumer adapter (`TelemetryPublicationAdapter`, W9). It does not fetch raw OpenF1, reconstruct laps, or change the producer's models. Missing publications produce a dependency status, not a duplicated implementation.

Track A also defines `StrategyBackend` (`src/parc/strategy/protocol.py`, frozen when Track A's task A2 merges). Track B implements it in `src/parc/bridge/` at W9, over the Lab and, for finalists, the World, so Track A's what-if engine and decision auditor can call Parc Fermé simulations. Track B never edits the protocol; a change is a reviewed interface change by both owners (D38).

## 13. Calibration and sim-versus-real bridge

Calibration is a Track B consumer system built after the World/Lab core. It operates only on published artifacts.

- Split is circuit-disjoint and pre-registered before fitting.
- Rule eras are separated; do not pool across incompatible technical/power-unit eras.
- Fit model parameters, not arbitrary source-code patches.
- Every parameter estimate reports identifiability, posterior/interval and prior influence.
- Calibration creates a new candidate config hash; it never mutates a historical config.
- A person approves promotion.
- Comparison circuit outputs are written to an immutable scorecard. If these circuits are later used for tuning, they are no longer held-out.
- Gap attribution identifies which mechanism is missing/underpowered; it never treats residual error as an automatic instruction to overfit.

## 14. Failure semantics

| Failure | Required behaviour |
|---|---|
| Config/hash mismatch | Reject before execution |
| Missing required rule | Reject as `UNSUPPORTED_RULE_CONFIGURATION` |
| Illegal tyre inventory or pit plan | Reject plan with exact reason |
| OCP infeasible | Preserve solver report; no candidate called optimal |
| World process timeout/crash | `FAILED`; preserve logs/partial artifacts; never mark completed |
| Invalid export schema/units | Quarantine artifact and fail run validation |
| Lab/World ranking disagreement | Return both rankings, paired stats and model-warning finding |
| No telemetry publication | Part 2 reports dependency missing; Part 1 remains runnable |
| Wet or red-flagged event when unsupported | `UNSUPPORTED` with event/lap and reason |
| Calibration/comparison overlap | Hard fail before fitting/scoring |

## 15. Test architecture

### 15.1 Python

- `pytest` unit and integration tests;
- `Hypothesis` property tests for rule breakpoints, battery energy, envelope interpolation, track geometry and strategy legality;
- `ruff` lint/format;
- `mypy` or `pyright` strict checking at package boundaries;
- frozen synthetic fixtures generated independently of the solver;
- deterministic seeds and explicit numerical tolerances.

### 15.2 TypeScript World

- preserve the upstream `npm run verify` suite on every patch;
- run type checks, unit/invariant tests, headless fixtures and 22-car integration tests;
- run fixed-step determinism checks independent of render frame rate;
- keep a recorded, seeded baseline fixture for every major subsystem extension.

### 15.3 Cross-runtime contracts

- JSON Schema validation on both sides;
- generated TS/Python model drift check in CI;
- World export parsed by Pydantic tests;
- Lab plan parsed/validated by World tests;
- reject mixed commits/config hashes and missing units;
- the conventions of section 5.5, on one shared fixture;
- verify parent run and artifact hashes.

### 15.4 Physics/solver gates

1. Invariants and rules.
2. Analytic oracles (skidpad, straight acceleration/braking, battery conservation, one-stop closed form).
3. Metamorphic tests (more power/grip does not worsen unconstrained ideal lap; increased mass does not improve an otherwise identical ideal lap; lower usable energy cannot permit greater deployment).
4. Numerical convergence (halve step size / refine mesh; results converge within a frozen tolerance).
5. Cross-solver agreement (QSS/OCP candidate vs World execution).
6. Held-out World seeds/circuits for Lab models.
7. Public plausibility bands as sanity checks only, never validation.

## 16. Numerical and physical acceptance criteria

- All internal units SI; power may use kW in named fields, energy MJ, but conversion occurs explicitly.
- Fixed-step integration is independent of display frame rate.
- Energy conservation residual below a configured numerical tolerance, with no SoC/window/recharge violations.
- No ERS deployment above any active cap at any step.
- No impossible tyre/vehicle state (negative wear, nonphysical pressure/temp, invalid loads) outside configured guards.
- Track closes and official length error is <=1% for first supported generated circuits.
- 22 unique entrants complete a full-distance dry race with no array/UI truncation.
- World QSS/OCP line tracking acceptance threshold is frozen after a pre-registered controller/mesh convergence study. Do not invent a tolerance before measuring controller error.
- Lab candidate ranking/regret is evaluated on held-out World seeds; the top-ranked strategy is not accepted solely because the fast model prefers it.

## 17. Observability and performance

Each run emits structured events for validation, queue/start/end, engine process, step/lap progress, export, schema validation and artifact commit. Record wall time, CPU time, peak memory, throughput, per-lap runtime and artifact size.

W0 benchmarks:

- one-car and 22-car full-distance race;
- 1, 10 and 100 runs if practical;
- median/p90 runtime, races/minute, memory and output size;
- same-seed repeatability;
- cost of trace profiles (`summary`, `race`, `traces`, `full`).

Use the measurements to bound top-K World reruns, not to weaken physical modelling pre-emptively. Queue infrastructure is added only when a measurable concurrency requirement appears.

## 18. Open implementation items that must be closed

- Exact upstream race command and input interface at commit `70b4bf7`.
- Full 22-car field assumptions across all World modules.
- Whether the inherited World can accept external line/speed/energy targets directly or needs a narrow reference-control hook.
- G-g-v exporter context dimensions (compound, tyre temperature, aero, setup, wet/dry).
- Exact event scope and legal handling of 2026 energy recharge reductions/exceptions.
- Asset licence compatibility with intended distribution (checked for the code and the 2026 car on 25 November, `docs/WORLD_INTEGRATION.md` and D41: RISE Motordrome keeps the World non-commercial).
- UI relationship between the strategy cockpit and inherited World viewer.
- Numeric tracking tolerance after W0/W5 convergence studies.

## 19. Carried from LLD v1

[LLD v1](archive/LLD-v1-2026-11-25.md) is superseded, but four of its sections are the starting specification for later phases, re-specified when each phase starts:

| LLD v1 section | Used by |
|---|---|
| 5 Correlation engine (compare, attribute, calibrate, validate, residual learner) | W9 |
| 6 Energy lab (environment, policies, comparison, series configurations) | W7, and RL after it |
| 7 Agents | W8 |
| 8 LLM gateway | W8 |

Its sections 2 to 4 (point-mass types, the lap solver on them, real-lap reconstruction) are replaced: the Lab's solver runs on the World's g-g-v envelope (section 7.1, D14), and reconstruction of real laps is Track A's.

# Parc Fermé: low-level design

Version 1, 2026-11-23. Implements `docs/HLD.md`. Equations referenced as MM §n are in `docs/MATHEMATICAL_MODEL.md`. The race layer (`parc/core`, `parc/f1`) is specified task by task in `PLAN.md` and is not repeated here; this document defines everything added around it and how it connects.

## 1. Repository layout

```
parc/
  core/            unchanged from PLAN.md: types, render (guard), store, llm, team, decisions, split (PLAN.md Task 6d)
  f1/              unchanged from PLAN.md: ingest, regimes, model, sim, validate, tools, team, evals
  physics/         domain-agnostic physics; never imports parc.f1
    track.py         TrackModel: distance grid, curvature, elevation, sectors, segments
    trace.py         LapTrace, shared by lapsim (sim side) and telemetry (real side)
    car.py           CarParams (mass-normalised), CarState
    aero.py          drag and downforce per aero mode
    powertrain.py    engine power map and electrical machine limits
    energy.py        EnergyConfig, EnergyState, energy bookkeeping and limits
    lapsim.py        quasi-steady-state lap solver
    sensitivity.py   Jacobian of speed and time with respect to parameters
  telemetry/       real-side lap reconstruction (reads the snapshot, writes nothing)
    align.py         samples to distance grid, gap masks, uncertainty
    features.py      segment features: apex speeds, straight-line acceleration, braking zones
    infer_energy.py  inferred deployment map from the real car
  correlate/       the self-evaluating simulator
    compare.py       sim-versus-real gaps per metre and per segment
    attribute.py     gaps to parameter changes, identifiability checks
    calibrate.py     fitting a challenger car version
    validate.py      held-out and cross-circuit tests, champion and challenger
    residual.py      grey-box neural correction
  energylab/       energy deployment test environment
    env.py           Gymnasium environment over lapsim
    policies.py      rule-based policies
    ocp.py           optimal control: CasADi collocation and dynamic programming
    rl.py            Stable-Baselines3 training and loading
    compare.py       policy comparison and segment attribution
    robustness.py    perturbation sweeps
  agents/          sim-versus-real team: roster, playbooks, tool registry (uses parc.core.team)
  gateway/         LLM gateway service
  mcp/             MCP server exposing read-only tools
  jobs/            queue, workers, job records
  api/             FastAPI app: routes, schemas, SSE
  obs/             metrics, logging, tracing helpers
  native/          optional Rust crate (PyO3) for the lap solver hot loop
config/
  series/          f1_2026.yaml, fe_gen3.yaml
  regimes.yaml     dated rule changes (PLAN.md)
  sim.yaml         race layer settings (PLAN.md)
  physics.yaml     priors and bounds for car parameters
  splits.yaml      calibration and comparison circuits per era; written by a person before any calibration
  tracks.yaml      official lap length and TUMFTM name per circuit
  models.yaml      LLM profiles
  gateway.yaml     budgets, routing, allowlist
deploy/
  compose.yaml     profiles: laptop, cluster
  nginx/nginx.conf
  prometheus/prometheus.yml
  grafana/dashboards/*.json
  slurm/*.sbatch
web/               React front end
tests/             mirrors parc/, plus fixtures/syn and fixtures/lapsyn
```

Import rules (import-linter): `core` imports nothing project-specific; `physics` imports only `core`; `telemetry`, `correlate`, `energylab` import `physics` and `core`; only `f1` and `agents` may import series-specific code; `api` imports everything; nothing imports `api`.

## 2. Core data types

All are pydantic models unless marked. Units in names where ambiguous.

### 2.1 Track

```python
class Segment(BaseModel):
    id: str                      # "T1", "S1-2" (straight between T1 and T2)
    kind: Literal["corner", "straight", "braking"]
    s_start_m: float; s_end_m: float

class TrackModel(BaseModel):     # arrays stored as lists in JSON, numpy in memory
    circuit: str; source: str    # "tumftm:Suzuka" etc.
    ds_m: float                  # grid spacing, default 1.0 (the lap solver's step, D09)
    s_m: list[float]             # distance along the racing line
    kappa_per_m: list[float]     # signed curvature
    elevation_m: list[float]
    sectors_m: tuple[float, float]   # sector 1 and 2 end distances
    segments: list[Segment]
    length_m: float
    curvature_sigma_per_m: list[float]   # curvature uncertainty (MM §4.7)
```

Built by `track.build(circuit) -> TrackModel` from the TUMFTM racing line, resampled at `ds_m`, smoothed, closed, and checked: closure gap under 1 m; length within 1 % of the official lap length (config); every corner with peak |κ| above a threshold becomes a corner segment; braking segments from the median of real braking zones once telemetry exists.

The TUMFTM line is read from a person's pinned copy in `data/sources/tumftm/<commit>/`. The geometry itself is in `track.from_line(circuit, xy_m, source, official_length_m, ds_m)`, so tests can pass a synthetic line. Where TUMFTM lacks a venue or fails the length check, the line is built from OpenF1 location of sessions outside the comparison side only, and those sessions are listed in `source`.

### 2.2 Car

```python
class AeroMode(StrEnum): CORNER; STRAIGHT

class CarParams(BaseModel):
    version: str                         # registry id, e.g. "MCL@suzuka-2026-q:v3"
    p_over_m_w_per_kg: dict[str, float]  # effective power per straight segment id, plus "default"
    cda_over_m: dict[AeroMode, float]    # m²/kg
    cla_over_m: float                    # m²/kg, corner mode
    mu: float                            # mechanical grip, per circuit
    mu_x: float                          # braking grip
    crr: float = 0.012
    mass_kg: float | None = None         # external constraint only, provenance required
    covariance: list[list[float]] | None
    param_order: list[str]               # order of covariance rows
    unidentified: list[str] = []         # parameters reported, not fitted
    provenance: Provenance               # MODELLED for priors, INFERRED after calibration
    source: str                          # "prior:physics.yaml" | "calibration:<run_id>"
    fitted_on: list[str] = []            # circuits this version was fitted on; check_disjoint against every comparison
```

### 2.3 Energy

```python
class EnergyConfig(BaseModel):           # loaded from config/series/*.yaml, each limit cited
    series: Literal["f1_2026", "fe_gen3"]
    max_deploy_kw: float; max_harvest_kw: float
    store_usable_mj: float               # usable state-of-charge window
    lap_harvest_limit_mj: float | None   # per-lap recharge limit where the rules set one
    lap_deploy_limit_mj: float | None
    superclip_max_kw: float | None       # full-throttle harvesting limit
    engine: Literal["ice_plus_electric", "electric_only"]
    effective_from: date; source: str    # regulation document and article
    efficiency: dict[str, float]         # charge, discharge, machine; documented assumptions

class EnergyState(BaseModel): soc_mj: float; lap_harvested_mj: float; lap_deployed_mj: float

class EnergyPolicy(Protocol):
    name: str
    def action(self, obs: "EnergyObs") -> float: ...   # in [-1, 1]: -1 full harvest, +1 full deploy
```

Constants that depend on regulations live only in `config/series/*.yaml` with `source` and `effective_from`. Two files per change date if a rule changes mid-season (the Miami 2026 package is one such date).

### 2.4 Laps and comparisons

```python
class LapTrace(BaseModel):
    origin: Literal["real", "sim"]; circuit: str; ds_m: float
    s_m: list[float]; v_mps: list[float]
    v_sigma_mps: list[float]             # real: sampling and alignment uncertainty; sim: from parameter covariance
    valid: list[bool]                    # real: False inside sample gaps beyond the gap rule
    throttle: list[float] | None; brake: list[bool] | None
    power_kw: list[float] | None         # sim only
    soc_mj: list[float] | None           # sim only
    lap_time_s: float; sector_times_s: tuple[float, float, float]
    meta: dict                           # session key, driver, lap, car version, policy, snapshot id

class SegmentGap(BaseModel):
    segment_id: str; kind: str
    dt_s: float; dt_sigma_s: float       # sim minus real time through the segment
    dv_min_mps: float | None             # corners: apex speed gap
    dv_exit_mps: float | None            # straights: end speed gap
    significant: bool                    # |dt| > 2 sigma

class Attribution(BaseModel):
    delta_theta: dict[str, float]        # parameter changes that best explain the gaps
    delta_sigma: dict[str, float]
    explained_fraction: float            # share of gap variance explained
    unexplained_segments: list[str]      # candidates for missing physics
    identifiability: dict[str, Literal["identified", "weak", "unidentified"]]
    correlations: dict[str, float]       # strongest parameter correlations, "a|b": r

class CorrelationReport(BaseModel):
    run_id: str; real: LapTrace; sim: LapTrace
    gaps: list[SegmentGap]; attribution: Attribution
    figures: list[Figure]                # for agents and UI; every number tagged
    notes: list[str]
```

## 3. Physics and lap simulator

### 3.1 Lap solver

`lapsim.solve(track, car, energy_cfg, policy, conditions, energy0) -> LapTrace`

Algorithm (MM §4.1, §4.5, §5; `docs/DECISIONS.md` D09), on the distance grid at Δs = 1 m:

1. Corner limit per point: `v_max(s)` from `v²κ ≤ μ(g + κ_L v²)`, with `κ_L = ½ρ(C_L A/m)`; infinite where curvature is below the aero term.
2. Forward pass, Heun's method in v²: predictor `w = v[i]² + 2 a_x(v[i], s[i]) Δs`, corrector `v[i+1]² = v[i]² + (a_x(v[i], s[i]) + a_x(√w, s[i+1])) Δs`, capped by `v_max`. `a_x = min(P_w/(m v), u_max) − κ_D v_air² − C_rr g − g sin θ` (MM §4.1). `P_w` is the effective power for the segment: engine map plus the electrical deploy chosen by the policy, limited by `EnergyConfig`, the C5.2.8 caps and state of charge. `u_max` is the rear-axle traction limit with longitudinal load transfer, scaled by the friction ellipse `e = √(1 − (v²κ / (μ(g + κ_L v²)))²)`. The code asserts `1 − μ_x e h/ℓ > 0` and evaluates `P_w/(m v)` only above a small speed floor.
3. Backward pass from the lap end, Heun's method likewise, with `a_b(v)` the tyre braking force from the smaller of the front and rear axle limits at brake balance β (a prior, MM §4.5), each axle with its own ellipse factor, plus drag, rolling resistance and gradient. Braking harvest is credited to energy up to `max_harvest_kw`.
4. Speed is the minimum of the three envelopes; repeat passes 2 and 3 until the energy trajectory converges (at most 5 iterations; usually 2).
5. Time per step `2Δs/(v_i + v_{i+1})`; sector and lap times by summation.
6. Aero mode: straight mode on straight segments, corner mode elsewhere (configurable per circuit).
7. Starting speed: flying lap, iterate until start and end speed match within 0.1 m/s.

The solver uses exactly the estimator's equations (MM §5), so the forward and inverse models cannot disagree.

Properties enforced by tests: energy never negative and never above the usable window; lap harvest and deploy within limits; halving Δs changes lap time by less than 0.05 %; time reversibility of the braking envelope on a symmetric test track; acceleration out of a slow corner never exceeds what rear-axle grip allows.

Performance target: one lap at Δs = 1 m under 80 ms in NumPy (the earlier 20 ms at 2 m with one evaluation per step, scaled for twice the points and two evaluations per step). If profiling misses it, port passes 2 and 3 to `parc/native` (Rust, PyO3), keeping the Python version as the reference implementation and a test that both agree to 1e-9.

### 3.2 Sensitivity

`sensitivity.jacobian(track, car, ...) -> (J_v: array[N, P], J_t: array[S, P])` by central finite differences on the mass-normalised parameters, relative step 1e-3. Used by attribution, uncertainty propagation and what-ifs.

## 4. Real-side reconstruction

`telemetry.align.reconstruct(snapshot, cut, driver, lap, track) -> LapTrace` (every read takes a `Cut`; a lap after the cut is refused)

1. Read `car_data` and `location` for the lap through the snapshot (cut-filtered, partition-filtered).
2. Project each position sample onto the racing line: nearest point by k-d tree, then local refinement; reject samples more than 15 m from the line.
3. Distance for each speed sample: interpolate position-derived distance in time; cross-check against integrated speed and use the integral where they disagree by more than 2 %.
4. Resample speed onto the grid. Inside a gap longer than 2 samples (about 0.55 s), mark `valid = False`; never interpolate across it.
5. `v_sigma`: sampling uncertainty from MM §4.6 (larger near corner minima), plus alignment uncertainty.
6. Lap time from the timing data, not from the trace.

`telemetry.infer_energy.deployment_map(real, sim_without_deploy) -> list[(segment_id, inferred_power_kw, sigma)]`: on straights, the power the real trace implies (from acceleration and the fitted drag) minus the model's engine-only power. Always `INFERRED`, with the caveat from MM §4.3.

Battery estimate for a real 2026 car: the inferred deployment map above (`INFERRED`), plus a state-of-charge trace from running the energy model along the real lap with that deployment (`MODELLED`, caveat: the car's real battery state is not public). Neither is ever labelled measured.

## 5. Correlation engine

### 5.1 Compare

`compare.gaps(real, sim, track) -> list[SegmentGap]`, using only `valid` points. Segment time gaps from integrating `1/v` over each segment in both traces; uncertainty from both traces' sigmas. It calls `check_disjoint(car.fitted_on, [circuit])` and refuses, with `OverlapError`, a sim trace from a car version fitted on this circuit.

### 5.2 Attribute

Linearised weighted least squares for parameter changes:

```
minimise  || W^½ (Δv_obs − J_v Δθ) ||²  +  Δθᵀ Λ Δθ
```

- `Δv_obs` is sim minus real on valid points; `W` from `v_sigma`; `Λ` from parameter priors.
- Identifiability: eigen-decomposition of `J_vᵀ W J_v`; parameters dominated by eigenvalues below a threshold are `unidentified`; pairwise correlations from the inverse.
- Explained fraction and unexplained segments from residuals after the fit. A segment whose residual exceeds 2 sigma after the fit is a **missing-physics** candidate.

Attribution answers "which parameter changes would explain this gap"; calibration (5.3) actually refits.

### 5.3 Calibrate

`calibrate.fit(laps: list[(LapTrace real, circuit)], prior: CarParams, cfg) -> CarParams (challenger)`

- Nonlinear least squares (`scipy.optimize.least_squares`, trust-region reflective, bounds from `physics.yaml`) over mass-normalised parameters, using the lap solver inside the residual.
- Laps: qualifying, clean (no car within 1.0 s ahead, green flag, dry), both team-mates.
- Grip `μ` per circuit; power per straight per circuit; drag per mode and downforce shared across circuits (these are the transfer hypotheses under test).
- Covariance from the Jacobian at the optimum; bootstrap over laps as a check.
- Laps come only from the `calibrate` circuits of `config/splits.yaml`; `fit` calls `check_disjoint` and raises on any `compare` circuit. The challenger records its circuits in `fitted_on`.

### 5.4 Validate, champion and challenger

`validate.compare_versions(champion, challenger, holdout_laps) -> ValidationResult` with lap-time error, segment time error, speed-trace RMSE, interval coverage, per circuit.

Promotion rule: the challenger replaces the champion only if (a) its held-out segment-time error is lower by more than the paired standard error, (b) no identified parameter crosses its bounds, and (c) interval coverage on held-out laps is between 80 % and 98 % for nominal 95 % intervals. Otherwise it is stored as rejected with the reason. All versions live in MLflow; the champion pointer lives in Postgres.

Holdout laps come only from the `compare` circuits; `compare_versions` calls `check_disjoint(challenger.fitted_on, holdout circuits)` first. A challenger that passes the rule is eligible, not promoted: a person confirms the promotion, and `car_versions` records who and when.

Missing-physics register: segments and conditions where the challenger improves training circuits but not held-out ones, accumulated across runs.

### 5.5 Residual learner (deep learning)

Grey-box model: `v(s) = v_physics(s; θ) + g_φ(features(s))`.

- `g_φ`: a small MLP (3 layers, 64 units) over local features: curvature and its derivative ahead and behind, speed from physics, segment kind, gradient, aero mode, distance to the next braking zone.
- Trained on residuals from training circuits after calibration, with weight decay and a penalty keeping corrections small.
- Accepted only if it improves held-out circuits under the same promotion rule. Its output is `MODELLED` with the caveat "learned correction, not physics".
- It never changes `θ`, so identified parameters stay interpretable.

## 6. Energy lab

### 6.1 Environment

`energylab.env.EnergyEnv(gymnasium.Env)`:

- Step: one segment slice of `step_m` (default 50 m) along the lap.
- Observation `EnergyObs` (vector, normalised): speed, state of charge, lap energy harvested and deployed so far, distance to the end of the lap, curvature profile of the next 500 m (10 samples), current aero mode, segment kind.
- Action: one continuous value in [−1, 1] (harvest to deploy), mapped to power within the limits; illegal actions are clipped and the clipping is reported in `info`.
- Reward: minus the time taken by the slice; terminal penalty proportional to violation of end-of-lap charge target (charge-neutral by default, configurable for qualifying).
- Episodes: one flying lap, or N laps for race stints. Seeds control perturbations.
- Internally the environment advances the lap solver slice by slice, so policies and the solver share one physics.

### 6.2 Policies

| Policy | Where | What |
|---|---|---|
| `RuleLongestStraights` | `policies.py` | Deploy on straights in order of length until the budget is used; harvest under braking |
| `RuleProportional` | `policies.py` | Deploy proportional to expected time gain per joule on each straight |
| `DPOptimal` | `ocp.py` | Dynamic programming over a state-of-charge grid (200 levels) and segments; exact for the discretised model |
| `CollocationOptimal` | `ocp.py` | CasADi direct collocation on the distance grid with IPOPT; continuous, used to check DP |
| `PPOPolicy`, `SACPolicy` | `rl.py` | Stable-Baselines3, vectorised environments, fixed seeds, trained on the cluster |

### 6.3 Comparison and explanation

`compare.run(circuit, car, cfg, policies, perturbations) -> EnergyComparison`

- Per policy: lap time, energy deployed and harvested, final state of charge, constraint violations.
- Per segment, for each pair of policies: time difference, energy spent difference, time gained per megajoule. The explanation of "where the gain comes from" is this table, sorted by contribution, plus speed and charge traces overlaid.
- Robustness (`robustness.py`): grid of perturbations (grip ±5 %, drag ±5 %, headwind on the main straight, starting charge ±10 %). Optimal-control policies are computed on the nominal model and run on the perturbed one; RL runs as trained. Report the degradation of each.
- Claims allowed: "on this model car, policy X is Y s faster at circuit Z, gained mainly at segments A and B". Not allowed: anything about a real team's deployment, except through the inferred real map (section 4), labelled inferred.

### 6.4 Series configurations

`config/series/f1_2026.yaml` and `f1_2026_from_miami.yaml` carry the F1 limits with dates and sources. `fe_gen3.yaml` carries Formula E limits from published specifications, `engine: electric_only`, race-level energy allocation as a multi-lap constraint. Formula E circuits are built from TUMFTM tracks where available; there is no Formula E telemetry, so Formula E results are model-only and the UI says so.

## 7. Agents

Built on `parc.core.team` (PLAN.md Task 16). New roster in `parc/agents/roster.py`:

| Role | Tools | Reads |
|---|---|---|
| `principal` | none | findings only |
| `real_race` | `real_lap_summary`, `real_segment_speeds`, `real_braking_zones`, `inferred_deployment` | measured and inferred data only |
| `simulation` | `sim_lap`, `sim_energy_policy`, `sim_whatif` | model outputs only |
| `correlation` | `compare_laps`, `attribute_gaps`, `validation_status`, `missing_physics` | both, through the correlation engine |
| existing strategy roster | as in `docs/AGENTS.md` | unchanged |

Playbooks:

| Playbook | Order |
|---|---|
| `sim_vs_real` | principal → real_race → simulation → correlation → principal |
| `energy_review` | principal → simulation (policies) → correlation (inferred real map, robustness) → principal |
| existing four | unchanged |

Rules as in `docs/AGENTS.md`: one pass, own tools only, numbers by placeholder, guard on all model text. The correlation agent's challenge is the attribution's unexplained segments and identifiability flags, not an opinion.

## 8. LLM gateway

Service `parc/gateway`, OpenAI-compatible `POST /v1/chat/completions` with headers `X-Run-Id`, `X-Agent`.

- Routing (`config/gateway.yaml`): role to model profile, for example `principal: hpc-large`, others `local-small`; frontier profiles only if listed.
- Budget per run (tokens and cost), checked before each call.
- Cache: key = sha256(model, schema, messages); `mode: replay` serves only from cache (tests, CI, offline evaluation).
- Audit: hash-chained JSON lines, file-locked appends; prompt hashes only.
- Allowlist of upstream hosts; everything else is refused.
- Metrics: tokens, cost, latency, cache hits, refusals, per agent and model.

## 9. Jobs

`parc/jobs`: Arq workers on Redis.

| Job kind | Input | Output | Typical place |
|---|---|---|---|
| `sim_race` | cut, driver | strategy values | laptop |
| `sim_lap` | circuit, car version, policy | LapTrace | laptop |
| `correlate` | session, driver, lap, car version | CorrelationReport | laptop |
| `calibrate` | team, training and held-out circuits | challenger CarParams, ValidationResult | cluster for multi-circuit |
| `energy_compare` | circuit, car, policies, perturbations | EnergyComparison | laptop |
| `energy_train` | series, circuit, algorithm, seeds | policy artefact | cluster, Slurm |
| `residual_train` | calibration run | residual model | cluster |

Job record in Postgres (`jobs` table). Progress events on stream `jobs:{id}`. Cluster jobs are submitted as Slurm scripts from `deploy/slurm/`, write artefacts to MLflow, and report status back through the same table.

## 10. Event streams

`EventBus` protocol with `publish(stream, event)` and `subscribe(stream, from_id)`; implementation `RedisStreamsBus`.

| Stream | Events |
|---|---|
| `jobs:{id}` | queued, started, progress (percent, message), finished, failed |
| `brief:{run_id}` | agent_step_started, agent_step_finished (role, figures ids, finding), recommendation |
| `replay:{session_key}` | lap_completed, pit, race_control, position_snapshot, at chosen replay speed |

The API turns streams into server-sent events for the browser. Replay events carry `replay: true`.

## 11. API

All under `/api`. Errors use one envelope: `{status, code, message, details}` with `status` in `ok | degraded | needs_clarification | unsupported | error`.

| Method and path | Purpose |
|---|---|
| `POST /ask` | Question to the team; returns a `Brief` (PLAN.md Task 18); with the job service it also returns `run_id`, streamed at `GET /briefs/{run_id}/events` |
| `GET /briefs/{run_id}`, `POST /briefs/{run_id}/decision` | Brief and recorded decision (PLAN.md) |
| `GET /events`, `GET /events/{event}/drivers`, `GET /events/{event}/scene` | Catalogue and scene (PLAN.md Task 18) |
| `GET /tracks/{circuit}` | TrackModel for the 3D view and charts |
| `POST /laps/real` | Reconstructed real LapTrace |
| `POST /laps/sim` | Job: simulated LapTrace |
| `POST /correlate` | Job: CorrelationReport |
| `POST /calibrate` | Job: challenger and validation |
| `GET /cars/{team}/versions` | Champion, challengers, rejected, with metrics |
| `POST /energy/compare` | Job: EnergyComparison |
| `POST /energy/train` | Job: RL training (cluster profile only) |
| `GET /jobs/{id}`, `GET /jobs/{id}/events` | Job status and progress |
| `POST /replay/{session_key}` | Start a replay stream |
| `GET /healthz`, `GET /readyz`, `GET /metrics` | Liveness, readiness (database, Redis, snapshot, gateway), Prometheus |

## 12. Storage

Files: `data/raw/<source>/...` (as downloaded), `data/sources/<name>/<commit>/` (TUMFTM and TracingInsights, cloned once by a person), `data/snapshots/<id>/gold/...` (parquet, partitioned by event and session; manifest with hashes), `data/tracks/<circuit>.json`, `mlruns/` (MLflow).

Postgres tables:

| Table | Key columns |
|---|---|
| `runs` | run_id, kind, created_at, snapshot_id, git_sha, config_hash, model_profile, image_digest, status |
| `briefs` | run_id, question, query, status, answer, payload (jsonb) |
| `decisions` | run_id, user_ref (minimal), choice, decided_at |
| `car_versions` | version, team, circuit_scope, mlflow_run, role (`champion`/`challenger`/`rejected`), reason, confirmed_by, confirmed_at |
| `missing_physics` | id, segment_kind, condition, evidence_run_ids, first_seen, count |
| `jobs` | id, kind, input (jsonb), status, progress, result_ref, error, started_at, finished_at |
| `energy_policies` | id, series, circuit, algorithm, seed, mlflow_run, metrics (jsonb) |

Migrations with Alembic.

## 13. Observability

Prometheus metrics (prefix `parc_`):

| Metric | Type | Labels |
|---|---|---|
| `brief_latency_seconds` | histogram | playbook, stage (`tools`, `llm`, `sim`) |
| `llm_tokens_total`, `llm_cost_inr_total` | counter | agent, model |
| `guard_rejections_total` | counter | agent |
| `jobs_total`, `job_duration_seconds` | counter, histogram | kind, status |
| `queue_depth` | gauge | queue |
| `lapsim_solve_seconds` | histogram | circuit |
| `calibration_holdout_error_seconds` | gauge | team, circuit |
| `champion_version_info` | gauge | team, version |

Grafana dashboards: service health, cost and latency per brief, job queue, model quality (held-out error over time, a drift signal when a new snapshot's error rises beyond the champion's interval).

Logs: structlog JSON with `trace_id`, `run_id`, `job_id`. OpenTelemetry trace ids propagate from Nginx through API, agents, gateway and jobs.

## 14. Deployment

`deploy/compose.yaml`, profile `laptop`:

| Service | Image | Notes |
|---|---|---|
| `nginx` | nginx | ports 80 and 443; `/` web, `/api` api; `proxy_buffering off` for SSE paths |
| `web` | built static files served by nginx | — |
| `api` | project image | internal network only |
| `worker` | project image | 2 replicas |
| `gateway` | project image | only service on the egress network; reaches Ollama at `host.docker.internal` on macOS |
| `mcp` | project image | not exposed through nginx by default |
| `redis`, `postgres` | official | volumes |
| `prometheus`, `grafana` | official | grafana on an internal port |

Profile `cluster` adds GPU workers and a vLLM service; heavy jobs go through `deploy/slurm/`. Memory budget on the 8 GB laptop: about 2.5 GB for the stack without models; the local model runs on the host.

## 15. Testing

| Layer | Tests |
|---|---|
| Physics | Closed-form cases (constant-radius corner speed, drag-limited top speed), energy bounds, grid convergence, Rust and Python solvers agree |
| Telemetry | Gap rule never interpolates across gaps; projection on a synthetic track; distance cross-check; reconstruction of lap N unchanged when later laps are scrambled |
| Split | A circuit on both sides of `splits.yaml`, a fit given a `compare` circuit, or a comparison with a version fitted on that circuit raises `OverlapError`; gate metric `overlap_free` |
| Correlation | Synthetic ground truth: traces from known parameters by an independent generator, downsampled to 3.7 Hz with noise; calibration recovers parameters within intervals; coverage of intervals |
| Correlation, game | LibreCorsa headless laps (known parameters) as a richer world; effective parameters stay within stated tolerance |
| Validation | Promotion rule rejects a challenger that only fits training circuits (planted case) |
| Residual learner | Rejected when it fails held-out circuits (planted case) |
| Energy lab | DP and collocation agree within tolerance; RL is reproducible with a seed; no policy violates limits; comparison sums of segment gains equal lap-time differences |
| Agents | Number guard on every role; read-only tool sets; playbook order; replay-mode gateway |
| API | Status envelope for bad input, budget exhaustion, model outage; health and readiness |
| Gate | Synthetic metrics against `evals/baseline.json`; fails on any regression, leak, or unsourced number |

CI runs everything except cluster jobs and live model calls, with the gateway in replay mode.

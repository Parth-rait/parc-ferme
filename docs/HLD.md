# Parc Fermé: high-level design

Version 1, 2026-11-23. Companion documents: `docs/LLD.md` (how each part is built), `docs/MATHEMATICAL_MODEL.md` (the equations), `PLAN.md` (the build tasks for the race layer).

## 1. What the system is

**A motorsport engineering system that measures why its own simulation differs from reality, and improves it.**

Every simulator gets real cars wrong somewhere. Teams spend large effort finding where, and why. Parc Fermé does this in the open, on public data, at three levels:

| Level | Simulates | Compared with | The gap tells you |
|---|---|---|---|
| Race | Finishing order and race time under a strategy | The real race | Whether tyre, pit-loss and traffic models are right |
| Lap | Speed along every metre of a lap | The real car's speed trace | Whether power, drag, grip, downforce and braking are right |
| Energy | Where energy is harvested and deployed along a lap | Where the real car appears to run short of power | Whether the energy model and deployment strategy are right |

On top of the comparison sits an engineering team of AI agents. A real-race agent reads only measured data. A simulation agent reads only model outputs. A correlation analyst compares them and explains each gap. A team principal combines their work, and a person makes the final call. No agent produces a number; tools do.

The energy lab is the second product on the same engine: a test environment where conventional deployment strategies, optimal control and learned (reinforcement learning) policies are compared on the same simulated car, and the lap-time difference is traced to the exact corners and straights where it comes from.

### What makes it different

1. **The simulator grades itself.** Every calibration is tested on a circuit it was not fitted on. A correction that does not carry over is reported as missing physics, not accepted as a fix.
2. **Honest identifiability.** The system says which car properties the data can reveal (power and drag relative to mass, grip, downforce effect) and which it cannot (absolute mass, battery state, setup). For 2026 cars the battery is estimated by the model, never measured: deployment inferred from the trace is `INFERRED`, a state-of-charge trace is `MODELLED`.
3. **Energy maps from both sides.** An optimised deployment map from the model, set beside an inferred deployment map from the real car, segment by segment.

### What it is not

Not a racing game, not a dashboard, not a chatbot over F1 data, not a digital twin of any real team's car or battery, not a live race tool.

## 2. Users and questions

Primary user: a race or performance engineer at a smaller team, or at a simulation company, working after a session.

| Question | Answered by |
|---|---|
| "Why is our simulated lap 0.4 s faster than the real one, and where?" | Correlation engine, lap level |
| "Is our simulator's grip too high in fast corners, or is it downforce?" | Correlation engine, attribution |
| "Does this correction hold at another circuit?" | Calibration with cross-circuit validation |
| "Where should energy be deployed at Suzuka, and how much time does it buy?" | Energy lab |
| "Does a learned policy beat optimal control, and where exactly?" | Energy lab comparison |
| "When should we have pitted?" | Race layer (PLAN.md) |
| "What did the real car do on lap 18 versus our model?" | Real-race agent and simulation agent together |

## 3. Architecture

```
                         Person (browser)
                               |
                            Nginx  ── TLS, static files, rate limits, /api routing
                    ┌──────────┴───────────┐
                 Web app                 API service ── health, metrics, server-sent events
            (React, three.js)               |
                                ┌───────────┼───────────────┬───────────────┐
                           Agent layer   Job service     Read services    MCP server
                         (playbooks)   (queue + workers)  (data, results)  (read-only tools)
                                │           │
                           LLM gateway      ├── Race simulator      (lap-level Monte Carlo)
                   (budget, routing,        ├── Lap simulator       (distance-based physics)
                    cache, audit log)       ├── Correlation engine  (align, compare, attribute,
                                │           │                        calibrate, validate)
                     Model servers          ├── Energy lab          (environment, baselines,
                (Ollama on laptop,          │                        optimal control, RL)
                 vLLM on cluster,           └── Residual learner    (grey-box neural correction)
                 optional frontier API)                 │
                                                        │
                    ┌───────────────────────────────────┴─────────────────────┐
              Data platform                                        State and results
     raw files → checked parquet (hashed snapshots)        Postgres: runs, briefs, decisions,
     DuckDB for queries                                    model versions, jobs
     TUMFTM tracks, OpenF1, TracingInsights               MLflow: calibrations, policies, metrics

              Observability: Prometheus metrics, Grafana dashboards, JSON logs with trace ids
```

### 3.1 Components

| Component | Responsibility | Talks to |
|---|---|---|
| Nginx | Single entry point, TLS, static web files, `/api` proxy, rate limits, SSE pass-through | Web, API |
| Web app | Chat, agent trace, charts, 3D track and car, energy maps, sim-versus-real overlays | API |
| API service | REST and SSE endpoints, request validation, status contract, health and readiness | Everything below |
| Agent layer | Playbooks: strategy team (existing), sim-versus-real team (new). Runs agents, enforces the number guard | Gateway, tools |
| LLM gateway | Budget per brief, model routing per role, response cache and replay, hash-chained audit log, host allowlist | Model servers |
| Job service | Queue and workers for anything slow: simulations, calibrations, RL training | Engines, state store |
| Race simulator | Lap-level Monte Carlo race engine, strategies, decision reviews | Data platform |
| Lap simulator | Quasi-steady-state lap solver on a track model with a car model and an energy policy | Physics models |
| Correlation engine | Aligns real and simulated laps by distance, measures gaps, attributes them to parameters, calibrates, validates across circuits | Lap simulator, data platform |
| Energy lab | Gymnasium environment over the lap simulator; rule-based, optimal-control and RL policies; segment-level explanation | Lap simulator |
| Residual learner | Small neural network that learns what the physics misses, accepted only if it improves held-out circuits | Correlation engine |
| MCP server | The same tools exposed by protocol, read-only, for outside clients | Tools |
| Data platform | Download once, check, freeze into hashed snapshots; queries through DuckDB | Files |
| State store | Postgres for application state; MLflow for experiments, model versions and policies | Services |
| Observability | Metrics, dashboards, logs, traces | All services |

## 4. Key flows

### 4.1 Sim versus real (the core)

1. Choose a session, driver and lap (usually the best qualifying lap).
2. Real side: align the car's speed, throttle and position samples onto the track's distance grid, marking gaps.
3. Simulated side: solve the lap with the current car model and energy policy.
4. Compare along the lap: speed gap per metre, time gap per corner and straight.
5. Attribute: corner gaps point to grip and downforce, straight gaps to power and drag, braking-zone gaps to braking, end-of-straight losses to energy deployment.
6. Report what is explained by parameter error and what is not.

### 4.2 The simulator improves itself

1. New session data arrives in a new snapshot.
2. Calibrate the car model on the training circuits (a challenger version).
3. Test the challenger and the current version (the champion) on held-out circuits.
4. Promote the challenger only if it wins on held-out circuits by more than noise, with every identifiability check passing. The rule makes it eligible; a person confirms the promotion, and the choice is stored.
5. If it wins on training circuits but loses on held-out ones, record **missing physics** at the segment types where it fails. That list is the roadmap for the model, and the residual learner's training target.

This is calibration and model selection, not reinforcement learning. It is deliberately conservative: a wrong correction that fits one circuit is worse than no correction.

### 4.3 Energy lab

1. Pick a series configuration (F1 2026 hybrid; Formula E as a model-only configuration), a circuit and a car version.
2. Run three kinds of policy on the same simulated car: a rule-based policy (deploy on the longest straights, harvest under braking), optimal control (the best possible for a known model), and an RL policy trained in the environment.
3. Compare lap time, energy used and state of charge, segment by segment.
4. Test robustness: perturb grip, drag, wind and starting charge. Optimal control knows the nominal model; RL is judged on whether it degrades less when the model is wrong.
5. Set the optimised deployment map beside the inferred real deployment map from 4.1.

### 4.4 Asking the team

A question in the chat runs a playbook. For sim-versus-real questions: principal (intake) → real-race agent (measured figures) → simulation agent (modelled figures) → correlation analyst (gaps, attribution, what would falsify it) → principal (summary and recommendation) → person decides. Agent steps stream to the browser as they finish.

## 5. Data

| Source | What | Access | Notes |
|---|---|---|---|
| OpenF1 | Sessions, laps, stints, pits, positions, intervals, race control, weather, car data at about 3.7 Hz, position | Free for historical data, no login | Real-time access is paid; `car_data` and `intervals` are added shortly after each session |
| TracingInsights 2026 | 2026 telemetry per lap including 3-axis acceleration | Free, clone from GitHub | Cross-check for OpenF1; acceleration channels help identification |
| TUMFTM racetrack-database | Centrelines, widths, racing lines | Free, LGPL-3.0 | About 20 F1 circuits |
| FIA documents | Regulations and energy limits by date | Public PDFs | Source for every energy-rule constant |
| Formula E | Published car specifications and results only | Public | No open telemetry exists, so Formula E is model-only and never correlated |
| LibreCorsa | Ground-truth generator with known parameters | MIT snapshot in `references/` | Used for testing, never as evidence about real cars |

There is no live data source in this design. "Live" demonstrations replay a past session at chosen speed through the event stream, clearly labelled as a replay.

Synthetic data is allowed only as labelled test data with known ground truth. Real data is never altered to fit a model.

## 6. Technology choices

| Concern | Choice | Why | Not chosen, and why |
|---|---|---|---|
| Main language | Python 3.11 | Every numerical, ML and agent library; the course stack | — |
| Numerics | NumPy, SciPy | Vectorised simulation, least squares, optimisation | — |
| Optimal control | CasADi with IPOPT, plus dynamic programming over state of charge | CasADi is the standard for vehicle optimal control; dynamic programming is a simple, exact check on a coarse grid | Commercial solvers |
| Deep learning | PyTorch | Residual learner and RL networks | TensorFlow: no advantage here |
| RL | Gymnasium environment, Stable-Baselines3 (PPO, SAC) | Standard interfaces, reproducible seeds, well documented | Hand-written RL: more bugs, no benefit |
| Fast inner loops | NumPy first; Rust through PyO3 and maturin only where profiling shows the lap solver is the bottleneck | Rust gives safe, fast native code callable from Python, without C++ build pain | C++: harder builds, no benefit over Rust here |
| Data at rest | Parquet files, DuckDB | Columnar, fast, embedded, zero operations | TimescaleDB: a server for data that is written once |
| Application state | Postgres | Runs, briefs, decisions, model versions, jobs; scales without redesign | SQLite: fine on a laptop, but concurrent workers need a server |
| Experiments and model registry | MLflow, file-backed | Versioned calibrations and policies with metrics; champion and challenger | Weights & Biases: hosted, data leaves the machine |
| Job queue | Redis with a worker pool (Arq); Slurm job arrays on the cluster for large sweeps | Light, async, enough for this load; Slurm is what the cluster already runs | Celery: heavier; Ray: too heavy for 8 GB |
| Event stream | Redis Streams behind an `EventBus` interface | Session replay, job progress, agent steps; Redis is already present | **Kafka**: no live source exists to feed it, and it costs memory and operations a laptop cannot spare. The interface lets Kafka or Redpanda replace Redis if a paid live feed is ever added |
| API | FastAPI, server-sent events | Typed, async, simple streaming | — |
| Front end | React, Vite, TypeScript, three.js through react-three-fiber, Recharts | As planned | — |
| Reverse proxy | Nginx | TLS, static files, routing, rate limits, buffering control for SSE | Traefik: equivalent; Nginx is more familiar |
| Metrics | Prometheus, Grafana | Standard; cost, latency, queue depth, calibration quality | — |
| Logs and traces | structlog JSON, OpenTelemetry trace ids | One id follows a request through agents, gateway and jobs | — |
| Models | Ollama on the laptop (host, not container, on macOS), vLLM on the cluster; frontier API optional behind the gateway | Local by default; frontier only by explicit configuration | — |
| Tool protocol | MCP server, read-only | Course requirement; outside clients use the same tools | — |
| Packaging | uv, Docker Compose with `laptop` and `cluster` profiles | One command to start | Kubernetes: unnecessary at this scale |

### 6.1 Scaling

The heavy work (Monte Carlo races, calibration sweeps, RL training) is embarrassingly parallel. It scales by adding workers on the laptop and by Slurm job arrays and GPUs on the college cluster, with no change to the API. The API, gateway and database stay small. Snapshots are immutable files, so any number of workers read them without locking.

### 6.2 Deployment profiles

| Profile | Runs | Model | Heavy jobs |
|---|---|---|---|
| Laptop | Nginx, web, API, gateway, MCP, Redis, Postgres, two workers, Prometheus, Grafana | Small local model through Ollama on the host | Small; demos and tests |
| Cluster | The same, plus workers on compute nodes | vLLM on one GPU | Calibration sweeps, RL training, full evaluations |

## 7. Trust and safety

- Every number shown is a tool output tagged measured, inferred or modelled; a guard rejects model text containing any other number.
- Reads take a knowledge cut; nothing after the decision point is visible to an ex-ante answer.
- Agents and MCP tools are read-only. The only action is recording a person's decision, enforced in code.
- The gateway allows only configured model hosts; the app container has no route out.
- Untrusted inputs: the question, text inside data, tool output. Defences: the guard, fixed playbooks, the options list, refusals for unsupported cases.
- Every result records snapshot id, git commit, configuration hash, model version and image digest, so it can be reproduced.

## 8. Phases

| Phase | Delivers | Depends on |
|---|---|---|
| 1 Foundations, data and telemetry channel | PLAN.md Phases 0 and 1 (Tasks 1 to 7, with telemetry Tasks 6a to 6d): car data and position ingest, track models, lap alignment, the calibration and comparison split | — |
| 2 Race layer and agents | PLAN.md Phases 2 to 6 | 1 |
| 3 Lap simulator and correlation | Lap solver, sim-versus-real reports, attribution | 1 |
| 4 Calibration and self-improvement | Champion and challenger, cross-circuit validation, missing-physics list | 3 |
| 5 Energy lab, conventional | Energy model, rule-based and optimal-control policies, segment comparison, inferred real maps | 3 |
| 6 Learning | RL policies, robustness tests, residual learner | 4, 5 |
| 7 Second series | Formula E configuration, model-only | 5 |
| Platform, alongside | Gateway, MCP, observability, Nginx, CI gate, red team | Grows with each phase |

From phase 3 on, the simulation and the telemetry it is compared with never share data: anything that fits or chooses reads only the `calibrate` circuits of `config/splits.yaml`, anything that grades reads only its `compare` circuits, `check_disjoint` raises on any overlap, and the gate fails unless `overlap_free` is 1.0.

## 9. Decisions recorded

1. Calibration and self-improvement use estimation and held-out validation, not reinforcement learning. RL is used where it fits: choosing energy deployment.
2. No Kafka in version one: there is no live source. Redis Streams behind an interface.
3. Rust only for proven hot loops, through PyO3. No C++.
4. Formula E is a model-only configuration; no Formula E data is correlated or altered.
5. One race simulator, one ingest, one definition per quantity.
6. Fit and comparison never overlap: circuits are split per era in `config/splits.yaml`, written by a person before any calibration and never edited after results are seen; an overlap fails the run and the gate.
7. The telemetry channel is built first, right after the foundations (PLAN.md Tasks 6a to 6d).
8. Era rule per layer: the race layer tunes on 2023 and 2024, validates on 2025 and tests on 2026. Because the 2026 rules changed the cars, the lap and energy layers may fit 2026 cars, on 2026 calibration circuits only; they never pool across the 2025/2026 boundary and never feed race-layer tuning or the 2026 race test.
9. A person confirms every car-version promotion; the rule only makes a challenger eligible.

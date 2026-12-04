# Parc Fermé

A mini F1 strategy team of AI agents built around a lap-level race simulator. It recommends dry-race pit and tyre strategy using only what was known at the time, reviews past decisions as good call, mistake, unlucky, lucky or too close to call, reports how far it can be trusted, shows its work in a chat and 3D interface, and leaves the final call to a person.

It is built by two people on two tracks that meet at two interfaces (`docs/OWNERSHIP.md`, `docs/DECISIONS.md` D22 and D35 to D40):

- **Track A, Neeti: telemetry and real-race investigation.** "How did this happen in the real race?" A Pit Wall Replay with an enforced knowledge cut, a what-if engine and decision auditor behind the `StrategyBackend` interface, FIA rules retrieval with checked citations, an MCP tool server and a local agent. It works from `PLAN_TRACK_A.md` and `BUILD_PROMPT_TRACK_A.md`.
- **Track B, Parth: simulation.** A simulated 2026 world, the **World** (a fork of LibreCorsa at `70b4bf7` in `world/`), and the **Lab** (`src/parc/lab`), which optimises against it, on one run platform; then a bridge that sets real races beside their simulated replays and explains the difference. It works from `PLAN.md` (W0 to W9) and `BUILD_PROMPT.md`.

The interfaces are Track A's `StrategyBackend` protocol, which Track B implements at W9, and Track A's versioned publication bundle, which Track B's bridge reads at W9. Neither track imports the other's code.

Track B reads `docs/HLD.md` and `docs/LLD.md` (v2) for the design, `docs/WORLD_OVERVIEW.md` for the World, and `docs/SPEC.md` and `docs/AGENTS.md` for the product and its agents. Track A builds from its own plan. `docs/MATHEMATICAL_MODEL.md` is frozen: it changes only for a failing test or a decision naming it. Superseded documents are in `docs/archive/`; `docs/README.md` maps the rest. Work task by task from your track's plan; do not start a task before its predecessors are merged.

## Invariants

These hold in every change. If a task seems to require breaking one, stop and ask.

1. **The simulator produces the numbers; the agents explain them.** A language model never computes, estimates or recalls a number. Every number a user sees is a `Figure` tagged `MEASURED`, `INFERRED`, `MODELLED`, `CITED` (taken from a named source, such as an FIA document) or `ASSUMED` (a chosen input with no source) (D37).
2. **The guard is not optional.** All model-written text goes through `find_unsourced_numbers`: one regeneration, then a template. Never loosen the guard to make a test pass.
3. **No information from the future.** Every read takes a `Cut`. A recommendation at lap N must be identical whatever happens after lap N. The leak tests each track's plan names are the proof; never weaken or skip them.
4. **Two knowledge modes, never mixed.** `ex_ante` is what was known at the cut; `ex_post` is hindsight. Every strategic figure carries its mode in its label. Only `ex_post` code may call `actual_strategy` or `actual_sc_windows`.
5. **Era discipline.** Tuning uses 2022 to 2024 only (D45). 2025 validates. 2026 is the race layer's test and is never used to tune or choose anything in it. Priors do not cross a rule-era boundary without a note. The lap and energy layers are the one exception: because the 2026 rules changed the cars, they may fit 2026 cars, but only on the 2026 `calibrate` circuits of `config/splits.yaml`, and are graded on its `compare` circuits. They never pool across the 2025/2026 boundary, and their outputs never feed race-layer tuning or the 2026 race test.
6. **Simulator output is always modelled.** Every simulated figure is `MODELLED` and carries the caveat of its origin, shown beside the trust figures (D28): `SIM_CAVEAT` for a race simulator's output, the World caveat for World runs, and the Lab's caveats for its reduced envelope and optimisation and for its race surrogate (whose finalists need a World replay). Lap-simulator, energy-lab and learned outputs are also `MODELLED`, each with its own caveat. A verdict is a model's judgement and is worded as one.
7. **Agents own tools and run once.** Fixed playbooks, fixed order, at most two extra calls from an agent's own tools. No agent-to-agent conversation, no loops, no agent framework.
8. **A person makes the call.** The system proposes. The choice is stored with the brief. This includes promoting a calibrated car version: the promotion rule only makes a challenger eligible, a person confirms, and the confirmation is stored.
9. **Imports follow ownership.** One package, `parc`, rooted at `src/parc/` (D35). `parc.core` imports no other `parc` package; core tests use toy tools and agents. Track A's packages never import Track B's (`parc.lab`, `parc.runs`, `parc.world`, `parc.bridge`), and Track B's never import Track A's, except that `parc.bridge` imports the `StrategyBackend` protocol module and reads Track A's published bundle. Nothing imports `parc.api`. Nothing in `src/` imports `world/`. Each track's finer import rules are in its plan and in `docs/LLD.md` section 3.
10. **Unsupported means unsupported.** Wet and red-flagged races return a clear refusal in version one. Do not approximate them.
11. **Decisions and outcomes, not people.** Never characterise a driver's or engineer's ability or temperament. World drivers are fictional: their style, skill, reaction-time and error settings are never assigned to a real driver.
12. **Generic car model; branding by display layer.** The 3D car is built from primitives, or, in the World, is the generic 2026 prototype body (CC BY 4.0, Qvist Designs, credited; D19). In the World UI, real F1 team and driver names, colours and F1 wording are allowed as a display layer (D75); logo and photo files only from `world/public/brand/`, supplied by the owner. Field data and run ids keep the fictional names.
13. **Fit and comparison never share data.** In the lap and energy layers, anything that fits or chooses (calibration, residual training, policy training, tuning) reads only the `calibrate` circuits of `config/splits.yaml`; anything that grades (comparison, validation, promotion, the gate) reads only its `compare` circuits. The split is written by a person before any fit and never edited after results are seen. `check_disjoint` runs at every fit and every comparison and raises `OverlapError` on any shared circuit; a comparison with a car version fitted on that circuit is refused. The gate's `overlap_free` must be 1.0. Never loosen it.

## Layout

```
CLAUDE.md, pyproject.toml, uv.lock, Makefile     shared; each track edits only its own section
PLAN.md, BUILD_PROMPT.md                         Track B
PLAN_TRACK_A.md, BUILD_PROMPT_TRACK_A.md         Track A
src/parc/core/       shared types, built by Track A (A1), used by both (D36)
src/parc/lab/        Track B Lab: rules, powertrain, envelope, qss, ideal_driver, free_trajectory,
                     energy_ocp, pace, race, track, contracts, cli
src/parc/runs/, src/parc/world/, src/parc/bridge/   Track B, from W0, W0 and W9
src/parc/<other>/    Track A packages, as PLAN_TRACK_A.md names them; every name is claimed in
                     docs/OWNERSHIP.md first
world/               Track B: LibreCorsa fork at 70b4bf7 (from W0); TypeScript, its own LICENSE and notices
web/                 React front end: Track B's cockpit (W8)
ui/                  React front end: Track A's Pit Wall Replay dashboard (A5, D46)
config/rules/2026/   dated 2026 rules bundle (Track B, D27); Track A keeps its own rule files
config/lab/          the Lab's labelled assumptions
contracts/           JSON Schemas shared by the World and the Lab (from W1)
tests/lab/           Track B Lab tests; other tests as each plan names them
docs/                map in docs/README.md; docs/archive/ holds superseded versions
scripts/             verify_architecture.py and each track's scripts
data/, outputs/      never committed
```

## Commands

```
Track B
make lab-test       pytest tests/lab; no network, no model
make lab-lint       ruff lint and format check on src/parc/lab and tests/lab
make lab-demo       synthetic Lab demo; writes outputs/ (gitignored)
make architecture   document, ownership and import checks (standard library only)
make lab-verify     all four; run before saying a Track B task is done
cd world && npm run verify    for any World change, from W0

Track A
the targets PLAN_TRACK_A.md defines (make lint, test, data, eval, gate, bench, seal-check)
```

Set up with `uv sync --extra lab --extra optim --extra dev` (Track B); each track adds its own extra. `docs/BUILD_AND_TEST.md` has the details.

## How to work

- Test first: write the task's tests, watch them fail for the right reason, implement, watch them pass, commit.
- Use the exact names and signatures in each task's Interfaces block. Other tasks depend on them.
- Tests use synthetic data or small fixtures, and `ScriptedLLM`; whether trimmed real fixtures may be committed is still open (`docs/OWNERSHIP.md`), so until it is settled the data rules below stand. A test that needs the network or a live model is wrong.
- A synthetic generator that checks an engine stays independent of it: it never imports the engine, so the engine is checked against a second implementation.
- Transient physics exists only in the World. The Lab takes its envelopes from World exports and never keeps a tyre model of its own. Nothing in `src/` imports `world/`; they meet through files and the World's headless command. In `world/`, LibreCorsa's `npm run verify` stays green on every change, Parc Fermé's changes sit in a few new modules (race weekend, rules, exports, strategy hook), and no code newer than `70b4bf7` is merged (upstream is AGPL-3.0).
- Before saying a task is done, run your track's checks (Track B: `make lab-verify`, plus `npm run verify` in `world/` for World changes; Track A: as `PLAN_TRACK_A.md` says) and report the actual output.
- Prefer a plain function to a class and a class to a framework. Do not add a dependency the plan does not name without saying why.
- Keep simulations reproducible: every random draw comes from `numpy.random.default_rng(seed)`.

## Data rules

Real data is Track A's (`docs/OWNERSHIP.md`); Track A amends these rules for its own sources. Track B reads real data only through Track A's publication, at W9.

- OpenF1 is the source. `parc/f1/ingest/openf1.py` is the only network code. Check field names against openf1.org when implementing it and record differences in `docs/DECISIONS.md`.
- TUMFTM tracks and TracingInsights 2026 are cloned once by a person into `data/sources/<name>/<commit>/` and read from disk; the commit is recorded in the snapshot manifest. Code never fetches them, and no LGPL code is vendored.
- Telemetry (`car_data`, per-driver `location`) is fetched only with `--telemetry`, for Race and Qualifying, one year at a time, starting with 2026.
- A snapshot is immutable; its manifest hash is its id and is recorded on every brief. To change data, make a new snapshot.
- Never commit anything under `data/`, real timing data, or credentials.
- Public data has no tyre temperature, fuel load, damage, setup or tyre-set inventory. Do not invent them. Fitted tyre wear and fuel effect are modelled and are said to be.
- Battery state is not public either. For 2026 cars it is estimated: deployment inferred from telemetry is `INFERRED`, a state-of-charge trace is `MODELLED`, and neither is ever called measured.
- Real races are used from 2022, the first season of the current car rules, so 2022 to 2025 is one rule era and the 2025/2026 boundary is the one rule-era boundary to test (D45). Do not claim more.
- World races and traces are modelled data. Their snapshot records `origin: world`, every figure from it is `MODELLED`, it is never pooled with OpenF1 data, and nothing fitted or tuned on it tunes or chooses anything on real data. Every read still takes a `Cut`. Anything fitted on World races names its split of seeds and circuits before fitting and calls `check_disjoint`.
- The World carries only assets we hold a licence for: RISE Motordrome (CC BY-NC-SA 4.0, so the World is non-commercial while it carries it) and the 2026 prototype body with its AM26 steering wheel (both CC BY 4.0), each with its notice in `world/ASSETS.md` (D41). LibreCorsa's other circuits, its livery folders, the car's ported sound and the Pirelli tyre art it hosts are not ours to use. Circuits generated from TUMFTM keep its licence notice and are not committed.

**Track A data.** Track A reads FastF1 caches offline (FastF1 3.9.2), for Grand Prix weekends of 2022 to 2025. `scripts/fetch_fastf1_cache.py` is the only network code, run by a person; the build uses `offline_mode(True)`. 2022 to 2024 build and choose; every eligible 2025 race is the holdout, opened only after `docs/FREEZE.md` exists (D48). The OpenF1 rules above apply to Track B's use of real data and to nothing in Track A. The telemetry streams used are `car_data` and `position_data`; merged telemetry is never read.

## Honesty in results

- Report the simulator's replay and holdout accuracy before any strategic result, every time.
- For the lap and energy layers, report accuracy on the held-out `compare` circuits before any sim-versus-real or energy result.
- On World races, report the fitted model's agreement with the World on held-out seeds before any strategy result. An optimal lap or energy schedule counts as optimal only once the World drives it and its time matches. Public figures are plausibility bands: never fitted, never called validation.
- Recommendations are scored by the simulator that made them. Say so, and point to the accuracy numbers and the known-calls agreement as the checks on that.
- `evals/cases/known_calls.yaml` is written by a person from race reports, without running the system on those cases first. Never fill it from the system's own output.
- If accuracy on 2025 is poor, that is the finding. Do not adjust thresholds or baselines to hide it.
- Do not edit `evals/baseline.json` to get past the gate.

## Out of scope for this plan

Wet running, qualifying, sprints, team orders, energy, upgrades, economics, radio, rules, aerodynamic simulation and sealed deployment. Each is a module in the roadmap at the end of `docs/archive/PLAN-2026-11-25.md` and gets its own plan.

Since `docs/HLD.md`, lap simulation, sim-versus-real correlation, the energy lab (2026 deployment and battery estimate) and the platform (gateway, egress allowlist) are in scope (archived PLAN Phases 7 to 11 and the platform track, now Track B's W5 to W9); "energy", "aerodynamic simulation" and "sealed deployment" above now mean only the race-layer roadmap modules. Qualifying laps are data for the lap layer; qualifying strategy stays out of scope.

Since D13 and D21, the World and the Lab are in scope (PLAN.md W0 to W8). CFD, a new tyre model and a new suspension are not, unless a failing test needs one.

## Definition of done for any task

The task's tests exist and pass; the track's checks pass; no invariant is weakened; names match the plan; the commit message says what changed.

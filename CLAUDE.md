# Parc Fermé

A mini F1 strategy team of AI agents built around a lap-level race simulator. It recommends dry-race pit and tyre strategy using only what was known at the time, reviews past decisions as good call, mistake, unlucky, lucky or too close to call, reports how far it can be trusted, shows its work in a chat and 3D interface, and leaves the final call to a person.

Since `docs/HLD.md` and `docs/LLD.md` (2026-11-23) it is also a sim-versus-real engineering system: a lap simulator and an energy lab are compared with real telemetry, and every gap is measured and explained. The strategy team above is its race layer. The telemetry channel is built first, right after the foundations (PLAN.md Tasks 6a to 6d).

Read `docs/HLD.md` and `docs/LLD.md` for the whole design (they win where an older document disagrees), `docs/SPEC.md` for what it must do, `docs/AGENTS.md` for the agents inside the product, and `PLAN.md` for how it is built. Work task by task from `PLAN.md`; do not start a task before its predecessors are merged.

## Invariants

These hold in every change. If a task seems to require breaking one, stop and ask.

1. **The simulator produces the numbers; the agents explain them.** A language model never computes, estimates or recalls a number. Every number a user sees is a `Figure` tagged `MEASURED`, `INFERRED` or `MODELLED`.
2. **The guard is not optional.** All model-written text goes through `find_unsourced_numbers`: one regeneration, then a template. Never loosen the guard to make a test pass.
3. **No information from the future.** Every read takes a `Cut`. A recommendation at lap N must be identical whatever happens after lap N. The leak tests in Tasks 6c, 9 and 12 are the proof; never weaken or skip them.
4. **Two knowledge modes, never mixed.** `ex_ante` is what was known at the cut; `ex_post` is hindsight. Every strategic figure carries its mode in its label. Only `ex_post` code may call `actual_strategy` or `actual_sc_windows`.
5. **Era discipline.** Tuning uses 2023 and 2024 only. 2025 validates. 2026 is the race layer's test and is never used to tune or choose anything in it. Priors do not cross a rule-era boundary without a note. The lap and energy layers are the one exception: because the 2026 rules changed the cars, they may fit 2026 cars, but only on the 2026 `calibrate` circuits of `config/splits.yaml`, and are graded on its `compare` circuits. They never pool across the 2025/2026 boundary, and their outputs never feed race-layer tuning or the 2026 race test.
6. **Simulator output is always modelled.** It carries `SIM_CAVEAT` and is shown beside the trust figures. A verdict is a model's judgement and is worded as one. Lap-simulator, energy-lab and learned outputs are also `MODELLED`, each with its own caveat.
7. **Agents own tools and run once.** Fixed playbooks, fixed order, at most two extra calls from an agent's own tools. No agent-to-agent conversation, no loops, no agent framework.
8. **A person makes the call.** The system proposes. The choice is stored with the brief. This includes promoting a calibrated car version: the promotion rule only makes a challenger eligible, a person confirms, and the confirmation is stored.
9. **`parc/core` does not import `parc/f1`.** Core tests use toy tools and agents. The other import rules are in `docs/LLD.md` §1: `parc/physics` imports only `parc/core`; `parc/telemetry`, `parc/correlate` and `parc/energylab` import only `parc/physics` and `parc/core`; nothing imports `parc/api`.
10. **Unsupported means unsupported.** Wet and red-flagged races return a clear refusal in version one. Do not approximate them.
11. **Decisions and outcomes, not people.** Never characterise a driver's or engineer's ability or temperament.
12. **Generic visuals only.** The 3D car is built from primitives. No team logos, liveries, sponsor marks or F1 branding.
13. **Fit and comparison never share data.** In the lap and energy layers, anything that fits or chooses (calibration, residual training, policy training, tuning) reads only the `calibrate` circuits of `config/splits.yaml`; anything that grades (comparison, validation, promotion, the gate) reads only its `compare` circuits. The split is written by a person before any fit and never edited after results are seen. `check_disjoint` runs at every fit and every comparison and raises `OverlapError` on any shared circuit; a comparison with a car version fitted on that circuit is refused. The gate's `overlap_free` must be 1.0. Never loosen it.

## Layout

```
parc/core/   types, render, store, llm, team, decisions, split
parc/f1/     ingest/, regimes, model/, sim/, validate, tools/, team, evals
parc/physics/    track, trace (Task 6c); car, aero, powertrain, energy, lapsim, sensitivity later (LLD §1)
parc/telemetry/  align (Task 6c); features, infer_energy later
parc/correlate/  compare, attribute, calibrate, validate, residual (Phases 7 and 8)
parc/energylab/  env, policies, ocp, rl, compare, robustness (Phases 9 and 10)
parc/agents/, gateway/, mcp/, jobs/, obs/, native/   later phases (LLD §1)
parc/api/    HTTP API
parc/cli.py  snapshot, validate, tune, eval, gate
web/         React, three.js
config/      sim.yaml, models.yaml, regimes.yaml
config/      splits.yaml, tracks.yaml (Phase 1); physics.yaml, gateway.yaml, series/ later
deploy/      compose profiles; nginx, prometheus, grafana, slurm later (LLD §14)
evals/       cases/, baseline.json, results/
tests/       mirrors parc/, plus fixtures/syn
tests/       fixtures/lapsyn (synthetic telemetry with known truth)
```

## Commands

```
make test       pytest; no network, no model
make lint       ruff and import-linter
make gate       synthetic accuracy, leak, overlap and guard checks against evals/baseline.json
make web-test   front-end unit tests and build
make fixtures   regenerate tests/fixtures/syn and tests/fixtures/lapsyn
make up         API and web through Docker Compose
make snapshot   fetch OpenF1 into a frozen snapshot      (needs a person; uses the network)
                --telemetry adds car data and location, Race and Qualifying, one year at a time
make tune       fit simulator settings on 2023 and 2024  (needs a real snapshot)
make validate   measured accuracy on 2025                (needs a real snapshot)
make eval       full evaluation on 2026                  (needs a real snapshot and a model)
```

## How to work

- Test first: write the task's tests, watch them fail for the right reason, implement, watch them pass, commit.
- Use the exact names and signatures in each task's Interfaces block. Other tasks depend on them.
- Tests use the synthetic snapshot and `ScriptedLLM`. A test that needs the network or a live model is wrong.
- The synthetic generator in `scripts/make_fixtures.py` must stay independent of `parc/f1/sim`. It exists so the engine is checked against a second implementation. Do not import the engine into it.
- The same holds for `scripts/make_lap_fixtures.py`: it never imports `parc/physics`, `parc/telemetry` or `parc/correlate`.
- Before saying a task is done, run `make lint && make test && make gate` (and `make web-test` for web tasks) and report the actual output.
- Prefer a plain function to a class and a class to a framework. Do not add a dependency the plan does not name without saying why.
- Keep simulations reproducible: every random draw comes from `numpy.random.default_rng(seed)`.

## Data rules

- OpenF1 is the source. `parc/f1/ingest/openf1.py` is the only network code. Check field names against openf1.org when implementing it and record differences in `docs/DECISIONS.md`.
- TUMFTM tracks and TracingInsights 2026 are cloned once by a person into `data/sources/<name>/<commit>/` and read from disk; the commit is recorded in the snapshot manifest. Code never fetches them, and no LGPL code is vendored.
- Telemetry (`car_data`, per-driver `location`) is fetched only with `--telemetry`, for Race and Qualifying, one year at a time, starting with 2026.
- A snapshot is immutable; its manifest hash is its id and is recorded on every brief. To change data, make a new snapshot.
- Never commit anything under `data/`, real timing data, or credentials.
- Public data has no tyre temperature, fuel load, damage, setup or tyre-set inventory. Do not invent them. Fitted tyre wear and fuel effect are modelled and are said to be.
- Battery state is not public either. For 2026 cars it is estimated: deployment inferred from telemetry is `INFERRED`, a state-of-charge trace is `MODELLED`, and neither is ever called measured.
- OpenF1 starts in 2023, so there is one rule-era boundary to test. Do not claim more.

## Honesty in results

- Report the simulator's replay and holdout accuracy before any strategic result, every time.
- For the lap and energy layers, report accuracy on the held-out `compare` circuits before any sim-versus-real or energy result.
- Recommendations are scored by the simulator that made them. Say so, and point to the accuracy numbers and the known-calls agreement as the checks on that.
- `evals/cases/known_calls.yaml` is written by a person from race reports, without running the system on those cases first. Never fill it from the system's own output.
- If accuracy on 2025 is poor, that is the finding. Do not adjust thresholds or baselines to hide it.
- Do not edit `evals/baseline.json` to get past the gate.

## Out of scope for this plan

Wet running, qualifying, sprints, team orders, energy, upgrades, economics, radio, rules, aerodynamic simulation and sealed deployment. Each is a module in the roadmap at the end of `PLAN.md` and gets its own plan.

Since `docs/HLD.md`, lap simulation, sim-versus-real correlation, the energy lab (2026 deployment and battery estimate) and the platform (gateway, egress allowlist) are in scope as PLAN.md Phases 7 to 11 and the platform track; "energy", "aerodynamic simulation" and "sealed deployment" above now mean only the race-layer roadmap modules. Qualifying laps are data for the lap layer; qualifying strategy stays out of scope.

## Definition of done for any task

The task's tests exist and pass; lint, tests and gate pass; no invariant is weakened; names match the plan; the commit message says what changed.

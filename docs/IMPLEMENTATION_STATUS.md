# Implementation status

**As of:** 25 November 2026, before any Track B phase starts. Update this file at every phase gate with the commands run and their real output.

## Track B Lab (`src/parc/lab`)

The executable Lab foundation, moved from its own package (`parcferme`) into `parc.lab` (D35). Everything runs on synthetic inputs and is labelled `SYNTHETIC_DEMO_ONLY`; none of it has touched the World.

| Module | Status | Evidence and limits |
|---|---|---|
| `rules` | implemented | 2026 ERS-K curves, read from `config/rules/2026/fia-section-c-issue-21.yaml`; piecewise tests at 290, 337.5, 340, 345 and 355 km/h |
| `powertrain` | implemented | battery ledger: conservation, the 4 MJ window and recharge ceilings tested; fuel flow as a ceiling function that needs a configured lower heating value |
| `envelope` | implemented | the World g-g-v contract: shape, monotonicity, interpolation, commit and provenance checks; tested on `tests/lab/fixtures/synthetic_ggv_envelope.json` |
| `qss` | implemented | fixed-line quasi-steady solver, cyclic forward and backward Heun passes in squared speed (the code solves the implicit trapezoidal step by bisection, not D09's explicit Heun at 1 m; see below) |
| `ideal_driver` | prototype | fixed-line direct transcription in CasADi with IPOPT, checked against `qss` on synthetic fixtures |
| `free_trajectory` | prototype | 2D Frenet-coordinate line optimisation; corridor and envelope tests on a synthetic circular track |
| `energy_ocp` | implemented | deployment allocation in CasADi with IPOPT, from supplied seconds-per-MJ sensitivities (to come from World perturbation runs); ends the lap at a given energy, 0 MJ by default (see below) |
| `pace` | implemented | reduced lap pace from tyre age, fuel and compound |
| `race` | baseline | seeded SC and VSC scenarios, pit loss, compounds, basic inventory and the two-compound rule |
| `contracts`, `track`, `cli` | implemented | Pydantic contracts, a synthetic track, the `parc-lab demo` command |

## Verified on 25 November 2026

In this repository, on CPython 3.11.18, with `uv sync --extra lab --extra optim --extra dev` (CasADi 3.8.2, NumPy 2.4.6, Pydantic 2.14.4, PyYAML 6.0.4; `uv.lock` regenerated):

- `make lab-lint`: `All checks passed!` and `24 files already formatted` (Ruff lint and format check; the foundation code was formatted with `ruff format` when it moved).
- `make lab-test`: `46 passed`.
- `make lab-demo`: `status SYNTHETIC_DEMO_ONLY`, `world_commit not-connected`; quasi-steady lap 83.76 s on the synthetic 5.2 km track; energy OCP `Solve_Succeeded` in 15 iterations; 312 strategy candidates over 64 scenarios. These numbers are not F1 predictions.
- `make architecture`: all checks pass (document, ownership, import, link and frozen-model checks).

Before the move, the same 46 tests passed in the foundation package on Python 3.13 (its own report).

## Found in review, 25 November 2026

An external review of the foundation, checked against the code the same day. W0 fixes these first (D44); none is fixed yet.

| Where | Finding | How it was checked |
|---|---|---|
| `race.py`, `evaluate_strategy` | A stop is charged under the race-control state of the new stint's first lap (the out-lap), not of the lap the car pits on, so a safety car on the in-lap alone gives the full green loss | read: the pit multiplier uses `scenario.states[lap - 1]` at the new stint's start lap |
| `race.py`, `search_one_stop` | `except ValueError: continue` wraps scoring as well as legality, so a scoring error drops a candidate silently (against PLAN.md section 2, rule 6) | read |
| `race.py` | Every set, the first stint's included, starts at age 0; used sets wait for W3's set IDs (D23) | read |
| `energy_ocp.py` | `terminal_energy_mj` defaults to 0 MJ and there is no charge-sustaining option; the demo goes from 3.4 to 0.2 MJ in one lap, a qualifying-style lap, not race pace | read |
| `qss.py` and its documents | D09, `docs/LAB_MATHEMATICS.md` section 6 and `docs/LLD.md` 7.1 describe explicit Heun (an Euler predictor) at Δs = 1 m; the code solves the implicit trapezoidal step for each segment's end speed by bisection, and the demo track uses Δs ≈ 7.2 m | read |
| `qss.py` runtime | 2.9 s a lap at 720 segments (7.2 m) and 21.4 s at 5,200 segments (1 m), about 4 ms a segment, on the macOS development machine; the two lap times agree to 0.008 % (83.759 s and 83.752 s) | measured |
| `tests/lab` | No grid-convergence test | read |

Speeding up the solver (vectorising the corner caps, or a JIT) waits until a phase needs many solves (PLAN.md section 10).

## Not built yet

- The World: `world/` holds only its README. No source audit, export, rule correction, race weekend, 22-car field, circuit or throughput measurement exists (W0 to W4).
- The run platform (`src/parc/runs`), the World adapter (`src/parc/world`), JSON Schemas (`contracts/`) (W0, W1).
- World-coupled acceptance of any solver; 3D free trajectories; multi-lap tyre and energy control; styles (W5, W7).
- Strategy search on World races and its held-out regret (W6); API, agents and the React cockpit (W8); the bridge (W9).
- Wet races, red flags, damage, full FIA event legality.
- `Cut`, the number guard and `check_disjoint` (Track A's task A1 for the shared types, D36; PLAN.md W6 for World splits), and the World seed and circuit split. Until they exist, CLAUDE.md invariants 2, 3 and 13 have no code behind them in Track B.

## Housekeeping

- The first scaffold's `src/f1/` "Hello from f1" stub was removed on 25 November 2026; `src/parc/` is the only package.
- The repository's `.venv` belongs to the macOS checkout. In the Linux VM the environment lives outside the repository through `UV_PROJECT_ENVIRONMENT` (`docs/BUILD_AND_TEST.md`).

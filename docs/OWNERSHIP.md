# Ownership: Track A and Track B

Track A (Neeti) investigates real races; Track B (Parth) builds and runs the simulated 2026 world. They meet at two interfaces and a short list of shared files, and nowhere else (decisions D22 and D35 to D40).

| Area | Track A, Neeti | Track B, Parth |
|---|---|---|
| Plan and build prompt | `PLAN_TRACK_A.md`, `BUILD_PROMPT_TRACK_A.md` | `PLAN.md` (W0 to W9), `BUILD_PROMPT.md` |
| Question it answers | "How did this happen in the real race?" | "What happens in the simulated race, and why does it differ from the real one?" |
| Data | real races from FastF1 caches: every eligible dry Grand Prix of 2022 to 2025, all sessions of the weekend; 2022 to 2024 to build and choose, 2025 as the holdout (D45); FIA documents for those seasons | World races, traces and g-g-v exports; no real data until W9 |
| Product | Pit Wall Replay with an enforced knowledge cut; what-if engine and decision auditor behind `StrategyBackend`, with its own baseline backend; FIA rules retrieval with checked citations; MCP tool server; local agent behind a policy gate | the World (LibreCorsa fork), race weekend, circuits, ideal driver and energy control, Lab strategy search, the run platform, simulation agents and cockpit, the sim-versus-real bridge |
| Rules | rule files for the seasons it covers | the dated 2026 rules bundle (D27) |
| Code | the packages claimed below; `ui/` (its React dashboard, D46); `scripts/fetch_fastf1_cache.py` | `src/parc/lab`, `learn`, `runs`, `runs_api`, `world`, `bridge`; `platform/`; `world/`; `site/`; `web/` |
| Tests and Make targets | `tests/` for its own packages (`tests/{core,data,strategy,rules,mcp,agent,api,publication}`, `tests/test_features.py`, and the shared Track A test files `tests/conftest.py`, `tests/synth.py`, `tests/test_synth.py`, `tests/test_no_race_constants.py`, `tests/test_conftest_lazy.py`) and `ui/` tests; `test`, `lint`, `ui-test`, `data`, `coverage`, `eval`, `gate`, `gate-break`, `redteam`, `bench`, `seal-check`, `up`, `down` | `tests/lab`, `tests/learn`, and later `tests/{runs,world,bridge}`; `lab-*`, `learn-verify`, `architecture` |

## The two interfaces

1. **`StrategyBackend`.** Track A defines it in `src/parc/strategy/protocol.py` and freezes it when its task A2 merges. Track A's what-if engine and auditor call it. Track B implements a second backend over the Lab and the World at W9, so a what-if on a real race can run Parc Fermé simulations (D38).
2. **The telemetry publication.** Track A publishes an immutable, versioned bundle (fields in `docs/LLD.md` section 12). Track B's bridge reads it at W9 and never imports Track A's code or fetches raw data (D22).

At W9 the two meet in the investigation the project was built for: a real race from Track A's publication set beside its World replay at the same cut, and every difference explained by agents that only read tool outputs.

## Shared files

Changed only by agreement, each in its own section:

- `CLAUDE.md`: shared invariants; track-specific rules live in each track's plan and prompt.
- `pyproject.toml` and `uv.lock`: each track edits only its own optional extra; the Python pin (3.11) changes jointly (D33).
- `Makefile`: each track adds its own targets; Track B's start with `lab-`.
- `.gitignore`, `src/parc/__init__.py`.
- `docs/DECISIONS.md`: append-only; every entry names its scope.
- Shared types in `parc.core` (`Cut`, provenance labels, figures) and the number guard: built once by Track A, adopted by Track B (D36).
- The rule-file format (D27).

## Claimed package names under `src/parc/`

| Name | Track | From |
|---|---|---|
| `lab` | B | 25 November 2026 |
| `runs` | B | W0 |
| `world` | B | W0 |
| `bridge` | B | W9 |
| `learn` | B | W6 |
| `runs_api` | B | W8 |
| `core` | built by A, used by both | Track A task A1 (D36) |
| `strategy` | A | Track A task A2 (`protocol.py`; `baseline.py`, `weekend.py`, `points.py`) |
| `data` | A | Track A task A1 |
| `features` (a module, `features.py`) | A | Track A task A1 |
| `rules` | A | Track A task A3 |
| `mcp` | A | Track A task A4 (`server.py`, `errors.py`; `views.py`, the cut-safe race-state and lap-comparison views) |
| `agent` | A | Track A task A6 |
| `api` | A | Track A task A5 |
| `publication` | A | Track A task A7 (the publication bundle, D50) |
| others | A | as `PLAN_TRACK_A.md` names them, claimed here first |

## Track A's H1 questions

| H1 item | Status |
|---|---|
| Package root `src/parc/` | agreed (D35) |
| Archive the shared `PLAN.md` into `docs/archive/` | done (D22, D40) |
| `CITED` and `ASSUMED` in CLAUDE.md invariant 1 | done (D37) |
| Freeze `StrategyBackend` | agreed, at A2's merge (D38) |
| 2026 energy out of Track A version one | agreed (D39) |
| Commit trimmed Monza fixtures | **open**: CLAUDE.md's rule against committing real timing data stands until both decide; Track A's tests use synthetic slices meanwhile, as its prompt allows |
| 2022 as a tuning year (CLAUDE.md invariant 5) | **confirmed by Parth, 27 November** (D45, D47) |
| `Figure.mode`, frozen core types, `ScriptedLLM` in `parc.core` | **confirmed by Parth, 27 November** (D49, D50) |

## Still open between the tracks

- The fixture question above.
- CLAUDE.md's data rules name OpenF1 as the real-data source; Track A reads FastF1 caches offline. Track A added a "Track A data" paragraph to the Data rules on 27 November (approved by Neeti); Parth confirmed on 27 November.
- Track B's requests of Track A (`Split`, `check_disjoint`, `ScriptedLLM`'s home, the publication bundle, roadmap R1 to R6) are listed in `TRACK_A_INTERFACE_REQUESTS.md`, not yet in `PLAN_TRACK_A.md`.
- `scripts/verify_architecture.py` checks Track A's prompt boundary and required references; it does not pin a historical prompt hash that Track A owns.

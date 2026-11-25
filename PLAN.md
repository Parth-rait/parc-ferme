# Parc Fermé Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a mini F1 strategy team of AI agents around a lap-level race simulator that recommends dry-race pit and tyre strategy using only what was known at the time, reviews past decisions as good call, mistake, unlucky, lucky or too close to call, reports how far it can be trusted, shows its work in a chat and 3D interface, and leaves the final call to a person. Since `docs/HLD.md`, the same repository also grows a lap simulator, a sim-versus-real correlation engine and an energy lab, compared with real telemetry (Phases 7 to 11); the telemetry channel they read is built first, in Phase 1 (Tasks 6a to 6d).

**Architecture:** Three layers. `parc/core` holds what makes any answer trustworthy and knows nothing about F1: provenance-tagged figures, the unsourced-number guard, a snapshot store that enforces a knowledge cut, the model client, and a playbook runner for agents that own tools. `parc/f1` holds the domain: OpenF1 ingest, the fitted lap-time model, the race simulator, decision evaluation, the tools and the team roster. `web/` is a React and three.js front end over a small FastAPI service. The simulator, not the language model, produces every strategic number; the agents select, explain and stress-test. `parc/physics`, `parc/telemetry`, `parc/correlate` and `parc/energylab` are added beside them under the import rules of `docs/LLD.md` §1.

**Tech Stack:** Python 3.11, uv, pydantic v2, numpy, pandas, pyarrow, FastAPI, httpx, pytest, ruff, import-linter. Front end: Node 20, Vite, React, TypeScript, three.js through `@react-three/fiber` and `@react-three/drei`, Recharts, Vitest. Models through any OpenAI-compatible endpoint. Docker Compose, GitHub Actions.

**Added when the phase that needs it starts, never before (`docs/HLD.md` §6):** SciPy (Phase 1, track model and projection); DuckDB, Redis with Arq, Postgres with Alembic, MLflow (Phases 7 and 8); CasADi with IPOPT (Phase 9); PyTorch, Gymnasium, Stable-Baselines3 (Phase 10); Nginx, Prometheus, Grafana, structlog, OpenTelemetry and the MCP SDK (platform track); Rust through PyO3 and maturin only if profiling shows the lap solver needs it.

**Spec:** `docs/SPEC.md`. The agent roster is `docs/AGENTS.md`. Whole-system design: `docs/HLD.md` and `docs/LLD.md`.

## Global Constraints

- Python 3.11 (uv downloads it if absent). `parc/core` never imports `parc/f1` (import-linter contract).
- Every number shown to a user is a `Figure` with provenance `MEASURED`, `INFERRED` or `MODELLED`; the last two need a non-empty `caveat`.
- Every simulator output is `MODELLED` with this caveat: `"Modelled by a lap-level race simulation fitted on timing data; ignores tyre temperature, damage and driver error."`
- Every data read takes a `Cut`. Nothing after the cut is visible. Leak tests enforce this.
- The two knowledge modes are named `ex_ante` (known at the cut) and `ex_post` (hindsight) everywhere, and every strategic figure carries its mode in its label.
- Era discipline: tuning uses `tune_years` (2023, 2024) only; `validate_years` is 2025; `test_years` is 2026. Any tuning function raises if given a test year. This is the race layer's rule. The lap and energy layers may fit 2026 cars on 2026 `calibrate` circuits only, never pool across the 2025/2026 boundary, and never feed race-layer tuning or the 2026 race test.
- Telemetry obeys the same cut: every telemetry row has `event`, `session` and `lap`, and reconstructing lap N gives the same trace whatever happens after lap N (Task 6c leak test).
- Fit and comparison never share data (lap and energy layers): fitting reads only the `calibrate` circuits of `config/splits.yaml`, grading reads only its `compare` circuits, `check_disjoint` raises `OverlapError` on any overlap, and the gate fails unless `overlap_free` is 1.0.
- Battery state is never measured: deployment inferred from telemetry is `INFERRED`, a state-of-charge trace is `MODELLED`, each with a caveat.
- Promoting a car version needs a person's confirmation, stored like a brief decision.
- Model-written text (findings, rationale, flips) is checked by the number guard; one regeneration, then a template.
- Agents own fixed tools and run once in playbook order. At most two extra tool calls per agent, one retry per model call, 30,000 tokens per brief.
- Version one supports dry races without a red flag. Anything else returns status `unsupported` with the reason.
- Points table: 25, 18, 15, 12, 10, 8, 6, 4, 2, 1 for positions 1 to 10. No fastest-lap point.
- A dry race requires at least two different dry compounds (`SOFT`, `MEDIUM`, `HARD`) across the whole race. The special rules listed for an event in `config/special_rules.yaml` (sets per race, laps per set, a mandatory race tyre) apply on top; the simulation never models whether such a rule will exist (`docs/DECISIONS.md` D06).
- Tests never use the network or a live model. Fixtures are synthetic.
- The 3D car is built from primitive shapes in code. No team logos, liveries, sponsor marks or F1 branding anywhere.
- Text describes decisions and outcomes, never a person's character or ability.

## Review Focus

1. **Wet or red-flagged race:** `ask` returns status `unsupported` naming the lap where rain or the red flag was recorded, and runs no simulation. Test in Task 17.
2. **Driver not running at the cut** (retired, or never started): tools return a note and no figures; the brief says the driver was not on track at that lap. Test in Task 15.
3. **Question that cannot be resolved** (no event, unknown driver, lap beyond the race): status `needs_clarification` listing what is missing. Test in Task 17.
4. **Cut very early in the race** (prior influence above 0.5 on a tyre or fuel coefficient, usually before the first stops; D01): `priors_dominant` names it, a note says so, and confidence is capped at `medium`. Tests in Tasks 8 and 17.
5. **Model fails or exceeds budget:** the brief still returns the simulator's ranked options and the top option as the recommendation, with status `degraded`. Test in Task 16.
6. **Planted overlap:** a split listing a circuit on both sides, or a fit given a `compare` circuit, raises `OverlapError`. Test in Task 6d.

## References

| Repository | Use |
|---|---|
| `br-g/openf1` | Data source and field reference. Verify field names against openf1.org at Task 6. |
| `TUMFTM/race-simulation` | Reference design for a lap-wise race simulation with probabilistic effects (Heilmeier et al.). Read, do not copy. |
| `TUMFTM/racetrack-database` | Track centrelines and racing lines (LGPL-3.0). A person clones a pinned copy into `data/sources/tumftm/<commit>/`; read only, never vendored. |
| `TUMFTM/laptime-simulation`, `pzimbrod/apexsim` | Reference for the later aero and lap-simulation module. LGPL for the first: read only. |
| `theOehrly/Fast-F1`, `TracingInsights/2026` | Alternative sources if OpenF1 is missing a session. FastF1 needs an F1TV login since v3.9. |
| `Surya96t/fastf1-mcp` | How to shape F1 tools for a model: capped outputs, structured errors. |
| `sierra-research/tau-bench` | Repeated-trial reliability reporting. |
| `UKGovernmentBEIS/inspect_ai` | Separation of dataset, solver and scorer in evaluation code. |
| `seddonym/import-linter` | The core and domain import contract. |
| `pmndrs/react-three-fiber`, `pmndrs/drei` | three.js in React; camera controls and line helpers. |

## File Structure

```
parc/
  core/
    types.py      Provenance, Figure, ToolResult, Tool, ToolCall, Cut
    render.py     placeholder rendering, unsourced-number guard, template answer
    store.py      hashed snapshot, cut-filtered reads
    llm.py        LLM protocol, HttpLLM, ScriptedLLM, budget, audit log
    team.py       AgentSpec, Step, Playbook, run_playbook
    decisions.py  the final caller's choices
    split.py      calibration and comparison split, disjointness check (Task 6d)
  physics/        track.py, trace.py (Task 6c); the rest of LLD §1 from Phase 7
  telemetry/      align.py (Task 6c); features.py, infer_energy.py later
  correlate/, energylab/, agents/, gateway/, mcp/, jobs/, obs/, native/   later phases (LLD §1)
  f1/
    ingest/       openf1.py (fetch), gold.py (normalise), quality.py
    regimes.py    eras and rule changes
    model/        laptime.py, events.py (pit loss, SC and VSC), params.py
    sim/          types.py, state.py, engine.py, candidates.py, evaluate.py
    validate.py   decision scores, coverage, replay and holdout accuracy, tuning
    tools/        engineer.py, strategist.py, prediction.py
    team.py       roster, playbooks, query resolution, ask()
  api/app.py      HTTP API
  cli.py          snapshot, validate, tune, eval, gate
web/              React front end
config/           sim.yaml, models.yaml, regimes.yaml, splits.yaml, tracks.yaml, special_rules.yaml
evals/            cases/known_calls.yaml, baseline.json, results/, METRICS.md
scripts/          make_fixtures.py, make_lap_fixtures.py
tests/            mirrors parc/, plus fixtures/syn and fixtures/lapsyn
deploy/           compose.yaml (Task 23); nginx, prometheus, grafana, slurm later (LLD §14)
```

## Phases

The phases say what gets built. **Parts and owners**, below, says who builds each piece and in which order.

| Phase | Tasks | Ships |
|---|---|---|
| 0 Foundations | 1 to 4 | Tagged figures, the guard, cut-enforcing store |
| 1 Data and telemetry channel | 5 to 7, with 6a to 6d | Synthetic race with known truth, OpenF1 snapshot, eras; car data and position, synthetic telemetry, track models, real lap traces, the calibration and comparison split |
| 2 Model | 8 to 9 | Fitted lap-time, pit-loss and safety-car models at any cut |
| 3 Simulator | 10 to 13 | Race engine, candidate strategies, decision reviews, measured accuracy |
| 4 Team | 14 to 18 | Agents, playbooks, briefs, final-caller decisions, API |
| 5 Front end | 19 to 21 | Chat, charts, 3D track |
| 6 Evaluation and ops | 22 to 23 | Known-calls evaluation, gate, CI, one-command start |
| 7 Lap simulator and correlation (HLD phase 3) | written when the phase starts, from LLD §3, §5.1, §5.2 | Lap solver, sim-versus-real reports, attribution |
| 8 Calibration and self-improvement (HLD 4) | written when the phase starts, from LLD §5.3 to §5.5 | Challenger fitted on `calibrate` circuits, graded on `compare` circuits, promoted only when a person confirms; missing-physics list |
| 9 Energy lab, conventional (HLD 5) | written when the phase starts, from LLD §6 and §4 (`infer_energy`) | Rule-based and optimal-control policies; inferred deployment and modelled state of charge for 2026 cars |
| 10 Learning (HLD 6) | written when the phase starts, from LLD §5.5, §6.2 | RL policies, robustness tests, residual learner |
| 11 Second series (HLD 7) | written when the phase starts, from LLD §6.4 | Formula E configuration, model-only |
| Platform, alongside | written with the phase that first needs each piece, from LLD §8 to §14 | Gateway, MCP, jobs, Postgres, observability, Nginx |

From Phase 7 on, every phase fits only on the `calibrate` circuits of `config/splits.yaml` and grades only on its `compare` circuits. `check_disjoint` (Task 6d) runs at every fit and every comparison, every car version records `fitted_on`, a comparison with a version fitted on that circuit is refused, and the gate's `overlap_free` must stay 1.0.

Each phase ends with working, testable software. Phases 0 to 3 need no language model at all; the simulator and reviews are usable from Python after Task 13.

Every task follows the same cycle: write the listed tests, run them and see them fail, implement the listed signatures, run them and see them pass, commit.

## Parts and owners

Two people build this, split along the line between the real side and the model side. **Neeti** builds what the real 2026 cars did, from public telemetry. **Parth** builds the simulations: first from the maths and from how games model cars, while Neeti works, then mapped onto Neeti's telemetry results once they exist. Neeti's own notes call Part A "Phase 1" and Part B "Phase 2"; here they are Parts A and B so the phase numbers above stay valid.

| Part | Owner | When | Covers |
|---|---|---|---|
| 0 Shared foundation | both; one named owner reviews every later change | first, from 24 November 2026 | What both parts stand on |
| A Real-world telemetry and deployment estimation | Neeti | alongside B1; 24 November to 6 December 2026, demonstration 7 December | Everything measured or inferred from real cars |
| B1 Simulation from first principles | Parth | alongside A; needs no real telemetry | Physics, battery system, lap and race simulation, simulation agents |
| B2 Simulation mapped from telemetry | Parth | only after Part A's outputs exist | Correlation, calibration, battery simulation set against Part A's estimates |

### Part 0: shared foundation (both)

- Tasks 1 to 4.
- The `Segment`, `TrackModel` and `LapTrace` classes of Task 6c, written first and frozen as the contract between the parts. The rest of Task 6c stays in Part A.
- Task 14 (model client) and Task 16 (playbook runner). Both are core-only, so they are built here, out of number order, because both parts' agents run on them.
- The gate and CI skeleton from Task 23 (`gate`, `synthetic_metrics` with the metrics that exist, `make gate`). Each part adds its own metrics; Docker and the README stay in Task 23.
- The shared rule file `config/series/f1_2026*.yaml` (one copy, every constant dated and cited), created empty here and filled by Part A2.

### Part A: real-world telemetry and deployment estimation (Neeti)

Goal: for any 2026 session, per car, straight and lap, give the driving state at each point (deploying, energy-limited, harvesting, braking); where electrical deployment appears to end, with an interval; relative deployment energy; and how far each can be trusted. Each is checked on synthetic ground truth and on real events where the rules fix the answer.

| Phase | Tasks | Ships |
|---|---|---|
| A1 Data | 6, 6a | One rate-limited, cached OpenF1 fetcher (car data only for the laps needed); frozen, hashed snapshot with a quality report (timestamp errors, empty sessions, calendar placeholders); a data card. 2025 develops the pipeline, 2026 is estimated, and the 2026 snapshot freezes on a fixed date |
| A2 Regulations lookup | 7, then written when it starts | Rule constants in force on each race date (power and recharge limits, ramp rates, Overtake), with citations, refusing when the rules do not cover a question; about 30 golden questions. Fills the shared rule file and `config/regimes.yaml` |
| A3 Ground truth | 6b, extended when Part A starts | Neeti's generator: a straight-line car under the 2026 energy rules (power limit against speed with and without Overtake, ramp rates, recharge caps) with a planted deployment policy, sampled like OpenF1 |
| A4 Telemetry pipeline | 6c, then written when it starts | L0 lap reconstruction (Task 6c `reconstruct`, a physics-informed smoother, Savitzky–Golay as the baseline to beat); L1 track model (reference line from averaged position traces of sessions outside the comparison side, TUMFTM as a cross-check); L2 per-lap features checked against speed traps and sector times; L3 driving-state labeller |
| A5 Split and pre-registration | 6d, plus pre-registration | `config/splits.yaml` and the pre-registered hypotheses and thresholds, written before any run on the 2026 test races. The 2 to 3 feasibility races and all pooled fitting sit on the `calibrate` side; the test races sit on `compare` |
| A6 Deployment estimator and validation | written when it starts | A per-straight comparison of no derate against a derate starting at point s, giving a probability and an interval; engine power pooled per power-unit maker, drag per team and circuit; rule constraints from A2; baselines (f1-battery's threshold estimator, MIT, credited; a naive rule); versioned runs. RQ1: recovery on synthetic truth. RQ2: positive controls (Overtake eligibility, per-event recharge limits, the April package) and negative controls. A null result is reported with its bound. This replaces LLD §4's `infer_energy` as the source of real deployment estimates |
| A7 Service, agents and interface | written when it starts | API with health and metrics; read-only MCP tools; one playbook: a data agent (measured figures) → an estimate agent (inferred figures with intervals and cited constants) → principal summary. Ollama by default; cost and latency per brief; a 2D track map by driving state, per-straight estimates, a trust panel and chat; red team; handover pack |

If time runs short, cut in this order: pooled drag fitting, then L3, then MCP. Always keep the ground-truth recovery test, at least one positive control, the gate and the number guard.

### Part B1: simulation from first principles (Parth), alongside Part A

Builds the simulators from the maths (`docs/MATHEMATICAL_MODEL.md`) and from how games model cars. It runs on synthetic tracks and synthetic races only, so it needs no real telemetry and runs while Part A is built. Game code in `references/` (LibreCorsa, apex-f1, slipstream) is read to learn how a thing is done, and used only as a world with known parameters for testing. It is never evidence about real cars and is never vendored.

| Phase | Tasks | Ships |
|---|---|---|
| B1.1 Physics core | the lap-solver half of Phase 7, written when it starts, from LLD §2.2, §2.3, §3 | A mass-normalised car; aero with two drag modes; an engine map and electrical-machine limits; a battery and energy system with the 2026 limits read from the shared rule file (placeholder values marked unconfirmed until A2 fills it); the quasi-steady-state lap solver; sensitivity. Checked against closed-form cases and Task 6b's generator |
| B1.2 Energy lab on the model car | the policy half of Phase 9; Phase 10 RL | Rule-based, optimal-control and RL deployment policies and robustness tests, all on the simulated car |
| B1.3 Race simulation | 5, 8 to 13 | Synthetic races with known truth, the lap-time model, pit-loss and safety-car models, the race engine, candidate strategies, decision reviews, measured accuracy |
| B1.4 Simulation agents and team | 15, 17, 18, 19 to 21, 22 | The strategy team (engineer, strategist, prediction engineer, principal) and the simulation agent; briefs, decisions and the race-layer API routes; chat shell, strategy charts and the 3D track; the known-calls evaluation |

B1.1 comes first, so the lap solver and battery model are ready when Part A delivers and B2 can start.

### Part B2: simulation mapped from telemetry (Parth), after Part A

Starts only when Part A has published: real `LapTrace`s and `TrackModel`s (A4), the split and pre-registration (A5), and deployment estimates with their RQ1 and RQ2 status (A6). B2 maps from those published outputs only. It never reads raw telemetry and never re-derives Part A's results.

| Phase | Tasks | Ships |
|---|---|---|
| B2.1 Correlation | the correlation half of Phase 7, from LLD §5.1, §5.2 | Sim-versus-real gaps per segment, attribution, identifiability |
| B2.2 Calibration | Phase 8, from LLD §5.3 to §5.5 | Car versions fitted on `calibrate` circuits, graded on `compare` circuits, promoted only when a person confirms; the missing-physics list; the residual learner |
| B2.3 Battery mapped from telemetry | the real-map half of Phase 9 | The simulated battery and deployment set beside Part A's estimated deployment end points and relative energy, straight by straight. Done only where RQ2's positive controls passed; elsewhere reported as not possible, with Part A's bound |
| B2.4 Sim-versus-real agents | from LLD §7 | The correlation analyst and the `sim_vs_real` and `energy_review` playbooks. Part A's data and estimate agents play the real side (LLD §7's `real_race`) |

Phase 11 (second series) and the platform track follow later, owned by Parth unless agreed otherwise.

### Rules between the parts

1. The contract is Part 0's classes and the shared rule file. Changing either needs both owners.
2. Part A never imports Part B code (lap solver, energy model, powertrain, race engine), only Part 0's classes; otherwise the real-side estimates would carry the simulator's assumptions and the comparison would be circular. Part B never imports Part A's estimator or generator.
3. Neeti's generator (Task 6b) and Parth's lap solver are the two independent implementations each side is checked against. Part B's simulated laps may be used to test Part A's estimator, never to tune it.
4. B2 fits only on `calibrate` circuits and grades only on `compare` circuits; `check_disjoint` runs at every fit and every comparison.
5. Within a part, tasks go in the order listed. A task that needs another part's output waits for it: Task 9 (B1.3) needs Task 7 (A2), and all of B2 needs A4, A5 and A6.
6. Shared files have one owner each and both review changes to them: `parc/core`; `parc/api/app.py` (Part A creates it with health and metrics, and Task 18 adds the race-layer routes); `web/` (Part A's map, trust panel and chat; Part B's Tasks 19 to 21); the gate (each part adds its metrics).

Still to decide: who owns Part 0, and whether Part B also has a 7 December target.

---

## Phase 0: Foundations

### Task 1: Scaffold and import boundary

**Files:**
- Create: `pyproject.toml`, `Makefile`, `.importlinter`, `.gitignore`, `parc/__init__.py`, `parc/core/__init__.py`, `parc/f1/__init__.py`, `config/sim.yaml`, `config/regimes.yaml`, `config/models.yaml`
- Test: `tests/test_boundaries.py`

**Interfaces:**
- Produces: `make test`, `make lint` (ruff and `lint-imports`), package `parc`.
- `config/sim.yaml` (every value a default that `parc tune` may overwrite, except the year lists):

```yaml
tune_years: [2023, 2024]
validate_years: [2025]
test_years: [2026]
eras: {ground_effect: [2023, 2024, 2025], reg_2026: [2026]}
n_runs: 500
seed: 0
min_stint_laps: 5
max_stops: 3
top_k: 12
continuations: 5
min_gap_s: 0.5
overtake_delta_s: 0.8
pass_model: null
sc_gap_s: 0.4
vsc_lap_factor: 1.4
sc_lap_factor: 1.6
neutral_phase_bins: [0.2, 0.4, 0.6, 0.8, 1.0]
neutral_mean_laps_default: {sc: 4, vsc: 2}
neutral_prior: {starts: 1, laps: 40}
neutral_weights: {sc: {tyre: 0.3, fuel: 0.5}, vsc: {tyre: 0.5, fuel: 0.7}}
start_age_gamma: 1.0
pit_loss_default_s: 22.0
pit_stationary_s: 2.5
pit_loss_sc_ratio: 0.55
pit_loss_vsc_ratio: 0.7
gap_ahead_min_s: 1.5
residual_cut_mad: 3.5
student_t_nu: 4
prior_dominant_h: 0.5
n_param_draws: 20
p_poor: 0.8
regret_thr_points: 1.0
regret_thr_positions: 1.0
regret_thr_report_points: [0.5, 1.0, 2.0]
prior_sd: {deg_lin: 0.05, deg_quad: 0.002, offset_diff: 0.5, fuel_s_per_lap: 0.02}
priors:
  deg_lin: {SOFT: 0.08, MEDIUM: 0.05, HARD: 0.03}
  deg_quad: {SOFT: 0.0, MEDIUM: 0.0, HARD: 0.0}
  compound_offset: {SOFT: -0.6, MEDIUM: 0.0, HARD: 0.5}
  fuel_s_per_lap: 0.05
```

- [ ] **Step 1: Write the failing test**

```python
def test_core_does_not_import_f1():
    result = subprocess.run(["lint-imports"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
```

- [ ] **Step 2: Run `pytest tests/test_boundaries.py -v`.** Expected: FAIL, contract not configured.
- [ ] **Step 3: Create the scaffold.** One `forbidden` contract: source `parc.core`, forbidden `parc.f1`. `.gitignore` excludes `data/`, `.env`, `logs/`, `web/node_modules`, `web/dist`.
- [ ] **Step 4: Run `make lint && make test`.** Expected: PASS.
- [ ] **Step 5: Commit** `chore: scaffold, config and core/f1 import boundary`.

### Task 2: Core types

**Files:**
- Create: `parc/core/types.py`
- Test: `tests/core/test_types.py`

**Interfaces:**
- Produces:

```python
SIM_CAVEAT = "Modelled by a lap-level race simulation fitted on timing data; ignores tyre temperature, damage and driver error."
class Provenance(StrEnum): MEASURED; INFERRED; MODELLED
class Figure(BaseModel):
    id: str; label: str; value: float; unit: str
    provenance: Provenance; source: str; caveat: str | None = None
class ToolResult(BaseModel):
    tool: str; figures: list[Figure] = []; notes: list[str] = []
    data: dict = {}                        # chart payload for the UI
    data_provenance: Provenance | None = None   # required when data is non-empty
class Cut(BaseModel):
    event: str; session: str = "R"; lap: int | None = None   # lap None means the whole session is known
class ToolCall(BaseModel): name: str; args: dict = {}
@dataclass(frozen=True)
class Tool:
    name: str; description: str
    args: type[BaseModel]
    fn: Callable[[BaseModel, Cut], ToolResult]
def call_tool(tool: Tool, call: ToolCall, cut: Cut) -> ToolResult
```

`call_tool` validates `call.args` against `tool.args`. On a validation error, or any exception from `fn`, it returns a `ToolResult` with no figures and one note describing the problem. It never raises.

- [ ] **Step 1: Write the failing tests**

```python
def test_modelled_figure_requires_caveat():
    with pytest.raises(ValidationError):
        Figure(id="f", label="expected points", value=4.2, unit="pts", provenance=Provenance.MODELLED, source="sim")

def test_data_requires_provenance():
    with pytest.raises(ValidationError):
        ToolResult(tool="t", data={"x": [1]})

def test_bad_arguments_become_a_note():
    class A(BaseModel): driver: str
    tool = Tool("t", "d", A, lambda a, c: ToolResult(tool="t"))
    r = call_tool(tool, ToolCall(name="t", args={"drivr": "AAA"}), Cut(event="E"))
    assert r.figures == [] and r.notes

def test_tool_exception_becomes_a_note():
    class A(BaseModel): pass
    def boom(a, c): raise RuntimeError("x")
    assert call_tool(Tool("t", "d", A, boom), ToolCall(name="t"), Cut(event="E")).notes
```

- [ ] **Step 2: Run `pytest tests/core/test_types.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(core): tagged figures, tools that never raise, knowledge cut`.

### Task 3: Rendering and the unsourced-number guard

**Files:**
- Create: `parc/core/render.py`
- Test: `tests/core/test_render.py`

**Interfaces:**
- Produces:
  - `render(prose: str, figures: dict[str, Figure]) -> str` replaces `{{fig:ID}}` with `"<value> <unit> [M]"`, `[I]` or `[S]` (measured, inferred, simulated). Values print with at most two decimals. Unknown ID raises `KeyError`.
  - `find_unsourced_numbers(prose: str, allowed_text: list[str], vocabulary: list[str]) -> list[str]`
  - `template_answer(figures: list[Figure]) -> str`, one line per figure, used when model text fails twice.

The guard's algorithm: remove every `{{fig:...}}` placeholder; remove every whole-word occurrence of a vocabulary term (terms such as `Q3`, `FP2`, and labels such as `L18` supplied by the caller); then match `\d+(?:\.\d+)?`. A match is allowed only if the same numeral appears in `allowed_text` after the same vocabulary removal. Known limit, recorded in the README: a numeral from the question can be reused in another sense.

- [ ] **Step 1: Write the failing tests**

```python
FIG = Figure(id="e.0.gap", label="gap to car ahead", value=1.84, unit="s", provenance=Provenance.MEASURED, source="track_position")

def test_render_tags_provenance():
    assert render("Gap is {{fig:e.0.gap}}.", {"e.0.gap": FIG}) == "Gap is 1.84 s [M]."

def test_invented_number_is_caught():
    assert find_unsourced_numbers("He lost 0.4 s; gap {{fig:e.0.gap}}.", [], []) == ["0.4"]

def test_vocabulary_term_does_not_license_its_digit():
    assert find_unsourced_numbers("In Q3 he lost 3 s.", [], ["Q3"]) == ["3"]

def test_numeral_from_question_is_allowed():
    assert find_unsourced_numbers("At lap 18 the gap was {{fig:e.0.gap}}.", ["What should we do at lap 18?"], []) == []

def test_template_lists_every_figure():
    assert "1.84 s [M]" in template_answer([FIG])
```

- [ ] **Step 2: Run `pytest tests/core/test_render.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement** as described.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(core): rendering and unsourced-number guard`.

### Task 4: Snapshot store with a knowledge cut

**Files:**
- Create: `parc/core/store.py`
- Test: `tests/core/test_store.py` (builds a tiny snapshot in `tmp_path`)

**Interfaces:**
- Produces:
  - `Snapshot.open(root: Path) -> Snapshot` checks every file against `manifest.json` (`{path: sha256}`) and raises `SnapshotError` on any mismatch.
  - `Snapshot.id -> str`, the sha256 of the manifest.
  - `Snapshot.catalog() -> pd.DataFrame`, the `sessions` table unfiltered: `event, session, year, venue, session_start, total_laps, era`.
  - `Snapshot.table(name: str, cut: Cut, **eq) -> pd.DataFrame`
  - `write_snapshot(root: Path, tables: dict[str, pd.DataFrame]) -> None` writes `gold/<name>.parquet` and the manifest.

Visibility rule for `table`: every gold table has `event`, `session` and `lap`. A row is visible when its session started before the cut's session, or it is in the cut's session and `cut.lap is None or row.lap <= cut.lap`. Session start times come from the catalog. An unknown cut session raises `SnapshotError`. `eq` filters are applied at read time through pyarrow.

- [ ] **Step 1: Write the failing tests**

```python
def test_laps_after_the_cut_are_invisible(tiny):
    df = tiny.table("laps", Cut(event="E2", lap=10))
    assert df[df.event == "E2"].lap.max() == 10

def test_earlier_events_are_fully_visible(tiny):
    df = tiny.table("laps", Cut(event="E2", lap=10))
    assert df[df.event == "E1"].lap.max() == 30

def test_later_events_are_invisible(tiny):
    assert "E2" not in set(tiny.table("laps", Cut(event="E1")).event)

def test_practice_of_same_event_is_visible_from_the_race(tiny):
    assert "FP2" in set(tiny.table("laps", Cut(event="E2", lap=1)).session)

def test_equality_filter(tiny):
    assert set(tiny.table("laps", Cut(event="E2"), driver="AAA").driver) == {"AAA"}

def test_tampered_file_is_rejected(tiny_root):
    (tiny_root / "gold" / "laps.parquet").write_bytes(b"x")
    with pytest.raises(SnapshotError): Snapshot.open(tiny_root)
```

- [ ] **Step 2: Run `pytest tests/core/test_store.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(core): hashed snapshot with cut-filtered reads`.

---

## Phase 1: Data

### Task 5: Synthetic race with known truth

**Files:**
- Create: `scripts/make_fixtures.py`, `tests/fixtures/syn/` (generated, committed), `tests/conftest.py`
- Test: `tests/test_fixture.py`

**Interfaces:**
- Produces the `syn` snapshot and `tests/fixtures/syn/truth.json`. Fixtures `syn` (a `Snapshot`) and `truth` (a dict) in `conftest.py`.
- Gold tables, the same schema the real ingest produces:
  - `sessions(event, session, year, venue, session_start, total_laps, era)`
  - `laps(event, session, driver, team, lap, lap_time_s, compound, tyre_age, stint, pit_in, pit_out, track_status, is_wet, position, cum_time_s)`
  - `pits(event, session, driver, lap, pit_lane_s)`
  - `intervals(event, session, driver, lap, gap_ahead_s, gap_leader_s)` (the Task 6a schema; the leader's `gap_ahead_s` is null)
  - `status(event, session, lap, track_status)` with values `green|yellow|sc|vsc|red`
  - `weather(event, session, lap, rainfall, track_temp_c, air_temp_c)`
  - `track_outline(event, session, lap, idx, x, y, z)` (lap 0)
  - `track_position(event, session, lap, driver, x, y, z)`
  - `grid(event, session, lap, driver, team, position, compound)` (lap 0: starting order and starting tyre)
- Content: venue `SynRing`. `Syn GP 1` (2025, 30 laps, era `ground_effect`, no safety car), `Syn GP 2` (2026, 30 laps, era `reg_2026`, no safety car) and `Syn GP 3` (2026, 30 laps, safety car on laps 20 to 22), each with `FP2` and `R`. `Syn Wet GP` (2026, last in date order) with rainfall from lap 5. The planted decisions sit in a race with no safety car so that their verdicts do not depend on one. Six drivers: `AAA`, `BBB` (team T1), `CCC`, `DDD` (T2), `EEE`, `FFF` (T3).
- The generator is a plain, explicit lap loop written independently of `parc/f1/sim`, so engine tests compare two implementations. Lap time is `base + compound_offset + deg_lin * age + fuel * laps_remaining + noise(sd 0.15)`, with the values stored in `truth.json`. On safety-car laps, tyre age and laps remaining advance by the SC weights stored in `truth.json` (D03). A stop costs `pit_lane_s - t_seg_s + out_lap_loss_s`, each stored in `truth.json` with their sum as `pit_loss_s` (D04). `intervals` comes from the cumulative times; base paces are spread so that at least 60 % of race laps have `gap_ahead_s` above 1.5 s, which the generator asserts (D02).
- Planted decisions in `Syn GP 2`, recorded in `truth.json` under `planted`: `AAA` stops on the lap that minimises its no-traffic race time; `BBB` stops on lap 4 onto `HARD` with base pace in the top three. The generator asserts, by brute force over stop laps with its own formula, that `BBB`'s stop costs at least 8 seconds of race time against its best stop lap and at least one finishing position in a noise-free rerun.

- [ ] **Step 1: Write the failing tests**

```python
def test_fixture_has_all_tables(syn):
    for name in ("laps", "pits", "intervals", "status", "weather", "track_outline", "track_position", "grid"):
        assert not syn.table(name, Cut(event="Syn GP 2")).empty

def test_truth_records_planted_decisions(truth):
    assert truth["planted"]["BBB"]["stop_lap"] == 4 and truth["planted"]["BBB"]["cost_s"] >= 8.0

def test_cum_time_is_running_sum(syn):
    d = syn.table("laps", Cut(event="Syn GP 1"), driver="AAA", session="R").sort_values("lap")
    assert np.allclose(d.cum_time_s.values, d.lap_time_s.cumsum().values, atol=1e-6)
```

- [ ] **Step 2: Run `pytest tests/test_fixture.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement the generator** with a fixed seed, run it, commit the output.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `test: synthetic races with known parameters and planted decisions`.

### Task 6: OpenF1 ingest

**Files:**
- Create: `parc/f1/ingest/openf1.py`, `parc/f1/ingest/gold.py`, `parc/f1/ingest/quality.py`, `parc/cli.py`
- Test: `tests/f1/test_gold.py`, `tests/f1/test_quality.py` (bronze JSON samples under `tests/fixtures/openf1_sample/`, hand-written in the API's shape)

**Interfaces:**
- Produces:
  - `fetch(year: int, out: Path, client: httpx.Client, max_per_s: float = 2.5) -> None` writes one JSON file per endpoint per session under `out/bronze/`, for sessions named Race, Qualifying and Practice 1 to 3. Endpoints: `meetings, sessions, drivers, laps, stints, pit, position, race_control, weather, location`. Retries on HTTP 429 with backoff. This is the only network code in the project.
  - `to_gold(bronze: Path) -> dict[str, pd.DataFrame]` returns the Task 5 tables.
  - `check(tables: dict[str, pd.DataFrame]) -> QualityReport` with `dropped: dict[str, int]` and `fatal: list[str]`.
  - `python -m parc.cli snapshot --years 2023 2024 2025 2026 --out data/snapshots/<name>`: fetch, normalise, check, refuse to write on any fatal problem, write `quality_report.json`.
- Normalisation decisions:
  - Driver key is the three-letter acronym. Session codes are `R, Q, FP1, FP2, FP3`. Sprint weekends keep only those sessions.
  - `compound`, `tyre_age` and `stint` come from joining stints to laps; `tyre_age = tyre_age_at_start + (lap - lap_start)`.
  - `pit_in` is true on the lap of a pit entry, `pit_out` on the following lap.
  - `pit_lane_s` is OpenF1 `lane_duration`, the time from pit entry to pit exit; `pit_duration` is never read (`docs/DECISIONS.md` D04).
  - `track_status` per lap is the most severe status active during that lap, from race control messages (`red > sc > vsc > yellow > green`).
  - `is_wet` is true when rainfall is recorded during the lap or the compound is `INTERMEDIATE` or `WET`.
  - `cum_time_s` is lap end time minus race start; `position` is the position record nearest the lap end.
  - `track_outline` is one clean lap of the pole-sitter's location samples; `track_position` is each car's location sample nearest the moment the leader completes each lap.
  - `grid` comes from the starting-grid endpoint, with each driver's first-stint compound.
  - `era` comes from `config/sim.yaml`.
  - Telemetry (`car_data`, per-driver `location`) and `intervals` are added by Task 6a.
- Quality: lap times outside 50 to 300 seconds and laps with no time are dropped and counted. Fatal: a missing table or column, a session with no laps, more than 5% of race laps dropped, or `cum_time_s` not increasing within a driver.

- [ ] **Step 1: Write the failing tests**

```python
def test_tyre_age_continues_from_stint_start(sample_gold):
    laps = sample_gold["laps"]
    row = laps[(laps.driver == "AAA") & (laps.lap == 3)].iloc[0]     # stint started lap 1 with age 2
    assert row.tyre_age == 4 and row.compound == "MEDIUM"

def test_safety_car_lap_is_marked(sample_gold):
    s = sample_gold["status"]
    assert s[s.lap == 5].track_status.iloc[0] == "sc"

def test_pit_laps_are_flagged(sample_gold):
    laps = sample_gold["laps"]
    assert laps[(laps.driver == "AAA") & (laps.lap == 6)].pit_in.iloc[0]
    assert laps[(laps.driver == "AAA") & (laps.lap == 7)].pit_out.iloc[0]

def test_impossible_lap_time_is_dropped_and_counted(sample_gold_with_bad_lap):
    assert check(sample_gold_with_bad_lap).dropped["laps"] == 1

def test_non_increasing_time_is_fatal(sample_gold_scrambled):
    assert any("cum_time" in f for f in check(sample_gold_scrambled).fatal)
```

- [ ] **Step 2: Run `pytest tests/f1/test_gold.py tests/f1/test_quality.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.** Before writing `fetch`, read the current endpoint documentation at openf1.org and record any field-name difference in `docs/DECISIONS.md`; adjust the sample files to match.
- [ ] **Step 4: Run the tests.** Expected: PASS. The real snapshot is built later by a person (`make snapshot`); no test depends on it.
- [ ] **Step 5: Commit** `feat(f1): OpenF1 ingest, gold tables and quality checks`.

### Task 6a: Telemetry ingest

The telemetry channel (Tasks 6a to 6d) is built first among the data work, before the race model. It produces real-side data only; nothing in it simulates.

**Files:**
- Modify: `parc/f1/ingest/openf1.py`, `parc/f1/ingest/gold.py`, `parc/f1/ingest/quality.py`, `parc/core/store.py`, `parc/cli.py`
- Test: `tests/f1/test_telemetry_gold.py`, `tests/core/test_store.py` (partition tests added), bronze samples for two drivers over three laps of one race and one qualifying session under `tests/fixtures/openf1_sample/`

**Interfaces:**
- Produces:
  - `fetch(year: int, out: Path, client: httpx.Client, max_per_s: float = 2.5, telemetry: bool = False) -> None`. Always adds `intervals` per driver for Race sessions. With `telemetry`, also fetches `car_data` and `location` per driver for Race and Qualifying sessions only, one JSON file per endpoint per driver per session under `out/bronze/`. Still the only network code.
  - `to_gold` adds these tables; the telemetry tables exist only when bronze telemetry exists:
    - `intervals(event, session, driver, lap, gap_ahead_s, gap_leader_s)`: the record nearest each lap end; a null interval stays null.
    - `car_data(event, session, driver, lap, t_utc, t_lap_s, v_mps, throttle, brake, gear, rpm, drs)`: `throttle` in 0 to 1, `brake` boolean, `drs` raw.
    - `location(event, session, driver, lap, t_utc, t_lap_s, x_m, y_m, z_m)`.
  - Lap assignment: a sample belongs to lap n when lap n's start ≤ t < lap n+1's start; the last lap ends at its start plus its lap time. `t_lap_s` is seconds since the lap start. Samples outside every lap get a null `lap`; `check` drops and counts them.
  - Units are converted to SI once, here. Before writing a conversion, read the units at openf1.org; where a unit is not stated, check it on the sample (location distance against integrated speed) and record the factor in `docs/DECISIONS.md`.
  - `write_snapshot(root: Path, tables: dict[str, pd.DataFrame], partition_by: dict[str, list[str]] | None = None) -> None`. A table named in `partition_by` (by default `car_data` and `location`, by `event` and `session`) is written as `gold/<name>/event=<e>/session=<s>/part.parquet`; every partition file is in the manifest.
  - `Snapshot.table` reads partitioned tables through `pyarrow.dataset` with the Task 4 visibility rule unchanged, and never opens a partition whose session started after the cut's session.
  - `check` adds, per session and driver: median sample gap, share of samples assigned to a lap, and a location-scale check, with thresholds as constants in `quality.py` recorded in `docs/DECISIONS.md`. A failing session-driver pair is excluded from the telemetry tables and listed in a new `QualityReport.excluded: list[str]`; it is not fatal.
  - CLI: `python -m parc.cli snapshot --years 2026 --telemetry --out data/snapshots/<name>`. Telemetry is fetched one year at a time, starting with 2026.

- [ ] **Step 1: Write the failing tests**

```python
def test_telemetry_is_off_by_default(tmp_path):
    t = RecordingTransport(SAMPLE_RESPONSES)          # test helper: httpx.MockTransport over the bronze samples, recording URLs
    fetch(2026, tmp_path, httpx.Client(transport=t, base_url=OPENF1))
    assert not any("/car_data" in u for u in t.urls)

def test_telemetry_is_race_and_qualifying_only(tmp_path):
    t = RecordingTransport(SAMPLE_RESPONSES)
    fetch(2026, tmp_path, httpx.Client(transport=t, base_url=OPENF1), telemetry=True)
    assert {session_of(u) for u in t.urls if "/car_data" in u} == {"R", "Q"}

def test_samples_fall_inside_their_lap(sample_gold):
    laps = sample_gold["laps"][["event", "session", "driver", "lap", "lap_time_s"]]
    cd = sample_gold["car_data"].dropna(subset=["lap"]).merge(laps, on=["event", "session", "driver", "lap"])
    assert (cd.t_lap_s >= 0).all() and (cd.t_lap_s < cd.lap_time_s).all()

def test_samples_outside_any_lap_are_dropped_and_counted(sample_gold):
    assert check(sample_gold).dropped["car_data"] == 2        # the sample has two samples before the race start

def test_telemetry_after_the_cut_is_invisible(tiny_tel):
    df = tiny_tel.table("car_data", Cut(event="E2", lap=10))
    assert df[df.event == "E2"].lap.max() == 10

def test_later_sessions_are_never_opened(tiny_tel, opened_paths):   # fixture records every parquet path read
    tiny_tel.table("car_data", Cut(event="E2", lap=10))
    assert not any("event=E3" in p for p in opened_paths)

def test_gap_ahead_is_taken_nearest_the_lap_end(sample_gold):
    g = sample_gold["intervals"]
    assert g[(g.driver == "BBB") & (g.lap == 2)].gap_ahead_s.iloc[0] == pytest.approx(1.2)   # the sample's record nearest lap 2's end
```

- [ ] **Step 2: Run `pytest tests/f1/test_telemetry_gold.py tests/core/test_store.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.** Check the `car_data`, `location` and `intervals` field names and units at openf1.org first and record differences in `docs/DECISIONS.md`.
- [ ] **Step 4: Run the tests.** Expected: PASS. The real telemetry snapshot is built later by a person; no test depends on it.
- [ ] **Step 5: Commit** `feat(f1): telemetry ingest behind --telemetry, lap-assigned and partitioned`.

### Task 6b: Synthetic telemetry with known truth

**Files:**
- Create: `scripts/make_lap_fixtures.py`, `tests/fixtures/lapsyn/` (generated, committed)
- Modify: `tests/conftest.py` (fixtures `lapsyn`, a `Snapshot`, and `laptruth`, a dict), `Makefile` (`make fixtures` also runs this generator)
- Test: `tests/test_lap_fixture.py`

**Interfaces:**
- Produces the `lapsyn` snapshot with the gold tables telemetry needs (`sessions`, `laps`, `intervals`, `car_data`, `location`, in the Task 5, 6 and 6a schemas), `tests/fixtures/lapsyn/truth.json`, one racing line per circuit in TUMFTM's file format under `tests/fixtures/lapsyn/sources/tumftm/syn/`, `tests/fixtures/lapsyn/tracks.yaml` (format in Task 6c) and `tests/fixtures/lapsyn/splits.yaml` (format in Task 6d).
- Content: three toy closed circuits, `SynRing`, `SynHairpin` and `SynSweep`, each with one Qualifying session in 2026 (events `SynRing 2026`, `SynHairpin 2026`, `SynSweep 2026`, era `reg_2026`), plus `SynRing 2025` Qualifying (era `ground_effect`). Two teams (`T1`: `AAA`, `BBB`; `T2`: `CCC`, `DDD`), three flying laps per driver per session.
- The generator is a plain, explicit point-mass lap integration written independently of `parc/physics`, `parc/telemetry` and `parc/correlate`, so the reconstruction and, later, the lap solver are checked against a second implementation: corner limit from grip and downforce; forward pass with power, drag and the traction limit with longitudinal load transfer; backward pass with braking; the friction ellipse in both passes; and, for 2026 cars, the C5.2.8 power caps (`docs/MATHEMATICAL_MODEL.md` 4.1, 4.3, 4.5; D10). It integrates on a fine distance grid. Each team has known mass-normalised parameters (`p_over_m` per straight, `cda_over_m`, `cla_over_m`, `mu`, `mu_x`, and the traction terms `h_over_l`, `rear_weight_frac`, `rear_downforce_frac`); 2026 cars add a planted electrical deployment per straight. The axle car of 4.12 is not part of this task (Roadmap).
- Sampling as OpenF1 delivers it: irregular sample times at about 3.7 Hz from a fixed, seeded gap pattern, speed rounded to whole km/h, location with small noise, `car_data` and `location` on separate clocks. Planted: one lap of `BBB` at `SynHairpin 2026` with a sample gap of about 1.2 s; one lap of `CCC` at `SynSweep 2026` with a car less than 1.0 s ahead in `intervals`.
- `truth.json`: parameters per team and era, `deployment_kw` per era and straight, the true speed on a 2 m grid (`grid_m[circuit]`, `speed_mps[event][driver][lap]`), `planted_gap` (event, driver, lap, `s_from_m`, `s_to_m`), `traffic_lap`, and `corners[circuit]`, the corner count.
- `splits.yaml`: era `reg_2026` calibrates `SynRing` and `SynHairpin` and compares `SynSweep`; era `ground_effect` calibrates `SynRing` and compares nothing.

- [ ] **Step 1: Write the failing tests**

```python
def test_lap_fixture_has_all_tables(lapsyn):
    for name in ("laps", "intervals", "car_data", "location"):
        assert not lapsyn.table(name, Cut(event="SynSweep 2026", session="Q")).empty

def test_sampling_looks_like_openf1(lapsyn):
    cd = lapsyn.table("car_data", Cut(event="SynRing 2026", session="Q"), driver="AAA").sort_values("t_utc")
    gaps = np.diff(cd.t_utc.values) / np.timedelta64(1, "s")
    assert 0.2 < np.median(gaps) < 0.35 and gaps.std() > 0
    assert np.allclose(cd.v_mps * 3.6, np.round(cd.v_mps * 3.6))

def test_truth_records_what_was_planted(laptruth):
    assert laptruth["planted_gap"]["driver"] == "BBB" and laptruth["traffic_lap"]["driver"] == "CCC"
    assert set(laptruth["corners"]) == {"SynRing", "SynHairpin", "SynSweep"} and laptruth["deployment_kw"]["reg_2026"]

def test_lap_generator_imports_no_engine():
    tree = ast.parse(Path("scripts/make_lap_fixtures.py").read_text())
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any(m.startswith(("parc.physics", "parc.telemetry", "parc.correlate", "parc.f1.sim")) for m in mods)
```

- [ ] **Step 2: Run `pytest tests/test_lap_fixture.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement the generator** with `numpy.random.default_rng(seed)`, run it, commit the output.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `test: synthetic telemetry with known car parameters and planted gaps`.

### Task 6c: Track model and real-lap reconstruction

**Files:**
- Create: `parc/physics/__init__.py`, `parc/physics/track.py`, `parc/physics/trace.py`, `parc/telemetry/__init__.py`, `parc/telemetry/align.py`, `config/tracks.yaml`, `tests/helpers.py`
- Modify: `.importlinter` (two `forbidden` contracts from `docs/LLD.md` §1: `parc.physics` imports nothing from the project but `parc.core`; `parc.telemetry` nothing but `parc.physics` and `parc.core`), `pyproject.toml` (add SciPy)
- Test: `tests/physics/test_track.py`, `tests/telemetry/test_align.py`

**Interfaces:**
- Produces:

```python
# parc/physics/track.py
class TrackError(ValueError): ...
class Segment(BaseModel): ...            # exactly as docs/LLD.md §2.1
class TrackModel(BaseModel): ...         # exactly as docs/LLD.md §2.1
def from_line(circuit: str, xy_m: np.ndarray, source: str, official_length_m: float, ds_m: float = 1.0,
              z_m: np.ndarray | None = None) -> TrackModel
def build(circuit: str, *, sources: Path = Path("data/sources"), tracks: Path = Path("config/tracks.yaml")) -> TrackModel
# parc/physics/trace.py
class LapTrace(BaseModel): ...           # exactly as docs/LLD.md §2.4
# parc/telemetry/align.py
def reconstruct(snap: Snapshot, cut: Cut, driver: str, lap: int, track: TrackModel) -> LapTrace
```

- `from_line`: resample the closed line at `ds_m`, smooth and close it, and take signed curvature from the smoothed line. Raise `TrackError` when the closure gap is 1 m or more or the length differs from `official_length_m` by more than 1 %. Every stretch whose peak |κ| exceeds the corner threshold (a module constant recorded in `docs/DECISIONS.md`) is a corner segment; the stretches between are straights. `curvature_sigma_per_m` comes from the smoothing residual. Braking segments come later, from real braking zones.
- `build` reads `config/tracks.yaml` (`tumftm_commit: <commit>` and `circuits: {<circuit>: {tumftm: <name>, official_length_m: <m>}}`) and the person's pinned copy under `sources/tumftm/<commit>/`; `source` is `"tumftm:<name>@<commit>"`. A venue TUMFTM lacks, or one failing the length check, is built from OpenF1 `track_outline` of a session outside the comparison side only, named in `source`. TUMFTM geometry is published static geometry, a fixed property of the circuit and exempt from leak checks. A track built from `track_outline` is derived from telemetry: it takes that session as its cut and serves only later cuts (D11).
- `reconstruct` follows `docs/LLD.md` §4 steps 1 to 6: it reads `car_data` and `location` through `snap.table(..., cut, driver=driver)`; projects location onto the line (k-d tree, then local refinement, rejecting samples more than 15 m away); cross-checks projected distance against integrated speed; resamples speed onto the grid with `valid = False` inside any gap longer than two samples, never interpolating across it; sets `v_sigma_mps` from speed rounding, sampling and alignment; and takes `lap_time_s` and sector times from the `laps` table. `origin` is `"real"`. It raises `ValueError` for a lap after `cut.lap` in the cut's session. When a later tool turns a trace into figures, sampled speeds are `MEASURED` and anything resampled or aligned is `INFERRED`.
- `tests/helpers.py` holds `scramble_after(snap, event, lap, out, session="R") -> Snapshot`, which rewrites every row after `lap` with noise, telemetry included. Tasks 9 and 12 reuse it.

- [ ] **Step 1: Write the failing tests**

```python
CIRCLE = np.linspace(0, 2 * np.pi, 400, endpoint=False)

def test_circle_has_constant_curvature():
    tr = from_line("C", np.c_[100 * np.cos(CIRCLE), 100 * np.sin(CIRCLE)], "test", 2 * np.pi * 100)
    assert np.allclose(np.abs(tr.kappa_per_m), 0.01, rtol=0.02)

def test_length_mismatch_is_refused():
    with pytest.raises(TrackError):
        from_line("C", np.c_[100 * np.cos(CIRCLE), 100 * np.sin(CIRCLE)], "test", 700.0)

def test_corners_match_the_truth(laptruth):
    tr = build("SynHairpin", sources=LAPSYN / "sources", tracks=LAPSYN / "tracks.yaml")
    assert sum(s.kind == "corner" for s in tr.segments) == laptruth["corners"]["SynHairpin"]

def test_reconstruction_matches_the_planted_speed(lapsyn, laptruth, ring):
    tr = reconstruct(lapsyn, Cut(event="SynRing 2026", session="Q"), "AAA", 2, ring)
    true_v = np.interp(tr.s_m, laptruth["grid_m"]["SynRing"], laptruth["speed_mps"]["SynRing 2026"]["AAA"]["2"])
    ok = np.array(tr.valid)
    err = np.abs(np.array(tr.v_mps) - true_v)[ok]
    assert (err <= 3 * np.array(tr.v_sigma_mps)[ok]).mean() > 0.95

def test_planted_gap_is_invalid_not_interpolated(lapsyn, laptruth, hairpin):
    g = laptruth["planted_gap"]
    tr = reconstruct(lapsyn, Cut(event=g["event"], session="Q"), g["driver"], g["lap"], hairpin)
    s, valid = np.array(tr.s_m), np.array(tr.valid)
    assert not valid[(s > g["s_from_m"]) & (s < g["s_to_m"])].any()

def test_lap_time_comes_from_timing(lapsyn, ring):
    cut = Cut(event="SynRing 2026", session="Q")
    laps = lapsyn.table("laps", cut, driver="AAA")
    assert reconstruct(lapsyn, cut, "AAA", 2, ring).lap_time_s == laps[laps.lap == 2].lap_time_s.iloc[0]

def test_reconstruction_ignores_later_laps(lapsyn, ring, tmp_path):
    cut = Cut(event="SynRing 2026", session="Q", lap=2)
    a = reconstruct(lapsyn, cut, "AAA", 2, ring)
    b = reconstruct(scramble_after(lapsyn, "SynRing 2026", lap=2, out=tmp_path, session="Q"), cut, "AAA", 2, ring)
    assert a.model_dump() == b.model_dump()

def test_lap_after_the_cut_is_refused(lapsyn, ring):
    with pytest.raises(ValueError):
        reconstruct(lapsyn, Cut(event="SynRing 2026", session="Q", lap=1), "AAA", 2, ring)
```

- [ ] **Step 2: Run `pytest tests/physics tests/telemetry -v`.** Expected: FAIL.
- [ ] **Step 3: Implement** with NumPy and `scipy.spatial.cKDTree`.
- [ ] **Step 4: Run `make lint && make test`.** Expected: PASS, including the new import contracts.
- [ ] **Step 5: Commit** `feat(physics,telemetry): track model and leak-free real-lap reconstruction`.

### Task 6d: Calibration and comparison split

**Files:**
- Create: `parc/core/split.py`, `config/splits.yaml`
- Modify: `tests/test_lap_fixture.py` (one test added)
- Test: `tests/core/test_split.py` (toy keys only)

**Interfaces:**
- Produces:

```python
class OverlapError(ValueError): ...
class Split(BaseModel):
    era: str; calibrate: list[str]; compare: list[str]; written_by: str; written_on: date
def load_splits(path: Path) -> dict[str, Split]
def check_disjoint(fit_keys: Iterable[str], compare_keys: Iterable[str]) -> None
```

- Keys are plain strings (circuit ids); `parc/core` knows nothing about F1, so callers build the keys.
- `load_splits` reads a YAML list of `Split` entries, returns them keyed by era, and raises `OverlapError` when an era lists a key on both sides.
- `check_disjoint` raises `OverlapError` naming every shared key, and returns nothing when the two sets are disjoint. Every fit (from Phase 7: `calibrate.fit`, residual training, any policy trained against real data) calls it with its laps' circuits against the era's `compare` list. Every comparison (`compare.gaps`, `compare_versions`) calls it with the car version's `fitted_on` against the compared circuits.
- `config/splits.yaml`: the format documented at the top, and one empty entry per era (`calibrate: []`, `compare: []`, `written_by: ""`). A person fills it before Phase 7 starts and never edits it after results are seen; git history is the record. The builder never fills it.
- Task 23 adds `overlap_free` to the gate.

- [ ] **Step 1: Write the failing tests**

```python
def test_shared_key_raises_and_is_named():
    with pytest.raises(OverlapError, match="B"):
        check_disjoint(["A", "B"], ["B", "C"])

def test_disjoint_keys_pass():
    assert check_disjoint(["A"], ["C"]) is None

def test_file_with_a_key_on_both_sides_is_rejected(tmp_path):
    p = tmp_path / "splits.yaml"
    p.write_text("- {era: e, calibrate: [A, B], compare: [B], written_by: t, written_on: 2026-11-23}\n")
    with pytest.raises(OverlapError):
        load_splits(p)

def test_synthetic_split_is_disjoint():                     # added to tests/test_lap_fixture.py
    s = load_splits(Path("tests/fixtures/lapsyn/splits.yaml"))["reg_2026"]
    check_disjoint(s.calibrate, s.compare)
    assert s.compare == ["SynSweep"]
```

- [ ] **Step 2: Run `pytest tests/core/test_split.py tests/test_lap_fixture.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(core): calibration and comparison split with a failing overlap check`.

### Task 7: Eras and rule changes

**Files:**
- Create: `parc/f1/regimes.py`
- Test: `tests/f1/test_regimes.py`

**Interfaces:**
- Produces:
  - `class RegimeEvent(BaseModel): id: str; summary: str; effective: date; source: str`
  - `load_regimes(path: Path) -> list[RegimeEvent]`
  - `breaks_between(a: date, b: date, regimes: list[RegimeEvent]) -> list[RegimeEvent]` returns events with `min(a, b) < effective <= max(a, b)`.
  - `poolable(snap: Snapshot, cut: Cut, other_event: str, regimes) -> tuple[bool, list[str]]` is true when the other event is in the same era as the cut's event and no regime event lies between them; the list holds the summaries of whatever blocks it.
- `config/regimes.yaml`:

```yaml
- id: reg-2026
  effective: 2026-01-01
  summary: New 2026 technical regulations (power unit and chassis).
  source: FIA 2026 Formula 1 Technical Regulations
- id: miami-2026-energy
  effective: 2026-05-01
  summary: Energy-management package from the Miami GP; peak super-clip power 250 kW to 350 kW, qualifying recharge 8 MJ to 7 MJ.
  source: FIA statement, 20 April 2026
```

- [ ] **Step 1: Write the failing tests**

```python
def test_era_boundary_blocks_pooling(syn, regimes):
    ok, why = poolable(syn, Cut(event="Syn GP 2"), "Syn GP 1", regimes)
    assert not ok and any("2026" in w for w in why)

def test_break_is_found_regardless_of_order(regimes):
    assert [r.id for r in breaks_between(date(2026, 6, 1), date(2026, 4, 1), regimes)] == ["miami-2026-energy"]

def test_no_break_inside_a_stable_period(regimes):
    assert breaks_between(date(2024, 3, 1), date(2025, 10, 1), regimes) == []
```

- [ ] **Step 2: Run `pytest tests/f1/test_regimes.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): eras, rule changes and the pooling rule`.

---

## Phase 2: Model

### Task 8: Lap-time model

**Files:**
- Create: `parc/f1/model/laptime.py`
- Test: `tests/f1/model/test_laptime.py`

**Interfaces:**
- Produces:

```python
class PriorSd(BaseModel):                       # prior sd per parameter, in physical units (D01)
    deg_lin: float = 0.05; deg_quad: float = 0.002; offset_diff: float = 0.5; fuel_s_per_lap: float = 0.02
class Priors(BaseModel):
    deg_lin: dict[str, float]; deg_quad: dict[str, float]
    compound_offset: dict[str, float]; fuel_s_per_lap: float; sd: PriorSd = PriorSd()
class LapFitSettings(BaseModel):                # from config/sim.yaml
    gap_ahead_min_s: float = 1.5; nu: float = 4.0; gamma: float = 1.0; dominant_h: float = 0.5
    residual_cut_mad: float = 3.5
    weights: dict[str, dict[str, float]] = {"sc": {"tyre": 0.3, "fuel": 0.5}, "vsc": {"tyre": 0.5, "fuel": 0.7}}
class LapModel(BaseModel):
    base_s: dict[str, float]; compound_offset_s: dict[str, float]            # MEDIUM is 0
    deg_lin: dict[str, float]; deg_quad: dict[str, float]; fuel_s_per_lap: float
    sigma_s: float; rho: float = 0.0; nu: float = 4.0                        # AR(1) residual, Student-t innovations
    n_laps_used: int; priors_dominant: list[str]                              # from prior influence H
    offset_identified: dict[str, bool] = {}
    param_names: list[str] = []; cov: list[list[float]] = []                  # posterior covariance
    residual_cut_check: dict[str, float] = {}                                 # deg_lin refitted without cut laps
def equivalent_laps(laps: pd.DataFrame, total_laps: int, s: LapFitSettings) -> pd.DataFrame
def clean_laps(laps: pd.DataFrame, intervals: pd.DataFrame, s: LapFitSettings) -> pd.DataFrame
def fit_lap_model(laps: pd.DataFrame, intervals: pd.DataFrame, total_laps: int, priors: Priors,
                  s: LapFitSettings = LapFitSettings()) -> LapModel
def draw_models(m: LapModel, n: int, rng: np.random.Generator) -> list[LapModel]
def predict_lap(m: LapModel, driver: str, compound: str, tyre_age: float, laps_remaining: float) -> float
```

The maths is `docs/MATHEMATICAL_MODEL.md` 3.1, 3.2 and 3.6; the decisions are D01 to D03 in `docs/DECISIONS.md`.

- `equivalent_laps` adds `age_eq` and `fuel_left_eq` in green-lap equivalents (D03). A lap counts 1, or the `sc` or `vsc` weight when its `track_status` is `sc` or `vsc`; any other status counts as green. `age_eq` is `gamma` times the set's age at the stint's first lap, plus the tyre weights of the stint's earlier laps. `fuel_left_eq` is `total_laps - 1` minus the fuel weights of all earlier race laps. On an all-green race they equal `tyre_age` and `total_laps - lap`.
- A clean lap (D02): race session, `track_status == "green"`, not wet, not `pit_in` or `pit_out`, lap greater than 1, and `gap_ahead_s` at the lap end above `gap_ahead_min_s`. The leader counts as clear; any other lap with a null gap is not clean. There is no rule on lap time.
- The model: `lap_time = base[d] + offset[c] + deg_lin[c] * age_eq + deg_quad[c] * age_eq**2 + fuel * fuel_left_eq + eps`, with `offset["MEDIUM"] = 0` and its column dropped.
- The fit (D01) is the row "AR(1) with Student-t innovations" of 3.1. Centre and scale every column (age in units of 10 laps). Within each run of consecutive clean laps of a stint, condition on its first lap and replace each later row by `row_t - rho * row_{t-1}`, for `y` and `X` alike. Then repeat until `rho` changes by less than 1e-4, or 50 times: weights `(nu + 1) / (nu + e**2 / sigma**2)`; a weighted ridge toward the priors with `Lambda_jj = sigma**2 / tau_j**2` (`tau` from `priors.sd`, zero on driver bases); `sigma**2 = sum(w * e**2) / n`; `rho` from a weighted regression of each residual on the one before. Wear is pooled across compounds: `deg_lin[c] = prior[c] + u + d_c`, with one shared `u` and one `d_c` per compound, each with sd `tau_k / sqrt(2)`. A driver with no clean laps gets the field median base. `sigma_s` is floored at 0.05.
- Prior influence, on the scaled design at convergence: `H = (X'WX + Lambda)^-1 Lambda`, the derivative of each estimate with respect to each prior centre. `priors_dominant` lists each compound whose `deg_lin` has a derivative above `dominant_h` with respect to its own prior centre or to the fuel prior, and `"fuel"` when the fuel coefficient's own derivative is above it. `offset_identified[c]` is true when the derivative of `offset[c]` with respect to its own prior is below `dominant_h`.
- `cov` is `sigma**2 (X'CX + Lambda)^-1` in physical units with `C = (nu + 1) / (nu + 3)` (P33), with `rho` and `sigma` held fixed; `param_names` labels its rows (`"deg_lin:MEDIUM"`, `"fuel"`, `"base:AAA"`, ...). `draw_models` samples models from the normal with that covariance, for the parameter draws of D07.
- `residual_cut_check` refits without laps whose first-fit residual exceeds `residual_cut_mad * 1.4826 * MAD` and records `deg_lin` per compound. It is reported beside the fit and never used (D02).

- [ ] **Step 1: Write the failing tests**

```python
def fit_at(syn, event, priors, lap=None):
    cut = Cut(event=event, lap=lap) if lap else Cut(event=event)
    return fit_lap_model(syn.table("laps", cut, event=event, session="R"),
                         syn.table("intervals", cut, event=event, session="R"), 30, priors)

def test_fit_recovers_known_parameters(syn, truth, priors):
    m = fit_at(syn, "Syn GP 1", priors)
    assert abs(m.deg_lin["MEDIUM"] - truth["deg_lin"]["MEDIUM"]) < 0.01
    assert abs(m.fuel_s_per_lap - truth["fuel_s_per_lap"]) < 0.01
    assert abs(m.base_s["AAA"] - truth["base_s"]["AAA"]) < 0.10

def test_safety_car_and_pit_laps_are_not_clean(syn):
    cut = Cut(event="Syn GP 3")
    c = clean_laps(syn.table("laps", cut, event="Syn GP 3", session="R"),
                   syn.table("intervals", cut, event="Syn GP 3", session="R"), LapFitSettings())
    assert not c.lap.isin([20, 21, 22]).any() and not (c.pit_in | c.pit_out).any()

def test_a_lap_in_traffic_is_not_clean():
    laps = pd.DataFrame({"session": "R", "driver": ["A", "B"], "lap": 5, "track_status": "green", "is_wet": False,
                         "pit_in": False, "pit_out": False, "position": [1, 2], "lap_time_s": 90.0})
    gaps = pd.DataFrame({"driver": ["A", "B"], "lap": 5, "gap_ahead_s": [None, 0.9]})
    assert clean_laps(laps, gaps, LapFitSettings()).driver.tolist() == ["A"]

def test_safety_car_laps_count_less_tyre_and_fuel():
    laps = pd.DataFrame({"session": "R", "driver": "A", "stint": 1, "lap": range(1, 7), "tyre_age": range(6),
                         "track_status": ["green", "green", "sc", "sc", "green", "green"]})
    eq = equivalent_laps(laps, 6, LapFitSettings())
    assert eq.age_eq.tolist() == pytest.approx([0, 1, 2, 2.3, 2.6, 3.6])
    assert eq.fuel_left_eq.tolist() == pytest.approx([5, 4, 3, 2.5, 2.0, 1.0])

def test_few_laps_fall_back_toward_priors(syn, priors):
    m = fit_at(syn, "Syn GP 1", priors, lap=3)
    assert "HARD" in m.priors_dominant and abs(m.deg_lin["HARD"] - priors.deg_lin["HARD"]) <= priors.sd.deg_lin

def test_parameter_draws_follow_the_covariance(syn, priors):
    m = fit_at(syn, "Syn GP 1", priors)
    i = m.param_names.index("deg_lin:MEDIUM")
    k = [d.deg_lin["MEDIUM"] for d in draw_models(m, 2000, np.random.default_rng(0))]
    assert np.std(k) == pytest.approx(np.sqrt(m.cov[i][i]), rel=0.1)

def test_predict_matches_formula():
    m = LapModel(base_s={"A": 90.0}, compound_offset_s={"MEDIUM": 0.0}, deg_lin={"MEDIUM": 0.05},
                 deg_quad={"MEDIUM": 0.0}, fuel_s_per_lap=0.05, sigma_s=0.1, n_laps_used=0, priors_dominant=[])
    assert predict_lap(m, "A", "MEDIUM", 10, 20) == pytest.approx(90.0 + 0.5 + 1.0)
```

- [ ] **Step 2: Run `pytest tests/f1/model/test_laptime.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement** with NumPy only.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): lap-time model with per-parameter priors and AR(1) Student-t residuals`.

### Task 9: Event models and parameters at a cut

**Files:**
- Create: `parc/f1/model/events.py`, `parc/f1/model/params.py`
- Modify: `config/tracks.yaml` (per circuit: `type`, `street` or `permanent`; `pit_entry_m` and `pit_exit_m` along the line; `pit_lane_length_m`; `pit_speed_limit_kph`; each with its source. Static geometry, D11)
- Test: `tests/f1/model/test_params.py`

**Interfaces:**
- Produces:

```python
class SimConfig(BaseModel): ...            # typed mirror of config/sim.yaml; load_config(path) -> SimConfig
class Hazard(BaseModel):                   # one neutralisation state (D04)
    p_start: list[float]                   # start probability per green lap: lap 1, then each bin of neutral_phase_bins
    mean_laps: float
class PassModel(BaseModel):                # logistic pass probability, tuned in Task 13 (D05)
    a: float; b: float; difficulty: dict[str, float]      # by venue type; a missing type counts 0
class PitBypass(BaseModel): t_seg_s: float; out_lap_loss_s: float; source: str
class ModelParams(BaseModel):
    lap: LapModel; lap_draws: list[LapModel] = []
    pit_loss_s: float; pit_loss_vsc_s: float; pit_loss_sc_s: float; pit_loss_source: str
    sc: Hazard; vsc: Hazard; vsc_lap_factor: float; sc_lap_factor: float
    weights: dict[str, dict[str, float]]
    pass_model: PassModel | None = None
    overtake_delta_s: float; min_gap_s: float; sc_gap_s: float
    venue_type: str; total_laps: int; notes: list[str]
def pit_bypass(snap: Snapshot, cut: Cut, track: TrackModel | None) -> PitBypass | None
def estimate_pit_loss(snap: Snapshot, cut: Cut, cfg: SimConfig, bypass: PitBypass | None) -> tuple[float, float, float, str]
def estimate_neutralisations(snap: Snapshot, cut: Cut, cfg: SimConfig) -> tuple[Hazard, Hazard]   # (sc, vsc)
def era_priors(snap: Snapshot, cut: Cut, cfg: SimConfig, regimes) -> tuple[Priors, list[str]]
def build_params(snap: Snapshot, cut: Cut, cfg: SimConfig, regimes, track: TrackModel | None = None) -> ModelParams
```

The maths is `docs/MATHEMATICAL_MODEL.md` 3.3 and 3.4; the decisions are D04 and D05 in `docs/DECISIONS.md`.

- `pit_bypass` (D04): from lap traces visible at the cut (Task 6c), `t_seg_s` is the median time green laps take between `pit_entry_m` and `pit_exit_m`, and `out_lap_loss_s` the median extra time out-laps take from the pit exit to the end of the lap, against green laps over the same stretch. It returns None when the snapshot has no telemetry at this venue before the cut. Its source names the sessions used, which are its cut (D11).
- Pit loss (D04): per stop, `L = pit_lane_s - t_seg_s + out_lap_loss_s`. Sources in order: this race's stops visible at the cut (the median, with at least three); the same venue's earlier races visible at the cut; `pit_lane_length_m` at `pit_speed_limit_kph` plus `pit_stationary_s`; then `pit_loss_default_s`. Without a bypass only the default applies. Under a VSC or an SC the loss is `L - (factor - 1) * t_seg_s` with that state's lap factor (a hypothesis that analysis A5 tests), or `pit_loss_vsc_ratio * L` and `pit_loss_sc_ratio * L` without a bypass. The returned string names the source. The cross-check, in-lap + out-lap − 2 × that driver's median clean lap over this race's stops, goes into `notes` only.
- Neutralisations (D04): SC and VSC are separate states. The phases are lap 1, then the laps up to each fraction in `neutral_phase_bins` of `total_laps`. A period starts on the first lap with its status, and exposure counts green laps only. Per phase, `p_start = (starts + w * rate) / (green_laps + w)` over visible races at this venue, with `w = neutral_prior.laps` and `rate` the same state's pooled start rate in that phase over visible races at venues of the same `type` in `config/tracks.yaml`. With no such races, `rate = neutral_prior.starts / neutral_prior.laps`; a venue with no `type` pools with every visible venue, and a note says so. `mean_laps` is the mean visible period length, else `neutral_mean_laps_default`. Red flags are not modelled: version one refuses those races.
- Priors: medians of fitted coefficients over visible events that `poolable` allows; with fewer than two such events, the config priors with a note saying so.
- `build_params` fits the lap model on the race's laps visible at the cut (practice laps are not clean laps, Task 8), draws `n_param_draws` models with `draw_models` seeded by `seed`, takes the bypass from `pit_bypass(snap, cut, track)`, copies the lap factors, weights and passing values from `cfg`, and collects every note, adding `"priors dominate <entry>"` for each entry of `priors_dominant`.

- [ ] **Step 1: Write the failing tests**

```python
def test_params_do_not_depend_on_the_future(syn, cfg, regimes, tmp_path):
    cut = Cut(event="Syn GP 2", lap=10)
    a = build_params(syn, cut, cfg, regimes)
    scrambled = scramble_after(syn, "Syn GP 2", lap=10, out=tmp_path)     # test helper: rewrites later laps with noise
    b = build_params(scrambled, cut, cfg, regimes)
    assert a.model_dump() == b.model_dump()

def test_pit_loss_is_lane_time_minus_the_bypassed_track(syn, cfg, truth):
    bypass = PitBypass(t_seg_s=truth["t_seg_s"], out_lap_loss_s=truth["out_lap_loss_s"], source="truth")
    green, vsc, sc, source = estimate_pit_loss(syn, Cut(event="Syn GP 1"), cfg, bypass)
    assert abs(green - truth["pit_loss_s"]) < 1.0 and "this race" in source
    assert sc == pytest.approx(green - (cfg.sc_lap_factor - 1) * truth["t_seg_s"])

def test_pit_loss_without_telemetry_is_the_default(syn, cfg):
    green, vsc, sc, source = estimate_pit_loss(syn, Cut(event="Syn GP 1"), cfg, None)
    assert green == cfg.pit_loss_default_s and sc == pytest.approx(cfg.pit_loss_sc_ratio * green) and "default" in source

def test_pit_loss_falls_back_to_default_with_no_history(syn, cfg, truth):
    bypass = PitBypass(t_seg_s=truth["t_seg_s"], out_lap_loss_s=truth["out_lap_loss_s"], source="truth")
    green, _, _, source = estimate_pit_loss(syn, Cut(event="Syn GP 1", lap=1), cfg, bypass)
    assert green == cfg.pit_loss_default_s and "default" in source

def test_safety_car_and_vsc_are_separate_states(syn, cfg):
    sc, vsc = estimate_neutralisations(syn, Cut(event="Syn Wet GP", lap=1), cfg)
    assert sum(sc.p_start) > sum(vsc.p_start)          # Syn GP 3 had a safety car and no VSC

def test_new_era_does_not_inherit_old_era_priors(syn, cfg, regimes):
    _, notes = era_priors(syn, Cut(event="Syn GP 2", lap=5), cfg, regimes)
    assert any("config priors" in n for n in notes)
```

- [ ] **Step 2: Run `pytest tests/f1/model/test_params.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): lane-time pit loss, SC and VSC by race phase, leak-free parameters at a cut`.

---

## Phase 3: Simulator

### Task 10: Race engine

**Files:**
- Create: `parc/f1/sim/types.py`, `parc/f1/sim/state.py`, `parc/f1/sim/engine.py`
- Test: `tests/f1/sim/test_engine.py`

**Interfaces:**
- Produces:

```python
class Stop(BaseModel): lap: int; compound: str          # pits at the end of `lap`
class Strategy(BaseModel): driver: str; stops: list[Stop]
class CarState(BaseModel):
    driver: str; team: str; cum_time_s: float; compound: str; tyre_age: float; compounds_used: list[str]; position: int
    fuel_used_laps: float = 0.0; set_laps: int = 0     # tyre_age and fuel in green-lap equivalents (D03); set_laps physical, every session (D06)
class RaceState(BaseModel): lap: int; cars: list[CarState]     # state at the end of `lap`; lap 0 is the grid
class ScWindow(BaseModel): start_lap: int; end_lap: int; kind: Literal["sc", "vsc"] = "sc"
class SimSettings(BaseModel):
    n_runs: int = 500; seed: int = 0
    sc: Literal["sample", "fixed", "none"] = "sample"; sc_windows: list[ScWindow] = []
    noise: bool = True
    passing: Literal["auto", "fixed", "probability"] = "auto"     # D05
class SimOutput:                                            # plain class holding arrays
    drivers: list[str]; positions: np.ndarray; race_time_s: np.ndarray     # both shaped (n_runs, n_cars)
POINTS = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
def points(position: int) -> int
def state_at(snap: Snapshot, cut: Cut) -> RaceState
def actual_strategy(snap: Snapshot, event: str, driver: str, after_lap: int = 0) -> Strategy
def actual_sc_windows(snap: Snapshot, event: str, after_lap: int = 0) -> list[ScWindow]
def simulate(state: RaceState, strategies: dict[str, Strategy], params: ModelParams, settings: SimSettings) -> SimOutput
```

`state_at` excludes any driver with no lap record at the cut lap. At lap 0 it builds the state from the `grid` table: tyre age 0 and `cum_time_s = 0.25 * (position - 1)`. At later cuts `tyre_age` and `fuel_used_laps` come from `equivalent_laps` (Task 8) and `set_laps` from the physical `tyre_age`. `actual_strategy` and `actual_sc_windows` (SC and VSC windows, each with its kind) read with a hindsight cut and are used only by `ex_post` evaluation and replay.

The engine's algorithm, per lap from `state.lap + 1` to `total_laps`, vectorised across runs (`docs/MATHEMATICAL_MODEL.md` 3.4; D03 to D05):
1. Decide each lap's state, green, VSC or SC: from `sc_windows` when `fixed`; when `sample`, a run with no active period starts an SC with probability `sc.p_start` for this lap's phase, else a VSC with `vsc.p_start`, lasting `max(2, Poisson(sc.mean_laps))` or `max(1, Poisson(vsc.mean_laps))` laps; never when `none`.
2. Lap time for each car: on a green lap, `predict_lap(lap, driver, compound, tyre_age, (total_laps - 1) - fuel_used_laps)` plus, when `noise` is on, an AR(1) residual with Student-t innovations (`sigma_s`, `rho`, `nu`) restarted at each stop. On a VSC lap every car gets `vsc_lap_factor`, and on an SC lap `sc_lap_factor`, times the fastest noise-free green lap time of the field on that lap, with no noise.
3. A car with a stop on this lap adds `pit_loss_s`, `pit_loss_vsc_s` or `pit_loss_sc_s` for the lap's state, then takes the new compound on a new set: tyre age 0 and `set_laps` 0 (version one keeps no set inventory, D06).
4. Add lap times to cumulative times. Then resolve traffic, walking the previous lap's order from the front: a car that would now be less than `min_gap_s` behind, or ahead of, the car that was in front of it gets through only on a green lap, and only if the car in front stopped this lap or the passing rule lets it. With `passing` `probability`, or `auto` when `pass_model` is set, it gets through with probability `1 / (1 + exp(-(a + b * advantage - difficulty[venue_type])))`, where `advantage` is the front car's lap time minus its own. With `fixed`, or `auto` and no `pass_model`, it gets through only if its lap time was faster by at least `overtake_delta_s`. Otherwise its cumulative time is set to the front car's plus `min_gap_s`.
5. On the last lap of a safety car period, close the field: in current order, each car's cumulative time becomes `min(own, car ahead + sc_gap_s)`.
6. For every car that did not stop, tyre age increases by 1 on a green lap and by the `sc` or `vsc` tyre weight on a neutralised lap, and `set_laps` by 1. For every car, `fuel_used_laps` increases by 1 or by the fuel weight.

Final positions rank cumulative times within each run.

- [ ] **Step 1: Write the failing tests** (hand-built `ModelParams` via a `flat_params` helper: one compound offset, no noise)

```python
def test_single_car_time_is_the_hand_sum(flat_params):
    state = grid(["A"], compound="MEDIUM")
    out = simulate(state, {"A": Strategy(driver="A", stops=[])}, flat_params(total_laps=3, base=90, deg=0.1, fuel=0.0),
                   SimSettings(n_runs=1, sc="none", noise=False))
    assert out.race_time_s[0, 0] == pytest.approx(90.0 + 90.1 + 90.2)

def test_stop_adds_pit_loss_and_resets_age(flat_params):
    p = flat_params(total_laps=4, base=90, deg=1.0, fuel=0.0, pit_loss=20)
    out = simulate(grid(["A"], compound="MEDIUM"), {"A": Strategy(driver="A", stops=[Stop(lap=2, compound="HARD")])},
                   p, SimSettings(n_runs=1, sc="none", noise=False))
    assert out.race_time_s[0, 0] == pytest.approx((90 + 91) + 20 + (90 + 91))

def test_faster_car_is_held_without_enough_advantage(flat_params):
    p = flat_params(total_laps=10, base={"A": 90.0, "B": 89.7}, overtake_delta=0.8, min_gap=0.5)
    out = simulate(grid(["A", "B"]), no_stops("A", "B"), p, SimSettings(n_runs=1, sc="none", noise=False))
    assert out.positions[0].tolist() == [1, 2]

def test_much_faster_car_gets_through(flat_params):
    p = flat_params(total_laps=10, base={"A": 90.0, "B": 88.5}, overtake_delta=0.8, min_gap=0.5)
    out = simulate(grid(["A", "B"]), no_stops("A", "B"), p, SimSettings(n_runs=1, sc="none", noise=False))
    assert out.positions[0].tolist() == [2, 1]

def test_safety_car_closes_the_field(flat_params):
    p = flat_params(total_laps=12, base={"A": 90.0, "B": 92.0}, sc_gap=0.4)
    out = simulate(grid(["A", "B"]), no_stops("A", "B"), p,
                   SimSettings(n_runs=1, sc="fixed", sc_windows=[ScWindow(start_lap=10, end_lap=11)], noise=False))
    gap = out.race_time_s[0, 1] - out.race_time_s[0, 0]
    assert gap < 3.0                                   # would be about 24 s without the safety car

def test_replay_of_synthetic_race_matches_the_generator(syn, truth, truth_params):
    state = state_at(syn, Cut(event="Syn GP 1", lap=0))
    strategies = {c.driver: actual_strategy(syn, "Syn GP 1", c.driver) for c in state.cars}
    out = simulate(state, strategies, truth_params, SimSettings(n_runs=1, sc="none", noise=False))
    actual = final_order(syn, "Syn GP 1")
    assert [out.drivers[i] for i in np.argsort(out.positions[0])] == actual

def test_same_seed_same_result(flat_params):
    p = flat_params(total_laps=20, base={"A": 90.0, "B": 90.1})
    s = SimSettings(n_runs=50, seed=7)
    assert np.array_equal(simulate(grid(["A", "B"]), no_stops("A", "B"), p, s).positions,
                          simulate(grid(["A", "B"]), no_stops("A", "B"), p, s).positions)

def test_safety_car_laps_age_tyres_by_their_weight(flat_params):
    p = flat_params(total_laps=4, base=90, deg=1.0, fuel=0.0, sc_lap_factor=1.6)     # SC tyre weight 0.3
    out = simulate(grid(["A"], compound="MEDIUM"), {"A": Strategy(driver="A", stops=[])}, p,
                   SimSettings(n_runs=1, sc="fixed", sc_windows=[ScWindow(start_lap=2, end_lap=3)], noise=False))
    assert out.race_time_s[0, 0] == pytest.approx(90 + 1.6 * 91 + 1.6 * 91.3 + 91.6)

def test_pass_probability_rises_with_pace_advantage(flat_params):
    pm = PassModel(a=-2.0, b=4.0, difficulty={"permanent": 0.0})
    def share(pace_b):
        p = flat_params(total_laps=2, base={"A": 90.0, "B": pace_b}, pass_model=pm, min_gap=0.5)
        out = simulate(grid(["A", "B"]), no_stops("A", "B"), p, SimSettings(n_runs=400, seed=1, sc="none", noise=False))
        return (out.positions[:, 1] == 1).mean()
    assert share(89.0) > share(89.6) > 0.0
```

- [ ] **Step 2: Run `pytest tests/f1/sim/test_engine.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement** as described. Use `numpy.random.default_rng(seed)`.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): lap-level Monte Carlo race engine with traffic, SC and VSC`.

### Task 11: Candidate strategies

**Files:**
- Create: `parc/f1/sim/candidates.py`, `config/special_rules.yaml` (its format and no entries; a person fills it, "After the build", step 6)
- Test: `tests/f1/sim/test_candidates.py`

**Interfaces:**
- Produces:

```python
DRY = ("SOFT", "MEDIUM", "HARD")
class SpecialRule(BaseModel):               # one entry of config/special_rules.yaml (D06)
    event: str; kind: Literal["min_sets", "max_laps_per_set", "mandatory_compound"]
    value: int | list[str]; source: str; date: datetime.date
def special_rules(event: str, path: Path = Path("config/special_rules.yaml")) -> list[SpecialRule]
def legal(car: CarState, strategy: Strategy, from_lap: int, total_laps: int, cfg: SimConfig, stops_done: int,
          rules: list[SpecialRule] = []) -> bool
def isolated_time(car: CarState, strategy: Strategy, params: ModelParams, from_lap: int) -> float
def candidates(car: CarState, params: ModelParams, from_lap: int, cfg: SimConfig, stops_done: int,
               first: Stop | None = None, forbid_stop_on: int | None = None,
               rules: list[SpecialRule] = []) -> list[Strategy]
def isolated_best(car: CarState, params: ModelParams, from_lap: int, cfg: SimConfig, stops_done: int,
                  rules: list[SpecialRule] = []) -> Strategy
```

- `legal`: every stint (including the current one, counted from its real start) is at least `min_stint_laps` except a stint ending at the flag; total stops including `stops_done` do not exceed `max_stops`; across `car.compounds_used` and the strategy at least two dry compounds are used; stop laps are after `from_lap` and before the last lap. Each special rule of the event also holds (D06): for `min_sets`, the race uses at least that many sets, counting `stops_done + 1` plus the strategy's stops; for `max_laps_per_set`, no set runs more laps than that, the current set counted on from `car.set_laps` (every session, SC and VSC laps included) and each new set from 0, since version one keeps no set inventory; for `mandatory_compound`, the race uses at least one of the listed compounds. An event with no entry has no special rule.
- `isolated_time`: deterministic remaining race time for one car with no traffic, no noise and no safety car.
- `candidates`: enumerate every legal strategy with zero up to the remaining number of stops over all stop laps and dry compounds, score each with `isolated_time` using a precomputed stint-cost table (cumulative sums per compound and start lap), and return the best `cfg.top_k`. `first` forces the first stop; `forbid_stop_on` excludes a stop on that lap. Used to build the options for a decision.

- [ ] **Step 1: Write the failing tests**

```python
def test_one_compound_race_is_illegal(car_on_medium, cfg):
    assert not legal(car_on_medium, Strategy(driver="A", stops=[Stop(lap=15, compound="MEDIUM")]), 0, 30, cfg, 0)

def test_short_stint_is_illegal(car_on_medium, cfg):
    assert not legal(car_on_medium, Strategy(driver="A", stops=[Stop(lap=2, compound="HARD")]), 0, 30, cfg, 0)

def test_special_rules_are_applied(car_on_medium, cfg):
    two_stops = Strategy(driver="A", stops=[Stop(lap=10, compound="HARD"), Stop(lap=20, compound="HARD")])
    one_stop = Strategy(driver="A", stops=[Stop(lap=15, compound="HARD")])
    rule = lambda kind, value: [SpecialRule(event="E", kind=kind, value=value, source="test", date=date(2025, 1, 1))]
    assert legal(car_on_medium, two_stops, 0, 30, cfg, 0, rule("min_sets", 3))
    assert not legal(car_on_medium, one_stop, 0, 30, cfg, 0, rule("min_sets", 3))
    assert not legal(car_on_medium, one_stop, 0, 30, cfg, 0, rule("max_laps_per_set", 12))
    assert not legal(car_on_medium, one_stop, 0, 30, cfg, 0, rule("mandatory_compound", ["SOFT"]))

def test_isolated_best_matches_brute_force(truth_params, cfg, truth):
    car = fresh_car("AAA", "MEDIUM")
    best = isolated_best(car, truth_params, 0, cfg, 0)
    assert abs(best.stops[0].lap - truth["planted"]["AAA"]["best_stop_lap"]) <= 1

def test_candidates_are_sorted_and_capped(truth_params, cfg):
    car = fresh_car("AAA", "MEDIUM")
    cs = candidates(car, truth_params, 0, cfg, 0)
    times = [isolated_time(car, s, truth_params, 0) for s in cs]
    assert len(cs) <= cfg.top_k and times == sorted(times)

def test_forced_first_stop_is_respected(truth_params, cfg):
    cs = candidates(fresh_car("AAA", "MEDIUM"), truth_params, 9, cfg, 0, first=Stop(lap=10, compound="HARD"))
    assert all(s.stops[0] == Stop(lap=10, compound="HARD") for s in cs)
```

- [ ] **Step 2: Run `pytest tests/f1/sim/test_candidates.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): legal strategy enumeration with special event rules, and isolated optimum`.

### Task 12: Recommendations and decision reviews

**Files:**
- Create: `parc/f1/sim/evaluate.py`
- Test: `tests/f1/sim/test_evaluate.py`

**Interfaces:**
- Produces:

```python
Mode = Literal["ex_ante", "ex_post"]
Verdict = Literal["good_call", "mistake", "unlucky", "lucky", "too_close"]
class StrategyValue(BaseModel):
    label: str; strategy: Strategy; mode: Mode
    exp_points: float; exp_position: float; p_points: float; position_hist: list[float]
class DecisionReview(BaseModel):
    event: str; driver: str; cut_lap: int; actual_label: str
    ex_ante: list[StrategyValue]; ex_post: list[StrategyValue]
    regret_points: dict[Mode, list[float]]; regret_positions: dict[Mode, list[float]]   # one per parameter draw
    p_poor: dict[Mode, float]; verdict: Verdict; verdict_by_threshold: dict[float, Verdict]; notes: list[str]
def label(first: Stop | None, cut_lap: int) -> str            # "pit L18 for HARD" or "stay out past L18"
def evaluate(state: RaceState, driver: str, options: list[Strategy], rivals: dict[str, Strategy],
             params: ModelParams, settings: SimSettings, mode: Mode) -> list[StrategyValue]
def action_values(snap: Snapshot, cut: Cut, driver: str, mode: Mode, cfg: SimConfig, regimes) -> list[StrategyValue]
def recommend(snap: Snapshot, cut: Cut, driver: str, cfg: SimConfig, regimes) -> list[StrategyValue]
def classify(regret_points: dict[Mode, list[float]], regret_positions: dict[Mode, list[float]], cfg: SimConfig,
             thr_points: float | None = None) -> Verdict
def decision_points(snap: Snapshot, event: str, driver: str) -> list[int]
def review_decision(snap: Snapshot, event: str, driver: str, cut_lap: int, cfg: SimConfig, regimes) -> DecisionReview
def review_race(snap: Snapshot, event: str, driver: str, cfg: SimConfig, regimes) -> list[DecisionReview]
```

How the pieces fit:
- **Actions at a cut lap L:** "pit on L+1 for compound c" for each dry compound that keeps the race legal, and "stay out past L+1". For each action take the `cfg.continuations` best candidates consistent with it (`first=` or `forbid_stop_on=`). In a review, the action the team actually took is always included, even when the minimum-stint rule would have excluded it from the candidates.
- **`action_values`** simulates every continuation of every action for each parameter draw in `params.lap_draws` (D07), with common random numbers: the same seeds for every action within a draw. Values average over draws and runs. It keeps, per action, the continuation with the highest expected points (ties broken by lower expected position). One `StrategyValue` per action. Legality uses `special_rules(event)` (D06).
  - `ex_ante`: parameters from `build_params` at the cut; rivals follow `isolated_best` from their own state; safety cars are sampled.
  - `ex_post`: parameters from a hindsight cut on the same event; rivals follow `actual_strategy`; safety car windows are the real ones after L.
- **`recommend`** is `action_values(..., "ex_ante")` sorted best first.
- **Regret** in a mode is the best action's value minus the actual action's value: points regret uses expected points, positions regret uses expected position (actual minus best). Both are at least zero. For `classify`, regret is also computed within each draw, against that draw's best action; a tool reports the mean over draws.
- **`classify`** (D07): in each mode, P(poor) is the share of draws whose points regret is at least the threshold (`regret_thr_points` unless `thr_points` is given) or whose positions regret is at least `regret_thr_positions`. A mode is poor when P(poor) ≥ `p_poor` and sound when P(poor) ≤ 1 − `p_poor`. Sound at the time and fine in hindsight is `good_call`; poor and costly is `mistake`; sound but costly is `unlucky`; poor but fine is `lucky`; if either mode is neither, `too_close`. `verdict_by_threshold` repeats this at each of `regret_thr_report_points`.
- **`decision_points`:** the lap before each of the driver's stops, plus the first lap of each safety car period during which the driver did not stop.
- Every `StrategyValue` becomes `MODELLED` figures with `SIM_CAVEAT` when a tool reports it (Task 15).

- [ ] **Step 1: Write the failing tests**

```python
def test_classify_covers_all_five_verdicts(cfg):
    zero, big, mixed = [0.0] * 10, [3.0] * 10, [0.0] * 5 + [3.0] * 5
    z = {"ex_ante": zero, "ex_post": zero}
    assert classify(z, z, cfg) == "good_call"
    assert classify({"ex_ante": big, "ex_post": big}, z, cfg) == "mistake"
    assert classify({"ex_ante": zero, "ex_post": big}, z, cfg) == "unlucky"
    assert classify({"ex_ante": big, "ex_post": zero}, z, cfg) == "lucky"
    assert classify({"ex_ante": mixed, "ex_post": zero}, z, cfg) == "too_close"

def test_positions_regret_alone_can_make_a_decision_poor(cfg):
    z = {"ex_ante": [0.0] * 10, "ex_post": [0.0] * 10}
    assert classify(z, {"ex_ante": [2.0] * 10, "ex_post": [2.0] * 10}, cfg) == "mistake"

def test_planted_early_stop_is_a_mistake(syn, cfg, regimes):
    r = review_decision(syn, "Syn GP 2", "BBB", 3, cfg, regimes)
    assert r.verdict == "mistake" and r.actual_label == "pit L4 for HARD"

def test_planted_optimal_stop_is_a_good_call(syn, cfg, regimes, truth):
    cut = truth["planted"]["AAA"]["stop_lap"] - 1
    assert review_decision(syn, "Syn GP 2", "AAA", cut, cfg, regimes).verdict == "good_call"

def test_recommendation_ignores_the_future(syn, cfg, regimes, tmp_path):
    cut = Cut(event="Syn GP 2", lap=10)
    a = recommend(syn, cut, "AAA", cfg, regimes)
    b = recommend(scramble_after(syn, "Syn GP 2", lap=10, out=tmp_path), cut, "AAA", cfg, regimes)
    assert [v.model_dump() for v in a] == [v.model_dump() for v in b]

def test_decision_points_include_each_stop(syn, truth):
    assert truth["planted"]["BBB"]["stop_lap"] - 1 in decision_points(syn, "Syn GP 2", "BBB")

def test_values_carry_their_mode(syn, cfg, regimes):
    assert {v.mode for v in recommend(syn, Cut(event="Syn GP 2", lap=10), "AAA", cfg, regimes)} == {"ex_ante"}
```

- [ ] **Step 2: Run `pytest tests/f1/sim/test_evaluate.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): ex-ante recommendations and five-way decision reviews`.

### Task 13: Measured accuracy and tuning

**Files:**
- Create: `parc/f1/validate.py`, `evals/METRICS.md`
- Modify: `parc/cli.py` (add `validate` and `tune`)
- Test: `tests/f1/test_validate.py`

**Interfaces:**
- Produces:

```python
class ReplayReport(BaseModel): event: str; n_cars: int; time_mae_s: float; position_mae: float; spearman: float
def replay(snap: Snapshot, event: str, cfg: SimConfig, regimes) -> ReplayReport
def holdout_mae(snap: Snapshot, event: str, cut_lap: int, cfg: SimConfig, regimes) -> float
class DecisionScore(BaseModel):
    event: str; driver: str; cut_lap: int; stop_lap_regret_s: float; stint_error_s: float; stint_crps_s: float
def crps(samples: np.ndarray, y: float) -> float
def decision_scores(snap: Snapshot, event: str, cfg: SimConfig, regimes) -> list[DecisionScore]
def coverage(snap: Snapshot, event: str, cfg: SimConfig, regimes, level: float = 0.9) -> dict[str, float]
def supported(snap: Snapshot, event: str) -> tuple[bool, str]
def validate_years(snap: Snapshot, years: list[int], cfg: SimConfig, regimes) -> pd.DataFrame
def tune(snap: Snapshot, years: list[int], cfg: SimConfig, regimes, grid: dict[str, list[float]]) -> dict[str, float]
```

- `replay`: hindsight parameters, every driver's actual strategy, real safety car windows, 200 runs; compare mean simulated race time and position with the real result for classified finishers.
- `holdout_mae`: parameters built at the cut; mean absolute error between predicted and real clean lap times after the cut, each driver on their real compound and tyre age.
- `decision_scores` (D08): at each decision point of each driver (Task 12), with parameters built at the cut. `stop_lap_regret_s` is the hindsight isolated race time of the recommended strategy minus that of the hindsight-best one. `stint_error_s` and `stint_crps_s` are the error and CRPS of the predicted time over the rest of the real stint, from `lap_draws` and the residual model, against the real time.
- `crps`: the sample form, mean |X − y| − ½ mean |X − X′| over all pairs, a sample with itself included.
- `coverage`: the share of held-out clean laps after each decision point, and of classified finishing positions in `replay`, inside nominal `level` predictive intervals.
- `validate_years` reports, in this order: stop-lap regret, rest-of-stint error and CRPS, coverage, replay, then lap MAE.
- The project's own metrics of simulation against reality are added here as they are defined. Each is written into `evals/METRICS.md` with its definition and fixed on `tune_years` before it is computed on a validate or test year (D08).
- `supported`: false when any race lap is wet or red-flagged, with a reason naming the first such lap, for example `"wet running from lap 5"`.
- `tune`: grid search minimising mean `position_mae` from `replay`, over `overtake_delta_s` and `min_gap_s` for the fixed rule and over the pass model's `a`, `b` and `difficulty` by venue type (D05). Raises `ValueError` if any year is in `cfg.test_years` or `cfg.validate_years`.
- CLI: `python -m parc.cli validate --years 2025` writes `evals/results/validation_<years>.json`; `python -m parc.cli tune` uses `cfg.tune_years` and rewrites those values, `pass_model` included, in `config/sim.yaml`.

- [ ] **Step 1: Write the failing tests**

```python
def test_replay_of_synthetic_race_is_accurate(syn, cfg, regimes):
    r = replay(syn, "Syn GP 1", cfg, regimes)
    assert r.position_mae <= 0.5 and r.time_mae_s < 3.0 and r.spearman > 0.9

def test_holdout_error_is_near_the_noise_level(syn, cfg, regimes):
    assert holdout_mae(syn, "Syn GP 1", 12, cfg, regimes) < 0.4

def test_wet_race_is_unsupported(syn):
    ok, why = supported(syn, "Syn Wet GP")
    assert not ok and "wet" in why

def test_crps_of_a_point_forecast_is_its_error():
    assert crps(np.array([2.0]), 5.0) == pytest.approx(3.0) and crps(np.array([0.0, 2.0]), 1.0) == pytest.approx(0.5)

def test_intervals_cover_the_synthetic_race(syn, cfg, regimes):
    assert 0.8 <= coverage(syn, "Syn GP 1", cfg, regimes)["lap_time"] <= 0.97

def test_tuning_refuses_the_test_year(syn, cfg, regimes):
    with pytest.raises(ValueError):
        tune(syn, [2026], cfg, regimes, {"overtake_delta_s": [0.8], "min_gap_s": [0.5]})
```

- [ ] **Step 2: Run `pytest tests/f1/test_validate.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): decision scores, coverage, replay and holdout accuracy, era-safe tuning`.

---

## Phase 4: Team

### Task 14: Model client

**Files:**
- Create: `parc/core/llm.py`
- Test: `tests/core/test_llm.py`

**Interfaces:**
- Produces:

```python
class LLMError(Exception): ...
class BudgetExceeded(LLMError): ...
class LLM(Protocol):
    def complete(self, messages: list[dict], schema: type[T], run_id: str, agent: str) -> T: ...
class HttpLLM:
    def __init__(self, base_url: str, model: str, audit_path: Path, budget_tokens: int = 30000,
                 transport: httpx.BaseTransport | None = None): ...
    def usage(self, run_id: str) -> dict        # tokens, calls, latency_ms
class ScriptedLLM:
    def __init__(self, responder: Callable[[str, type[BaseModel], list[dict]], BaseModel]): ...   # (agent, schema, messages)
def verify_audit(path: Path) -> bool
```

- `HttpLLM` posts to `/chat/completions` with `response_format: {"type": "json_schema", "json_schema": {"name": ..., "schema": ...}}`, temperature 0, and the schema repeated in the system message. It validates the reply with pydantic, retries once on invalid output, then raises `LLMError`. Before each call it raises `BudgetExceeded` if the run has already used `budget_tokens` or more.
- Audit log: one JSON line per call (`run_id, agent, model, prompt_sha256, tokens, latency_ms, prev_hash, hash`), appended under an exclusive file lock. The prompt text is not stored.
- `config/models.yaml` holds named profiles (`base_url`, `model`). The values are placeholders for a person to set.

- [ ] **Step 1: Write the failing tests** (`httpx.MockTransport`)

```python
class Out(BaseModel): answer: str

def test_invalid_json_is_retried_once_then_fails(tmp_path):
    t = CountingTransport(reply="not json")
    with pytest.raises(LLMError):
        HttpLLM("http://m", "x", tmp_path / "a.jsonl", transport=t).complete(MSGS, Out, "r", "engineer")
    assert t.calls == 2

def test_budget_is_checked_before_the_call(tmp_path):
    t = CountingTransport(reply='{"answer": "x"}', tokens=20000)
    llm = HttpLLM("http://m", "x", tmp_path / "a.jsonl", budget_tokens=30000, transport=t)
    llm.complete(MSGS, Out, "r", "a"); llm.complete(MSGS, Out, "r", "a")
    with pytest.raises(BudgetExceeded): llm.complete(MSGS, Out, "r", "a")

def test_audit_chain_detects_an_edit(tmp_path):
    p = tmp_path / "a.jsonl"
    llm = HttpLLM("http://m", "x", p, transport=CountingTransport(reply='{"answer": "x"}'))
    llm.complete(MSGS, Out, "r", "engineer"); llm.complete(MSGS, Out, "r", "strategist")
    assert verify_audit(p)
    p.write_text(p.read_text().replace("engineer", "principal")); assert not verify_audit(p)

def test_scripted_llm_returns_what_the_responder_gives():
    assert ScriptedLLM(lambda agent, schema, msgs: Out(answer=agent)).complete(MSGS, Out, "r", "engineer").answer == "engineer"
```

- [ ] **Step 2: Run `pytest tests/core/test_llm.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(core): model client with budget, audit chain and scripted double`.

### Task 15: Tools for each role

**Files:**
- Create: `parc/f1/tools/engineer.py`, `parc/f1/tools/strategist.py`, `parc/f1/tools/prediction.py`, `parc/f1/tools/__init__.py`
- Test: `tests/f1/tools/test_tools.py`

**Interfaces:**
- Consumes: `Snapshot`, `SimConfig`, `build_params`, `state_at`, `recommend`, `review_decision`, `review_race`, `holdout_mae`, `replay`, `estimate_pit_loss`, `estimate_sc`.
- Produces `build_tools(snap: Snapshot, cfg: SimConfig, regimes) -> dict[str, dict[str, Tool]]`, keyed by role then tool name. Every tool's argument model has `driver: str` unless noted. Figure ids are short and local (`best_lap`, `exp_points.0`); the team runner prefixes them.

| Role | Tool | Figures | Provenance |
|---|---|---|---|
| engineer | `pace_summary` | best clean lap, median clean lap, median gap to teammate | MEASURED |
| engineer | `tyre_state` | tyre age, stops made (MEASURED); fitted wear rate for the current compound (MODELLED). `data`: stint history | mixed |
| engineer | `track_position` | position, gap ahead, gap behind | MEASURED |
| engineer | `pit_rejoin` | position after a stop now, gap to the car that would be ahead | MODELLED |
| strategist | `strategy_options` | per option: expected points, expected position, chance of points. `data`: options with stints and position histograms | MODELLED |
| strategist | `review` (args `driver`, `lap`) | regret in points and positions for both modes; `data`: the verdict, both option lists | MODELLED |
| strategist | `race_review` | per decision point: verdict and points regret | MODELLED |
| prediction | `event_risk` (no args) | safety car chance per lap (INFERRED, caveat: from past races at this venue), pit loss (INFERRED, caveat names the source), laps with rain so far (MEASURED) | mixed |
| prediction | `model_trust` (no args) | lap-time error on this race so far, measured by fitting at an earlier lap and predicting up to the cut (MEASURED); mean position error replaying earlier visible races (MEASURED) | MEASURED |
| prediction | `sensitivity` | `data`: for each scenario, the top option and whether it changed | MODELLED |

- `data` keys the team runner and the front end rely on: `strategy_options` gives `labels` (best first), `options` (label, stops, expected points, expected position, chance of points, position histogram), `current_compound`, `cut_lap` and `total_laps`; `review` gives `verdict`, `actual_label`, `ex_ante`, `ex_post`, `regret_points` and `regret_positions` (means over draws), `p_poor` and `verdict_by_threshold`; `race_review` gives `decisions` (a list of the same); `sensitivity` gives `scenarios` (name, top option, `changed`).
- `sensitivity` scenarios: tyre wear coefficients multiplied by 1.25 and by 0.75; pit loss plus and minus 2 seconds; safety car `none`; a safety car fixed on the next two laps. It reruns `action_values` with modified parameters and reports the scenarios whose top option differs.
- `model_trust` at cut lap L fits at lap `max(3, L // 2)` and scores laps up to L. With fewer than 6 laps it returns a note instead.
- Every strategic figure label ends with its mode, for example `expected points, pit L18 for HARD (ex_ante)`.
- A driver absent from `state_at` gives no figures and the note `"<driver> was not on track at lap <n>."`

- [ ] **Step 1: Write the failing tests**

```python
def test_every_role_has_its_tools(syn, cfg, regimes):
    tools = build_tools(syn, cfg, regimes)
    assert set(tools) == {"engineer", "strategist", "prediction"}
    assert set(tools["prediction"]) == {"event_risk", "model_trust", "sensitivity"}

def test_strategy_options_are_modelled_with_mode_in_label(syn, cfg, regimes):
    t = build_tools(syn, cfg, regimes)["strategist"]["strategy_options"]
    r = call_tool(t, ToolCall(name="strategy_options", args={"driver": "AAA"}), Cut(event="Syn GP 2", lap=10))
    assert r.figures and all(f.provenance is Provenance.MODELLED and f.caveat == SIM_CAVEAT for f in r.figures)
    assert all("(ex_ante)" in f.label for f in r.figures) and r.data_provenance is Provenance.MODELLED

def test_track_position_is_measured(syn, cfg, regimes):
    t = build_tools(syn, cfg, regimes)["engineer"]["track_position"]
    r = call_tool(t, ToolCall(name="track_position", args={"driver": "AAA"}), Cut(event="Syn GP 2", lap=10))
    assert {f.provenance for f in r.figures} == {Provenance.MEASURED}

def test_absent_driver_gives_a_note(syn, cfg, regimes):
    t = build_tools(syn, cfg, regimes)["engineer"]["tyre_state"]
    r = call_tool(t, ToolCall(name="tyre_state", args={"driver": "ZZZ"}), Cut(event="Syn GP 2", lap=10))
    assert r.figures == [] and "not on track" in r.notes[0]

def test_sensitivity_reports_each_scenario(syn, cfg, regimes):
    t = build_tools(syn, cfg, regimes)["prediction"]["sensitivity"]
    r = call_tool(t, ToolCall(name="sensitivity", args={"driver": "AAA"}), Cut(event="Syn GP 2", lap=10))
    assert len(r.data["scenarios"]) == 6 and all("changed" in s for s in r.data["scenarios"])
```

- [ ] **Step 2: Run `pytest tests/f1/tools -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.** Cache `build_params` and `action_values` per `(cut, driver, mode)` inside `build_tools` so one brief does not repeat simulations.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): engineer, strategist and prediction tools`.

### Task 16: Playbook runner

**Files:**
- Create: `parc/core/team.py`
- Test: `tests/core/test_team.py` (toy agents and tools defined in the test)

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class AgentSpec: role: str; title: str; system_prompt: str; tools: dict[str, Tool]
@dataclass(frozen=True)
class Step: role: str; calls: list[ToolCall]; allow_extra: bool = True
@dataclass(frozen=True)
class Playbook: name: str; steps: list[Step]; lead: str
class ExtraCalls(BaseModel): calls: list[ToolCall] = []        # truncated to 2
class FindingDraft(BaseModel): prose: str
class AgentStep(BaseModel): role: str; title: str; tool_calls: list[ToolCall]; figure_ids: list[str]; finding: str; templated: bool; notes: list[str]
class Recommendation(BaseModel): choice: str; rationale: str; confidence: Literal["low", "medium", "high"]; flips: list[str]
class TeamRun(BaseModel):
    steps: list[AgentStep]; figures: list[Figure]; data: dict[str, dict]     # data keyed by "<role>.<tool>"
    recommendation: Recommendation | None; status: Literal["ok", "degraded"]; notes: list[str]
def run_playbook(playbook: Playbook, agents: dict[str, AgentSpec], question: str, cut: Cut, llm: LLM, run_id: str, *,
                 options: Callable[[TeamRun], list[str]], vocabulary: list[str], max_confidence: Callable[[TeamRun], str]) -> TeamRun
```

The flow:
1. For each step in order: run its default calls with `call_tool`. If `allow_extra`, ask the agent for `ExtraCalls` limited to its own tool names; unknown names are dropped with a note; an `LLMError` here is ignored.
2. Prefix every figure id with `"<role>.<n>."` where `n` counts that role's tool calls across the run.
3. Ask the agent for a `FindingDraft` given the question, its figures (id, label, value, unit, provenance, caveat), its notes and the earlier findings. Check with `find_unsourced_numbers` (allowed text: question, figure labels, notes; vocabulary as passed). One regeneration on failure; then the finding is `template_answer` of its figures and `templated` is true.
4. After the last step, ask the lead for a `Recommendation`. `options(run)` returns the valid choice labels, best first. A choice outside them is replaced by the first, with a note. When there are no options (the `general` playbook), the choice is the empty string and is not checked. Confidence above `max_confidence(run)` is lowered to it. The rationale and each flip are guard-checked like findings; a failing rationale is replaced by `"Top-ranked option by expected points."` and failing flips are dropped.
5. Any `LLMError` or `BudgetExceeded` during findings or recommendation sets status `degraded`; tool results are kept, missing findings are templated, and the recommendation is the first option with confidence `low`.

- [ ] **Step 1: Write the failing tests**

```python
def test_figures_are_prefixed_and_unique(toy):
    run = run_playbook(toy.playbook_calling_same_tool_twice, toy.agents, "q", CUT, toy.good_llm, "r", **toy.kw)
    ids = [f.id for f in run.figures]
    assert len(ids) == len(set(ids)) and ids[0].startswith("engineer.0.")

def test_invented_number_in_finding_is_templated(toy):
    run = run_playbook(toy.playbook, toy.agents, "q", CUT, toy.llm_writing("We lose 0.7 s."), "r", **toy.kw)
    assert run.steps[0].templated and "0.7" not in run.steps[0].finding

def test_agent_cannot_call_another_agents_tool(toy):
    run = run_playbook(toy.playbook, toy.agents, "q", CUT, toy.llm_requesting_extra("strategy_options"), "r", **toy.kw)
    assert all(c.name != "strategy_options" for c in run.steps[0].tool_calls)

def test_choice_outside_options_falls_back_to_top(toy):
    run = run_playbook(toy.playbook, toy.agents, "q", CUT, toy.llm_choosing("made up"), "r", **toy.kw)
    assert run.recommendation.choice == toy.kw["options"](run)[0]

def test_confidence_is_capped(toy):
    kw = {**toy.kw, "max_confidence": lambda run: "medium"}
    run = run_playbook(toy.playbook, toy.agents, "q", CUT, toy.llm_confident("high"), "r", **kw)
    assert run.recommendation.confidence == "medium"

def test_model_failure_still_returns_figures_and_top_option(toy):
    run = run_playbook(toy.playbook, toy.agents, "q", CUT, toy.failing_llm, "r", **toy.kw)
    assert run.status == "degraded" and run.figures and run.recommendation.confidence == "low"

def test_later_agent_sees_earlier_finding(toy):
    seen = []
    run_playbook(toy.playbook, toy.agents, "q", CUT, toy.recording_llm(seen), "r", **toy.kw)
    assert any("engineer finding text" in str(m) for m in seen[-1])
```

- [ ] **Step 2: Run `pytest tests/core/test_team.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement** as one function with private helpers. No agent framework.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(core): playbook runner for agents that own tools`.

### Task 17: The F1 team and briefs

**Files:**
- Create: `parc/f1/team.py`
- Test: `tests/f1/test_team.py`

**Interfaces:**
- Consumes: `run_playbook`, `build_tools`, `supported`, `Snapshot.catalog`.
- Produces:

```python
DecisionType = Literal["pit_strategy", "decision_review", "race_review", "general"]
class Query(BaseModel): decision: DecisionType; event: str; driver: str; lap: int | None
class Brief(BaseModel):
    run_id: str; question: str; query: Query | None; snapshot_id: str
    status: Literal["ok", "degraded", "needs_clarification", "unsupported"]
    answer: str                               # rendered recommendation rationale, or the clarification or reason
    team: TeamRun | None; missing: list[str]
def roster(tools: dict[str, dict[str, Tool]]) -> dict[str, AgentSpec]
PLAYBOOKS: dict[str, Playbook]
def resolve(question: str, catalog: pd.DataFrame, drivers: dict[str, list[str]], hint: Query | None) -> tuple[Query | None, list[str]]
def ask(question: str, snap: Snapshot, llm: LLM, cfg: SimConfig, regimes, hint: Query | None = None) -> Brief
```

- Roster and playbooks follow `docs/AGENTS.md` exactly: roles `principal`, `engineer`, `prediction`, `strategist`; the four playbooks and their default calls; `principal` has no tools and is the lead. System prompts state the role, the rules common to every agent, and that tool figures are referenced only by placeholder.
- `resolve` is rule-based. Event: case-insensitive match of an event or venue name from the catalog, optionally with a year; the latest matching event if no year. Driver: a three-letter code in capitals only, or a surname case-insensitively, checked against that event's drivers. Lap: `lap <n>` or `L<n>`. Decision type: words such as "mistake", "should have", "was it right" give `decision_review`; "review the race" gives `race_review`; "pit", "stop", "strategy", "tyre" give `pit_strategy`; otherwise `general`. Fields from `hint` win. Returns the missing fields when something required is absent: event and driver always; lap for `decision_review`; a lap beyond the race is reported as missing.
- `ask`: resolve; if anything is missing return `needs_clarification` with no simulation. If `supported` is false return `unsupported` with the reason. The cut is `Cut(event, "R", lap)`; for `pit_strategy` with no lap, the cut is the last lap before the driver's first stop. `options` returns the labels from the strategist's data. `max_confidence` is `medium` if any note mentions priors or the sensitivity data shows a change, else `high`. `vocabulary` is the session codes, the option labels and `L<n>` for every lap. `answer` is the recommendation rationale rendered with figures.

- [ ] **Step 1: Write the failing tests**

```python
def test_strategy_question_end_to_end(syn, cfg, regimes, scripted_team_llm):
    b = ask("What should AAA do at lap 10 of Syn GP 2?", syn, scripted_team_llm, cfg, regimes)
    assert b.status == "ok" and b.query.decision == "pit_strategy"
    assert [s.role for s in b.team.steps] == ["engineer", "prediction", "strategist", "prediction"]
    assert b.team.recommendation.choice in b.team.data["strategist.strategy_options"]["labels"]

def test_review_question_gives_a_verdict(syn, cfg, regimes, scripted_team_llm):
    b = ask("Was BBB pitting on lap 4 of Syn GP 2 a mistake?", syn, scripted_team_llm, cfg, regimes)
    assert b.query.decision == "decision_review" and b.query.lap == 4
    assert b.team.data["strategist.review"]["verdict"] == "mistake"

def test_wet_race_is_unsupported_and_runs_nothing(syn, cfg, regimes):
    llm = CountingLLM()
    b = ask("What should AAA do at lap 10 of Syn Wet GP?", syn, llm, cfg, regimes)
    assert b.status == "unsupported" and "lap 5" in b.answer and llm.calls == 0

def test_missing_driver_asks_for_it(syn, cfg, regimes):
    b = ask("What should we do at lap 10 of Syn GP 2?", syn, CountingLLM(), cfg, regimes)
    assert b.status == "needs_clarification" and b.missing == ["driver"]

def test_lowercase_word_is_not_a_driver_code(syn):
    q, missing = resolve("why had the car stopped in Syn GP 2", syn.catalog(), {"Syn GP 2": ["HAD", "AAA"]}, None)
    assert "driver" in missing

def test_lap_beyond_the_race_is_reported(syn, cfg, regimes):
    b = ask("What should AAA do at lap 99 of Syn GP 2?", syn, CountingLLM(), cfg, regimes)
    assert b.status == "needs_clarification" and "lap" in b.missing

def test_early_cut_caps_confidence(syn, cfg, regimes, overconfident_team_llm):
    b = ask("What should AAA do at lap 3 of Syn GP 2?", syn, overconfident_team_llm, cfg, regimes)
    assert b.team.recommendation.confidence in {"low", "medium"}
```

A review question about "lap N" means the stop made on lap N, so its cut lap is `N - 1`.

- [ ] **Step 2: Run `pytest tests/f1/test_team.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(f1): team roster, playbooks, query resolution and briefs`.

### Task 18: Final-caller decisions and the API

**Files:**
- Create: `parc/core/decisions.py`, `parc/api/app.py`
- Test: `tests/api/test_api.py`

**Interfaces:**
- Produces:
  - `DecisionStore(path: Path)` with `save(brief: Brief)`, `get(run_id: str) -> Brief`, `decide(run_id: str, user: str, choice: str | None) -> dict` (`choice` None means reject all; a choice not among the brief's options raises `ValueError`), appending to `logs/decisions.jsonl`.
  - `create_app(snap: Snapshot, llm: LLM, cfg: SimConfig, regimes, store: DecisionStore) -> FastAPI`
  - `GET /events` returns catalog rows for race sessions with `supported` and its reason.
  - `GET /events/{event}/drivers`
  - `GET /events/{event}/scene?lap=<n>` returns `{outline: [[x, y, z], ...], cars: [{driver, team, x, y, z, position, compound, tyre_age}], total_laps, status}`, read with `Cut(event, "R", lap)`.
  - `POST /ask {question, event?, driver?, lap?, decision?}` returns a `Brief` and saves it. The optional fields form the hint.
  - `GET /briefs/{run_id}` and `POST /briefs/{run_id}/decision {user, choice}`.
  - A Postgres implementation of `DecisionStore` with the same methods arrives with the platform track (`docs/LLD.md` §12); this file store stays the test double.
  - The other endpoints of `docs/LLD.md` §11 (tracks, laps, correlate, calibrate, energy, jobs, replay, health) are added by the phases that need them, and the brief event stream `GET /briefs/{run_id}/events` with the job service, without changing the endpoints above.

- [ ] **Step 1: Write the failing tests**

```python
def test_ask_returns_a_brief_with_tagged_figures(api):
    b = api.post("/ask", json={"question": "What should AAA do at lap 10 of Syn GP 2?"}).json()
    assert b["status"] == "ok" and all(f["provenance"] in {"MEASURED", "INFERRED", "MODELLED"} for f in b["team"]["figures"])

def test_scene_never_shows_a_later_lap(api):
    s = api.get("/events/Syn GP 2/scene", params={"lap": 10}).json()
    assert len(s["outline"]) > 10 and len(s["cars"]) == 6 and s["status"] == "green"

def test_decision_must_be_one_of_the_options(api):
    b = api.post("/ask", json={"question": "What should AAA do at lap 10 of Syn GP 2?"}).json()
    assert api.post(f"/briefs/{b['run_id']}/decision", json={"user": "tp", "choice": "invented"}).status_code == 422

def test_decision_is_recorded(api):
    b = api.post("/ask", json={"question": "What should AAA do at lap 10 of Syn GP 2?"}).json()
    choice = b["team"]["recommendation"]["choice"]
    assert api.post(f"/briefs/{b['run_id']}/decision", json={"user": "tp", "choice": choice}).json()["choice"] == choice

def test_events_report_unsupported_races(api):
    wet = next(e for e in api.get("/events").json() if e["event"] == "Syn Wet GP")
    assert wet["supported"] is False
```

- [ ] **Step 2: Run `pytest tests/api -v`.** Expected: FAIL.
- [ ] **Step 3: Implement.** Enable CORS for the dev front-end origin only.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): briefs, scenes and recorded decisions`.

---

## Phase 5: Front end

Layout for all three tasks: one page. Left, the chat and the team's working. Right, a tabbed panel: Track (3D), Options, Review. A header with event, driver and lap selectors that fill the hint fields. The landing state shows the 3D car turning slowly over the selectors.

### Task 19: App shell, chat and the team's working

**Files:**
- Create: `web/package.json`, `web/vite.config.ts`, `web/src/main.tsx`, `web/src/App.tsx`, `web/src/api.ts`, `web/src/types.ts`, `web/src/components/Chat.tsx`, `web/src/components/TeamTrace.tsx`, `web/src/components/FigureTable.tsx`, `web/src/components/DecisionBar.tsx`, `web/src/lib/format.ts`
- Test: `web/src/lib/format.test.ts`, `web/src/components/TeamTrace.test.tsx`

**Interfaces:**
- Produces:
  - `types.ts` mirrors `Brief`, `TeamRun`, `AgentStep`, `Figure`, `Recommendation` and the scene response exactly as the API returns them.
  - `api.ts`: `getEvents()`, `getDrivers(event)`, `getScene(event, lap)`, `ask(body)`, `decide(runId, user, choice)`.
  - `format.ts`: `provenanceTag(p: Provenance): "M" | "I" | "S"` and `provenanceName(p): "measured" | "inferred" | "modelled"`.
  - `TeamTrace` renders one card per `AgentStep` in order, with the role title, the finding, a "template" marker when `templated`, and the step's figures in a `FigureTable` whose provenance column shows the full word and whose rows show the caveat on hover or tap.
  - `DecisionBar` shows the recommended option, the confidence, the flips, one button per option and "Reject all"; it calls `decide`.
  - `Chat` shows status-specific messages: the clarification question for `needs_clarification`, the reason for `unsupported`, a visible "model unavailable, showing simulator ranking" line for `degraded`.

- [ ] **Step 1: Write the failing tests**

```ts
test("provenance tags", () => {
  expect(provenanceTag("MODELLED")).toBe("S");
  expect(provenanceName("INFERRED")).toBe("inferred");
});

test("team trace shows agents in order with templated marker", () => {
  render(<TeamTrace steps={[step("engineer", "Race Engineer", false), step("strategist", "Strategist", true)]} figures={[]} />);
  const titles = screen.getAllByRole("heading").map((h) => h.textContent);
  expect(titles).toEqual(["Race Engineer", "Strategist"]);
  expect(screen.getByText(/template/i)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run `npm --prefix web test`.** Expected: FAIL.
- [ ] **Step 3: Implement.** Restrained styling: neutral background, one accent colour, system font stack, no gradients.
- [ ] **Step 4: Run `npm --prefix web test && npm --prefix web run build`.** Expected: PASS and a clean build.
- [ ] **Step 5: Commit** `feat(web): shell, chat, team trace and decision bar`.

### Task 20: Charts

**Files:**
- Create: `web/src/components/StrategyTimeline.tsx`, `web/src/components/OutcomeChart.tsx`, `web/src/components/VerdictQuadrant.tsx`, `web/src/components/SensitivityTable.tsx`, `web/src/lib/strategy.ts`
- Test: `web/src/lib/strategy.test.ts`

**Interfaces:**
- Consumes the `data` payloads from `strategist.strategy_options`, `strategist.review`, `strategist.race_review` and `prediction.sensitivity`.
- Produces:
  - `strategy.ts`: `toStints(option, currentCompound, cutLap, totalLaps): {compound, from, to}[]` and `quadrant(pPoorAnte: number, pPoorPost: number, pPoor: number): Verdict`, the backend's `classify` rule on the two P(poor) values (D07).
  - `StrategyTimeline`: one horizontal bar per option, split into stints coloured by compound (soft red, medium yellow, hard light grey, each also labelled by letter so colour is not the only cue), with the cut lap marked.
  - `OutcomeChart`: finishing-position distribution for the selected option, with expected points and chance of points beside it, each tagged modelled.
  - `VerdictQuadrant`: a two-by-two chart, P(poor) at the time against P(poor) in hindsight, one point per decision, quadrants labelled good call, lucky, unlucky, mistake, and the band where either value lies between `1 − pPoor` and `pPoor` labelled too close to call.
  - `SensitivityTable`: scenario, top option, changed or not.
  - Every chart has a one-line caption carrying the simulator caveat.

- [ ] **Step 1: Write the failing tests**

```ts
test("stints cover cut to flag without gaps", () => {
  const s = toStints({ stops: [{ lap: 18, compound: "HARD" }] }, "MEDIUM", 10, 30);
  expect(s).toEqual([{ compound: "MEDIUM", from: 11, to: 18 }, { compound: "HARD", from: 19, to: 30 }]);
});

test("quadrant matches the backend rule", () => {
  expect(quadrant(0, 0, 0.8)).toBe("good_call");
  expect(quadrant(1, 1, 0.8)).toBe("mistake");
  expect(quadrant(0, 1, 0.8)).toBe("unlucky");
  expect(quadrant(1, 0, 0.8)).toBe("lucky");
  expect(quadrant(0.5, 0, 0.8)).toBe("too_close");
});
```

- [ ] **Step 2: Run `npm --prefix web test`.** Expected: FAIL.
- [ ] **Step 3: Implement** with Recharts.
- [ ] **Step 4: Run `npm --prefix web test && npm --prefix web run build`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): strategy timeline, outcome, verdict and sensitivity charts`.

### Task 21: 3D track and car

**Files:**
- Create: `web/src/three/TrackScene.tsx`, `web/src/three/GenericCar.tsx`, `web/src/three/Hero.tsx`, `web/src/components/LapScrubber.tsx`, `web/src/lib/scene.ts`
- Test: `web/src/lib/scene.test.ts`

**Interfaces:**
- Consumes: `getScene(event, lap)`.
- Produces:
  - `scene.ts`: `normalise(outline, cars): {outline: Vec3[], cars: (Car & {pos: Vec3, heading: number})[]}` centres the track on the origin, scales its longest side to 100 units, maps the data's ground plane to the scene's ground plane, and gives each car the heading of the nearest outline segment. `teamColour(team: string, teams: string[]): string` assigns colours from a fixed neutral palette by index.
  - `GenericCar`: an open-wheel car assembled from boxes and cylinders (body, nose, two wings, four wheels, halo bar), taking a colour. No textures, numbers or marks.
  - `TrackScene`: the outline as a ribbon, a `GenericCar` per car at its position, the subject driver highlighted and labelled with driver code, position, compound letter and tyre age, orbit controls, and a safety car banner when `status` is `sc` or `vsc`.
  - `LapScrubber`: a slider from lap 1 to the cut lap. It cannot go past the cut of the current brief when the brief's mode is at-the-time; a toggle labelled "show hindsight" unlocks the rest of the race.
  - `Hero`: one `GenericCar` rotating slowly, shown before the first question.

- [ ] **Step 1: Write the failing tests**

```ts
test("track is centred and scaled", () => {
  const { outline } = normalise([[0, 0, 0], [200, 0, 0], [200, 100, 0], [0, 100, 0]], []);
  const xs = outline.map((p) => p[0]);
  expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(100);
  expect(xs.reduce((a, b) => a + b, 0) / xs.length).toBeCloseTo(0);
});

test("car heading follows the nearest segment", () => {
  const { cars } = normalise([[0, 0, 0], [100, 0, 0], [100, 100, 0]], [{ driver: "AAA", team: "T1", x: 50, y: 1, z: 0 }]);
  expect(cars[0].heading).toBeCloseTo(0);
});

test("team colours are stable and distinct", () => {
  const teams = ["T1", "T2", "T3"];
  expect(teamColour("T2", teams)).toBe(teamColour("T2", teams));
  expect(new Set(teams.map((t) => teamColour(t, teams))).size).toBe(3);
});
```

- [ ] **Step 2: Run `npm --prefix web test`.** Expected: FAIL.
- [ ] **Step 3: Implement** with `@react-three/fiber` and `@react-three/drei`.
- [ ] **Step 4: Run `npm --prefix web test && npm --prefix web run build`, then open the dev server against the API on the `syn` snapshot and check by eye:** six cars on the ring at lap 10, the subject highlighted, the scrubber stopping at the cut. Record a screenshot in `docs/`.
- [ ] **Step 5: Commit** `feat(web): 3D track scene, generic car and lap scrubber`.

---

## Phase 6: Evaluation and operations

### Task 22: Evaluation

**Files:**
- Create: `parc/f1/evals.py`, `evals/cases/known_calls.yaml`, `evals/cases/syn_calls.yaml`
- Modify: `parc/cli.py` (add `eval`)
- Test: `tests/f1/test_evals.py`

**Interfaces:**
- Produces:

```python
class KnownCall(BaseModel): id: str; event: str; driver: str; stop_lap: int; consensus: Literal["sound", "poor"]; source: str
def load_cases(path: Path) -> list[KnownCall]
def score_known_calls(snap, cases, cfg, regimes) -> dict      # agreement, confusion, per_era, too_close, skipped
def team_checks(snap, questions: list[str], llm, cfg, regimes) -> dict   # unsourced_numbers, templated_rate, choice_is_top_rate, degraded_rate
def run_eval(snap, llm, cfg, regimes, cases_path: Path, years: list[int]) -> dict
```

- A review agrees with the consensus when `sound` meets `good_call` or `unlucky`, and `poor` meets `mistake` or `lucky`: the consensus is about the decision, not the outcome. A `too_close` review is counted under `too_close` and left out of agreement (D07).
- `per_era` splits agreement by era, and 2026 further into before and after 1 May 2026.
- Unsupported races are listed under `skipped` with the reason, never silently dropped.
- `run_eval` returns `{validation: {...per year from validate_years...}, known_calls: {...}, team: {...}, snapshot_id, model}` and the CLI writes it to `evals/results/<model>_<date>.json`.
- `known_calls.yaml` is written by a person: 15 to 25 dry-race decisions from 2023 to 2026 that race reports widely described as right or wrong, each with a source link, chosen without running the system on them first. `syn_calls.yaml` holds the two planted decisions.
- Reported honestly in the README: recommendations and reviews are scored by the simulator that made them; the checks on that are the replay and holdout accuracy and the agreement with known calls.

- [ ] **Step 1: Write the failing tests**

```python
def test_planted_calls_are_scored_correctly(syn, cfg, regimes):
    r = score_known_calls(syn, load_cases(Path("evals/cases/syn_calls.yaml")), cfg, regimes)
    assert r["agreement"] == 1.0 and r["skipped"] == []

def test_unsupported_case_is_listed_not_dropped(syn, cfg, regimes):
    wet = KnownCall(id="w", event="Syn Wet GP", driver="AAA", stop_lap=8, consensus="poor", source="test")
    assert score_known_calls(syn, [wet], cfg, regimes)["skipped"][0]["id"] == "w"

def test_team_checks_report_zero_unsourced_numbers(syn, cfg, regimes, scripted_team_llm):
    r = team_checks(syn, ["What should AAA do at lap 10 of Syn GP 2?"], scripted_team_llm, cfg, regimes)
    assert r["unsourced_numbers"] == 0 and 0.0 <= r["choice_is_top_rate"] <= 1.0
```

- [ ] **Step 2: Run `pytest tests/f1/test_evals.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement,** and write `known_calls.yaml` as an empty list with the format documented at the top for a person to fill.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(evals): known-calls agreement, era split and team checks`.

### Task 23: Gate, CI and one-command start

**Files:**
- Create: `parc/gate.py`, `evals/baseline.json`, `.github/workflows/ci.yml`, `Dockerfile`, `web/Dockerfile`, `deploy/compose.yaml`, `README.md`
- Modify: `Makefile`, `parc/cli.py` (add `gate`)
- Test: `tests/test_gate.py`

**Interfaces:**
- Produces:
  - `synthetic_metrics(snap, cfg, regimes, llm) -> dict` with keys `deg_error`, `fuel_error`, `replay_position_mae`, `holdout_mae`, `planted_agreement`, `leak_free` (1.0 when the Task 6c, Task 9 and Task 12 leak checks pass), `overlap_free` (1.0 when `check_disjoint` raises on a planted overlap and the lapsyn split loads clean), `unsourced_numbers`.
  - `gate(current: dict, baseline: dict) -> list[str]`: fail when an error metric rises by more than 10% of baseline plus 0.01, when `planted_agreement`, `leak_free` or `overlap_free` is below 1.0 (or missing while the baseline has it), or when `unsourced_numbers` is above 0.
  - `python -m parc.cli gate` runs the synthetic metrics with a `ScriptedLLM` and exits non-zero on failure.
  - `make` targets: `test`, `lint`, `gate`, `fixtures`, `snapshot`, `validate`, `tune`, `eval`, `web-test`, `up`.
  - `deploy/compose.yaml`, profile `laptop`: `api` (serving the snapshot at `PARC_SNAPSHOT`, model profile from `PARC_MODEL_PROFILE`) and `web`. The other services and the `cluster` profile of `docs/LLD.md` §14 are added by the phases that need them. The model server is external and addressed by `config/models.yaml`; on macOS it runs on the host and is reached at `host.docker.internal`.
  - CI: `make lint`, `make test`, `make gate`, `make web-test`. No network data, no model.
  - README: what it is, how to run it, the limits from `docs/SPEC.md`, the two knowledge modes explained, the known limit of the number guard, and the statement that CI cannot detect a worse model, which is what `make eval` on real data is for.

- [ ] **Step 1: Write the failing tests**

```python
def test_rising_error_fails():
    assert gate({"replay_position_mae": 0.9, "planted_agreement": 1.0, "leak_free": 1.0, "unsourced_numbers": 0},
                {"replay_position_mae": 0.3, "planted_agreement": 1.0, "leak_free": 1.0, "unsourced_numbers": 0})

def test_small_change_passes():
    base = {"replay_position_mae": 0.30, "planted_agreement": 1.0, "leak_free": 1.0, "unsourced_numbers": 0}
    assert gate({**base, "replay_position_mae": 0.32}, base) == []

def test_a_leak_fails():
    base = {"planted_agreement": 1.0, "leak_free": 1.0, "unsourced_numbers": 0}
    assert gate({**base, "leak_free": 0.0}, base)

def test_an_overlap_fails():
    base = {"planted_agreement": 1.0, "leak_free": 1.0, "overlap_free": 1.0, "unsourced_numbers": 0}
    assert gate({**base, "overlap_free": 0.0}, base)
    assert gate({k: v for k, v in base.items() if k != "overlap_free"}, base)

def test_synthetic_metrics_pass_their_own_baseline(syn, cfg, regimes, scripted_team_llm):
    m = synthetic_metrics(syn, cfg, regimes, scripted_team_llm)
    assert gate(m, m) == [] and m["planted_agreement"] == 1.0
```

- [ ] **Step 2: Run `pytest tests/test_gate.py -v`.** Expected: FAIL.
- [ ] **Step 3: Implement,** generate `evals/baseline.json`, write the workflow, compose files and README.
- [ ] **Step 4: Run `make lint && make test && make gate && make web-test`, then `make up` on the `syn` snapshot and ask one question in the browser.** Expected: all pass; a brief appears with the team trace, charts and track.
- [ ] **Step 5: Commit** `feat(ops): regression gate, CI, containers and README`.

---

## After the build: steps that need a person

1. `make snapshot` for 2023 to 2026 (OpenF1, no login for past sessions). Check `quality_report.json`.
2. `make tune` (uses 2023 and 2024 only), then `make validate` for 2025. Read the accuracy numbers before trusting anything else. If mean position error on 2025 is poor, fix the model before going further.
3. Fill `evals/cases/known_calls.yaml` from race reports, without running the system on those decisions first.
4. Set a model profile in `config/models.yaml`; run `make eval` for 2026.
5. Confirm the two entries in `config/regimes.yaml` against the FIA documents.
6. Fill `config/special_rules.yaml` from the FIA documents: Monaco 2025, Qatar 2023 and 2025, and each 2026 event's mandatory race tyres, each with its source and date (D06).
7. Clone `TUMFTM/racetrack-database` and `TracingInsights/2026` once into `data/sources/<name>/<commit>/`, and set `tumftm_commit` and the circuits in `config/tracks.yaml`, with each circuit's type and pit-lane entries (Task 9).
8. `make snapshot` with `--telemetry --years 2026` first. Read the telemetry part of `quality_report.json` and the size on disk before fetching other years.
9. Write `config/splits.yaml` (calibration and comparison circuits per era) before Phase 7 starts, without looking at any lap-simulator result. Never edit it after results are seen.

## Roadmap: modules on the same simulator

Each is its own plan, written when its turn comes. Each adds tools, usually an agent from `docs/AGENTS.md`, and terms in the simulator; none changes `parc/core`.

| Module | What it adds | Plugs into | Honest limit |
|---|---|---|---|
| Wet running | Intermediate and wet compounds, a crossover model from lap-time ratios as the track dries or wets, rain probability from weather so far | lap model (track-state term), `legal` (tyre rule lifted), a Weather Strategist | Track wetness is not measured; it is inferred from lap times |
| Driver wet-pace profile | How much faster a driver is in the wet against teammates, and in which sectors | engineer tools | Shows how much and where, never why |
| Qualifying | Run plans, track evolution, tyre sets, traffic | new session simulator, Qualifying Engineer | Tyre set allocation is partly public |
| Team orders | Optimising both cars for team points; when to swap | `evaluate` over two drivers, Sporting Director | Championship context is a value judgement left to the person |
| Energy | Clipping detection from car data, deployment patterns before and after May 2026 | engineer tools, lap model (straight-line term), Power Unit Engineer | No battery state in public data; inferred |
| Upgrades and economics | Upgrade timing from FIA submissions against points gained; cost-cap arithmetic | new tools, Technical Director | Team spending is not public; correlation, not cause |
| Radio | Timing of pit-wall calls against decision points; transcripts of public clips | decision reviews, Communications Analyst | Only selected clips are public, and far fewer in 2026 |
| Rules and precedents | Regulations in force on a date, steward decisions, document search | Sporting Regulations Officer | Shows precedents, never rules |
| Lap and aero simulation | Sensitivity of lap time to downforce, drag and mass on a generic car | a what-if tool; `apexsim` as engine | A generic car, not a real team's; the Inductiva wind tunnel needs its cloud service and a car shape nobody publishes |
| Sealed deployment | Local model, egress allowlist, injection tests | `parc/core/llm.py`, ops | — |

Since `docs/HLD.md`, the Energy, Lap and aero simulation, and Sealed deployment rows are superseded by Phase 9, Phase 7 and the platform track (`docs/HLD.md` §8). The rows stay as a record.

Deferred from version one by `docs/DECISIONS.md`: the tyre-model competition of `docs/MATHEMATICAL_MODEL.md` 3.9 (D08), the axle car of 4.12 as a test world (D10), the per-weekend tyre-set inventory (D06), and fitting the SC and VSC tyre and fuel weights on 2023–24 stints (D03).

Suggested order: wet running, team orders, energy, qualifying, then the rest.

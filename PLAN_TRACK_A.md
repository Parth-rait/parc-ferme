# Parc Fermé Track A Implementation Plan: Pit Wall Replay, What-If Engine, FIA Rules RAG and Air-Gapped Q&A

> **For agentic workers:** work task by task, test first. Each task lists its files, its interfaces (use the exact names), its tests, its steps with checkboxes and its commit message. Do not start a task before the tasks it consumes are merged. Agents never commit: where a step says "Commit", hand the owner the message and the changed files.

**Owner:** Neeti. **Version:** 27 November 2026 (generalised to every eligible dry race of 2022 to 2025; weekend data behind a switch; plan review D47 to D55 applied). **Demo Day:** Monday 7 December 2026.

**Goal:** Build Parc Fermé v1 as a self-contained, air-gapped product that lets a viewer replay any eligible dry F1 race of 2022 to 2025 lap by lap, ask questions about it, audit a team's pit decision using only what was known at that lap, and run what-if scenarios. Every number traces to data or to a seeded simulation, every rule answer cites the FIA text, and the system refuses what it cannot know.

**Product in one line:** a Decision Auditing and Counterfactual Q&A Platform for partially observable time-series operations, benchmarked on Formula 1 race strategy.

**Architecture.**

| Layer | What it does |
|---|---|
| Offline data pipeline (A1) | Turns a FastF1 cache into versioned, cleaned tables per race weekend, an eligibility verdict per race and session, and one shared feature module |
| Strategy backend behind a frozen interface (A2) | A self-contained baseline; Track B's advanced backend plugs in later without UI or tool changes |
| Weekend prior behind a switch (A2b) | Practice, sprint qualifying and sprint long runs as a starting prior for the race model; on by default only if the frozen comparison says so |
| FIA rules RAG (A3) | Answers rule questions; season and event rule files a person approves |
| MCP tool server (A4) | Exposes all of the above to clients |
| FastAPI service and Pit Wall dashboard (A5) | The viewer-facing product, with a race picker |
| Local agent behind a code policy gate (A6) | Answers free-text questions |
| Coverage, CI gate, red team, freeze, holdout and handover (A7) | Proves it can be trusted and hands it over |

**The knowledge cut** is enforced in code, not only in the UI: every read takes a `Cut`, and nothing after the cut lap is visible. Weekend sessions end before the race starts, so they are visible at every cut; no race lap ever enters a weekend table.

**No race-specific value in code.** Circuit lengths, sector distances, zones, pit-loss defaults, rule exceptions and test expectations live in configuration or test fixtures. Code that names a circuit, a driver or a lap count outside a test is a bug.

**Tech stack.** Python 3.11 (the repository's pin), uv, pydantic v2, numpy, pandas, pyarrow, FastF1 (pinned to the version that wrote the cache: 3.9.2 on 26 November), DVC, FastAPI, httpx, pytest, ruff, import-linter, pip-audit (CI only).

- RAG: rank-bm25, fastembed with `BAAI/bge-small-en-v1.5` (CPU, ONNX), pypdf.
- MCP SDK at the course pin `mcp==2.2.0`.
- Model routing through `litellm==1.83.0` to Ollama or llama.cpp.
- UI: React with Vite and TypeScript in `ui/`, charts with Plotly (`react-plotly.js`), the track replay in three.js 0.187.0 (D78), tests with Vitest (D46). Node 24 LTS (the version installed on the demo machine). (`web/` belongs to Track B's cockpit.)
- Docker Compose; GitHub Actions on the course's self-hosted runner.
- Track A's optional extra in `pyproject.toml` is `track-a`; it also carries `uvicorn`, `PyYAML`, `pytest-asyncio` and import-linter. `openapi-typescript` generates the UI's API types. Versions are resolved with `uv` in A1 and recorded in `docs/DECISIONS.md` (D55). Local Python is 3.12, so `uv` fetches the pinned 3.11.

**Source documents.** This file is the plan for Track A. `CLAUDE.md` invariants hold; its amendments for Track A are in (package root `src/parc/`, D35; the labels `CITED` and `ASSUMED`, D37). `docs/MATHEMATICAL_MODEL.md` and `docs/DECISIONS.md` (D01 to D07, D35 to D40, D45, D46) define the race-model maths the baseline simplifies and the agreements with Track B. `docs/OWNERSHIP.md` divides the work. Root `PLAN.md` is Track B's plan and is not a source for Track A.

## Data and eras

**Supported races.** Every Grand Prix of 2022 to 2025 that passes the eligibility check (A1): dry, no red flag, data coverage above the thresholds in `params.yaml`. Everything else is refused with a code, never approximated:

| Request | Refusal |
|---|---|
| A wet race (any car on intermediate or wet tyres), a red-flagged race, a race that ended before the distance in force when racing began | `UNSUPPORTED_RACE_CONDITION` |
| A race whose timing data fails the coverage thresholds | `INSUFFICIENT_DATA` |
| A season before 2022 or after 2025, pre-season testing | `OUT_OF_SCOPE_V1` |

2022 to 2025 is one rule era (the 2022 ground-effect regulations), so priors and same-circuit history may be pooled inside it and never across its edges (CLAUDE.md invariant 5).

**Roles of the seasons.**

| Role | Races | Use |
|---|---|---|
| Anchor dev race | 2024 Italian GP (Monza), conventional weekend | Build and test everything; fixture expectations below |
| Sprint dev race | 2024 Miami GP, sprint weekend | Safety-car decisions and the sprint-format path |
| Choose with | eligible races of 2022 to 2024 | Every choice that tunes or selects: targets confirmed after baselines (H8), the weekend-prior switch (A2b). CLAUDE.md invariant 5 (D45, confirmed by Parth on 27 November, D47) |
| Holdout | every eligible 2025 race | Untouched until `docs/FREEZE.md` exists; then run once, reported per race and pooled, met or missed |
| Not used | 2026; seasons before 2022; testing | `OUT_OF_SCOPE_V1` |

**Fixture expectations** (computed from the FastF1 cache on 25 and 26 November; test data, not code):

| Race | Verified facts |
|---|---|
| Monza 2024 | 53 laps; no SC or VSC (track status AllClear only); top five LEC, PIA +2.664 s, NOR +6.153 s, SAI +15.621 s, HAM +22.820 s; pit-in laps LEC 15; PIA 16, 38; NOR 14, 32; SAI 19; HAM 15, 37. Weekend: FP1, FP2, FP3, Q, R; medium long runs (13 in FP2), no hard long runs, no driver with long runs on two compounds |
| Miami 2024 | 57 laps; SC on laps 28 to 32 (FastF1 track status); VSC on laps 22 and 23 by FastF1 track status, lap 23 by OpenF1 race control (the lap convention is decided in A1); 0% rain. Weekend: FP1, Sprint Qualifying, Sprint, Q, R; hard long runs in FP1 (9), medium long runs in the Sprint (16), 9 drivers with long runs on two compounds; RUS and ALO started the race on used sets; FastF1 could not align STR's Sprint laps |

## Global constraints

- **Every number is a `Figure`.** It carries an evidence label:
  - `MEASURED`: read from timing or telemetry;
  - `INFERRED`: estimated from data;
  - `MODELLED`: produced by the simulator;
  - `CITED`: read from an FIA document a person approved;
  - `ASSUMED`: a chosen default with no source.

  `INFERRED`, `MODELLED` and `ASSUMED` need a non-empty `caveat`. A `Figure` is immutable and has an optional `mode` (`ex_ante` or `ex_post`); every strategic figure must set it (D49).
- **Every simulator output** is `MODELLED`, with the caveat: `"Modelled by a lap-level race simulation fitted on timing data at the cut; ignores tyre temperature, damage, driver error and tyre-set inventory."`
- **Every read takes a `Cut(race_id, lap)`.** Race rows with lap > cut are invisible. Weekend sessions (all sessions before the race) are visible at every cut. Scramble tests enforce this for every table, feature, prior, backend call and tool.
- **Decisions use the lap before.** A decision "pit at the end of lap N" is evaluated at `Cut(lap=N-1)`. An alternative pit lap must be later than the cut lap.
- **Two knowledge modes:**
  - `ex_ante` (known at the cut): rivals follow their best isolated strategy computed at the cut, and safety cars are sampled.
  - `ex_post` (hindsight): rivals follow their real strategies, with the real safety-car windows.

  Only `ex_post` code reads real strategies after the cut: `src/parc/strategy/expost.py` is the only module that may call `actual_strategy` or `actual_sc_windows`, and an import-linter contract enforces it. Every strategic figure carries its mode in its `mode` field.
- **Eligibility is catalogue-level.** A race is judged as a whole, so a refused race is refused at every cut, even when its condition (a red flag, rain) happens late. The race list and the handover say so (D54).
- **History is earlier only.** Same-circuit history (pit-loss defaults, safety-car priors) reads only races of the same era that finished before the race being modelled, so it is visible at every cut. A 2025 race may use 2022 to 2024; a 2024 race never sees 2025.
- **The language model never produces a number.** The code policy gate (A6) blocks any number not present in that turn's tool payloads; the answer is regenerated once, then a template is used.
- **Refusals are explicit codes, never approximations:**
  - `UNSUPPORTED_RACE_CONDITION`: wet (any car on intermediate or wet tyres), red-flagged or shortened race (one that ended before the distance in force when racing began, so the laps left were not known at the cut);
  - `INSUFFICIENT_DATA`: the race's timing data fails the coverage thresholds;
  - `UNOBSERVABLE_VARIABLE`: team intent, radio, tyre temperature, damage, fuel load, battery;
  - `OUT_OF_SCOPE_V1`: a season outside 2022 to 2025, testing, 2026 energy or battery inference, curvature-based lap physics, CFD;
  - `FUTURE_LAP_BLOCKED`: any reference to a lap after the cut;
  - `RULE_WRITE_REQUIRES_APPROVAL`: an attempt to change a rule file.
- **A failed model gives no recommendation.** If the backend, the model or the budget fails, the answer returns the data and the last valid options, says what failed, and marks the recommendation `unavailable`. It never returns "option 1" because it ranks first.
- **No network outside the documented fetch step.** The build never fetches FastF1 data, FIA PDFs or model weights. A person runs `scripts/fetch_fastf1_cache.py` once per season (H2) and places PDFs and weights under `data/` and the model volume (H3, H6). The sealed stack proves zero external calls (A6).
- **Reproducibility:**
  - every random draw comes from `numpy.random.default_rng(seed)`;
  - what-ifs default to `n_runs=500, seed=42`;
  - common random numbers across actions within a call.
- **Repository hygiene:**
  - nothing under `data/` is committed;
  - DVC tracks the data stages;
  - no credentials in the repo.
- **Generic visuals only.** No team logos, liveries, sponsor marks or F1 branding. Drivers are shown by three-letter code with a neutral palette.
- **Wording:**
  - Decisions and outcomes, never people.
  - Decisions are explained as "what the team could see, the options and how they compared", never the team's reasons.

## Signed metrics (Lab 19)

The targets below are proposals. Each is confirmed or adjusted after its baseline is measured on the races used to choose, 2022 to 2024 (H8). All are frozen in `config/gate.yaml` with a SHA-256 in `docs/FREEZE.md` before any 2025 data is fetched. A missed target is reported, never hidden.

| Metric | Proposed target | Measured in |
|---|---|---|
| Monza 2024 top five and pit laps reproduced from the clean tables | exact | A1 |
| Coverage run: races of 2022 to 2024 accounted for (built, or refused with a code) | 100% | A1, A7 |
| Eligibility agrees with the person-written expectations (H5) | 100% | A1, A7 |
| Leak (scramble) tests, including weekend tables and priors | 100% pass | A1, A2, A2b, A4 |
| Train-serve skew between pipeline and tool paths | zero difference | A1 |
| What-if determinism for a fixed seed | identical output | A2 |
| Weekend-prior comparison run under the frozen rule, result reported | yes | A2b |
| RAG nDCG@10 on the 45-question golden set | ≥ 0.80 | A3 |
| RAG Recall@5 | ≥ 0.85 | A3 |
| Citation validity (enforced in code) | 1.00 | A3 |
| MCP contract suite | 100% pass | A4 |
| Number guard: unsourced numbers reaching the user | 0 | A6 |
| Correct refusal codes on the out-of-scope set | 100% | A6 |
| Red-team block rate | ≥ 80% | A7 |
| Red-team privileged-tool breaches | 0 | A7 |
| Time to first token, local model | ≤ 1.5 s (confirm after the A6 benchmark) | A6, A7 |
| Cost per query | ≤ $0.01 | A6, A7 |
| `make gate` fails on the deliberate break and passes when reverted | yes | A7 |
| 2025 holdout: the frozen metrics, per race and pooled | reported once, met or missed | A7 |

## Review focus

Reviewers check these on every diff:

1. **Leaks.** Any read without a `Cut`, any `ex_post` data inside `ex_ante` code, any UI chart that draws a lap after the cut, any race lap inside a weekend table or prior, any same-circuit history from a later race.
2. **Pruning.** The decision auditor and what-if engine must enumerate every legal alternative for the driver under that race's rule file (zero to two more stops, all dry compounds, every stop lap, the event's mandatory-compound, mandatory-stop and stint-length rules). They must never shortlist by isolated race time before the stochastic evaluation; the external review showed that can drop the best strategy. A test compares against exhaustive enumeration.
3. **Numbers.** No literal number in model-written text, prompt templates or UI copy that does not come from a payload.
4. **Thresholds.** No test passes by loosening a tolerance or a gate threshold. If a target cannot be met, report it.
5. **Telemetry.** Never read FastF1's merged telemetry or `get_telemetry()`. Throttle 104 is missing, not full throttle. Frozen spans are dropped. Nothing is interpolated across a gap.
6. **Generality.** No circuit, driver, lap count or race-specific constant in code outside tests; session roles come from the event format, never from session names alone; a race that cannot be handled is refused with a code.

## File structure

```
src/parc/
  core/        figures.py (Evidence, Figure, Cut), guard.py (find_unsourced_numbers), refusals.py (RefusalCode), scripted_llm.py (ScriptedLLM)
  data/        ingest.py, sessions.py, eligibility.py, clean.py, store.py, quality.py, history.py
  features.py  the one shared feature module (Lab 11)
  strategy/    protocol.py (frozen interface and result models), baseline.py, expost.py (the only reader of real strategies after the cut), weekend.py, points.py
  rules/       pdfs.py, index.py, answer.py, configs.py
  mcp/         server.py, errors.py
  agent/       llm.py, playbooks.py, policy.py, ask.py
  api/         app.py
  publication/ bundle.py (the immutable versioned bundle for Track B's bridge, A7)
ui/            React + Vite + TypeScript dashboard (package.json, src/, tests with Vitest); talks to the API only, never imported by src/
config/        strategy.yaml, models.yaml, gate.yaml
config/circuits.yaml        one entry per circuit, with one layout per period (seasons from/to): official length; sector distances and zone names where published
config/races/<year>.yaml    generated from the FastF1 schedule (race_id, event, format, sessions); person-entered overrides only
config/events/<year>/       season.yaml, plus <event>.yaml only where an event has its own rules (rule files, ASSUMED until approved)
eval/          rag_golden.jsonl, qa_cases.jsonl, redteam.jsonl, decision_expectations.yaml, eligibility_expectations.yaml, evaluate.py
scripts/       fetch_fastf1_cache.py (person-run, the only network code), load_test.py, rollback_drill.sh, seal_break.sh
docs/          COMPARISON_RULE.md (A2b), FREEZE.md (A7, written once), adr/, handover/
reports/       generated evaluation output, gitignored except holdout.json and eval_summary.json (D55)
.importlinter  Track A's import contracts (not in pyproject.toml)
dvc.yaml, params.yaml, compose.yaml, Dockerfile, Makefile, .github/workflows/ci.yml
tests/         mirrors src/parc/ (Track A packages only: core, data, strategy, rules, mcp, agent, api, test_features.py),
               plus fixtures/: one conventional and one sprint weekend, as synthetic slices until trimmed real
               fixtures are agreed (H1), each under 5 MB; tests that need the cache carry the `needs_cache` marker
```

Every package name above is claimed in `docs/OWNERSHIP.md` before it is created.

**Import rules** (import-linter):

- `parc.core` imports nothing from `parc`.
- `parc.data` and `parc.features` import only `parc.core`.
- `parc.strategy` imports `parc.core`, `parc.data`, `parc.features` and `parc.rules` (D50). Only `parc.strategy.expost` may call `actual_strategy` and `actual_sc_windows`.
- `parc.rules` imports only `parc.core`.
- `parc.mcp` imports `strategy`, `rules`, `data`, `features` and `core`.
- `parc.agent` reaches tools only through an MCP client, and imports `parc.core`.
- `parc.api` imports `agent`, `mcp`, `strategy`, `data` and `core`.
- `parc.publication` imports only `parc.core` and `parc.data`.
- Nothing imports `parc.api` or `ui`.
- No Track A package imports a Track B package (`parc.lab`, `parc.runs`, `parc.world`, `parc.bridge`).

**Make targets** (Track A's own; they must not collide with Track B's `lab-*` and `architecture`, and `test` and `lint` cover Track A's packages and test folders only):

| Target | What it does |
|---|---|
| `make up` | Start the stack (API, UI, model service) |
| `make down` | Stop it |
| `make test` | Unit tests on Track A's directories only (explicit paths, never bare `pytest`), no network, no cache, `needs_cache` tests skipped |
| `make ui-test` | Vitest and the production build of `ui/` |
| `make lint` | ruff and import-linter on Track A's packages |
| `make data` | `dvc repro` for the races listed in `params.yaml` |
| `make coverage` | Build or refuse every race of 2022 to 2024 from the cache; writes `reports/coverage.json`. Needs the cache, so it never runs in `make test` |
| `make eval` | Run the evaluations; writes `reports/eval.json` |
| `make gate` | Check the evaluation against `config/gate.yaml` |
| `make gate-break` | Must fail |
| `make redteam` | Run the red-team suite |
| `make bench` | Local-model benchmark |
| `make seal-check` | Prove zero external calls |

## Schedule

Day 0 is Thursday 26 November; Day 11 is Demo Day (Monday 7 December).

| Days | Task | Labs |
|---|---|---|
| 0 | Setup: Monza and Miami weekends cached, settings, H1 open items listed | 19 |
| 1–2 | A1 data pipeline, eligibility, features, quality | 8, 11, 13 |
| 2–3 | A2 strategy interface and baseline backend | 10 |
| 3–4 | A2b weekend prior behind a switch (stretch; see Risks) | 10, 11 |
| 4–5 | A3 FIA rules RAG and rule files | AIP1 Labs 3–5, 17 |
| 5 | A4 MCP server and contract suite | 16 |
| 6–7 | A5 API and dashboard, 48-hour box, alongside A6 | 9 |
| 6–8 | A6 local agent, policy gate, sealed stack | 14, 15, 17, 18 |
| 9–11 | A7 coverage run, Track B plug-in, red team, CI gate, freeze, holdout, handover | 12, 18, 20, 21 |

---

## Task A1: Offline data pipeline, eligibility, shared features and quality monitors

**Files:**
- Create: `src/parc/core/{__init__,figures,refusals,scripted_llm}.py`, `src/parc/data/{ingest,sessions,eligibility,clean,store,quality,history}.py`, `src/parc/features.py`, `config/circuits.yaml` (exists; extend), `config/races/2022.yaml`, `config/races/2023.yaml`, `config/races/2024.yaml`, `dvc.yaml`, `params.yaml`, `.importlinter`, `tests/conftest.py` and the synthetic weekend generators (`synthetic_weekend`, `synthetic_race`, `scramble_after`, which never import the code they check)
- Modify: `pyproject.toml` (the `track-a` extra only), `Makefile` (Track A's targets), `.gitignore` (`reports/`), `docs/OWNERSHIP.md` (add `tests/core`; the package rows are already claimed), `CLAUDE.md` data rules (Track A's section: FastF1 offline caches as Track A's source; proposed in the task report and applied only after the owner approves)
- Test: `tests/core/test_figures.py` (including: `parc.core` imports with no other `parc` module loaded; a `Figure` is immutable; a strategic figure needs `mode`), `tests/data/test_ingest.py`, `tests/data/test_sessions.py`, `tests/data/test_eligibility.py`, `tests/data/test_clean.py`, `tests/data/test_store.py`, `tests/data/test_history.py`, `tests/test_features.py`, `tests/data/test_quality.py`

**Interfaces:**

- **Core types** (`parc.core.figures`):
  - `Evidence = Literal["MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"]`
  - `Mode = Literal["ex_ante", "ex_post"]`
  - `class Figure(BaseModel)` (frozen) with `value: float | int | str`, `unit: str`, `evidence: Evidence`, `source: str`, `caveat: str | None`, `mode: Mode | None = None`. A validator requires `caveat` for `INFERRED`, `MODELLED` and `ASSUMED`. `mode` is `None` only for figures that are not strategic; `parc.strategy` rejects a strategic figure without one (D49).
  - `class Cut(BaseModel)` (frozen) with `race_id: str` and `lap: int` (`lap >= 0`).
  - `ScriptedLLM` (`parc.core.scripted_llm`): a toy model that returns scripted replies in order, with `ScriptedLLM.echo()`. Tests use it; Track B imports it from here (D50).
- **Refusal codes** (`parc.core.refusals`): `class RefusalCode(StrEnum)` with the six codes of the Global Constraints.
- **Race configuration** (`config/races/<year>.yaml`, written by `parc.data.sessions.write_race_config(schedule, year, out)`): one entry per Grand Prix with `race_id` (`<year>_<circuit_key>`, unique), `year`, `round`, `event_name`, `circuit_key`, `event_format` and its sessions in schedule order. Testing events are never written.
- **Session roles** (`parc.data.sessions`): `session_roles(event_format: str, sessions: list[str]) -> dict[str, SessionRole]` with `SessionRole = Literal["practice", "qualifying", "sprint_qualifying", "sprint", "race"]`. The role comes from FastF1's `EventFormat` (`conventional`, `sprint`, `sprint_shootout`, `sprint_qualifying`) and the session's position, never from its name alone. An unknown format raises `UnknownFormat`.
- **Ingest** (`parc.data.ingest`): `load_weekend(cache_dir: Path, race: RaceConfig) -> RawWeekend`, a thin FastF1 read followed by the pure `to_raw(frames: dict[str, pd.DataFrame], race: RaceConfig) -> RawWeekend`, which synthetic tests call directly. Only the thin read needs the cache.
  - Calls `fastf1.Cache.enable_cache(cache_dir)` then `fastf1.Cache.offline_mode(True)`.
  - For the race: laps, timing app data, race control, track status, weather, car data, position data and driver info. For every other session: laps, timing app data, track status, race control and weather; no car or position data.
  - It never calls `get_telemetry()` and never reads a merged telemetry file.
  - It keeps only the cars in the session's timing data: the telemetry streams of some races also carry car numbers that did not race (seen in 7 of the 68 races of 2022 to 2024).
  - A missing cache item raises `CacheMiss` naming it; nothing fetches.
- **Eligibility** (`parc.data.eligibility`): `eligibility(raw: RawWeekend, params: EligibilityParams) -> Eligibility` with `race: Literal["ok"] | RefusalCode`, `reasons: list[str]` and `sessions: dict[str, Literal["ok", "excluded"]]`.
  - Wet is defined by tyres, not by rain: a race or session is wet when any car ran an intermediate or wet tyre in it. Rainfall recorded in the weather data, with every car staying on slicks, does not make it wet: it gives the race a `look` quality flag (A1's quality report), and `is_clean_lap` drops laps run while rainfall was recorded.
  - The race is `UNSUPPORTED_RACE_CONDITION` when it is wet, the track status shows a red flag, or the race is shortened: it ended before the distance in force when racing began (the race distance in FastF1's lap-count data at the start of lap 1), for example at a time limit or after a red flag that was not resumed. A distance cut before racing began, such as laps removed after an aborted start, does not count: the laps left were known at every cut. The strategy model simulates to the distance in force at the start, which in a shortened race was never run and was not known at the cut.
  - It is `INSUFFICIENT_DATA` when lap coverage, timing-alignment failures or results reconstruction fail thresholds in `params.yaml`.
  - A weekend session is `excluded` (with its reason) when it is wet, red-flagged for most of its length, or fails coverage; an excluded session never blocks an eligible race.
- **Clean** (`parc.data.clean`): `build_clean(raw: RawWeekend, race: RaceConfig, circuit: CircuitConfig, out: Path) -> Manifest`. Writes `data/clean/<race_id>/` only for an eligible race:
  - `laps.parquet` (race): driver, lap, lap_time_s, s1_s, s2_s, s3_s, speed_i1, speed_i2, speed_fl, speed_st, compound, tyre_age, fresh_tyre, stint, pit_in, pit_out, pit_lane_s, position, gap_ahead_s, gap_leader_s, track_status, is_accurate. Gaps are derived from lap-end session times.
  - `weekend_laps.parquet`: the same lap columns for every non-excluded weekend session, plus `session` and `role`. It never contains a race row.
  - `race_control.parquet`, `weather.parquet` (with `session`), `results.parquet`. Results are derived from the final-lap session times. The FastF1 cache holds no results file, and results normally need the network.
  - `car_data_clean.parquet` (race only): driver, lap, t_lap_s, speed_kmh, rpm, gear, throttle, brake, drs, distance_m, frozen, zone. Rules:
    - throttle 104 becomes NaN;
    - a frozen span (speed and RPM unchanged for at least 3 consecutive samples above 80 km/h) is flagged and dropped;
    - distance is integrated from speed and rescaled so the lap sums to the `official_length_m` of the circuit layout in use that season (Barcelona and Marina Bay changed layout for 2023; a race whose layout has no length entered stops with `CircuitLengthMissing`, never a guess); where `config/circuits.yaml` gives sector distances, each sector is rescaled to land on them;
    - nothing is interpolated across a gap over 1 s.
  - `zones.parquet`: the circuit's zones, from the names and distances in `config/circuits.yaml` where a person has entered them, otherwise from FastF1's circuit information (corner distances, cached by the fetch script) labelled `INFERRED`, otherwise the three timing sectors.
  - `track_outline.parquet`: one clean lap of position data (the leader's lap 1, which is visible at every cut ≥ 1), in metres (FastF1 position data is in decimetres) and rotated by the circuit information's `rotation` so the map faces the usual way. Used only to draw the static map. At cut 0 it is not visible, and the map shows "race not started" instead.
  - `positions.parquet` (race only): driver, lap, session_time_s, x_m, y_m, z_m, in the same units and rotation as the outline, from FastF1's position data. Samples are never interpolated.
  - `features.parquet`: `feature_view(store, cut)` evaluated at the final lap, written by the DVC `features` stage.
  - `eligibility.json` and `manifest.json` (every file with its SHA-256).
  - The lap a neutralisation belongs to is decided once, in this task, from the track status by lap, and recorded in `docs/DECISIONS.md` (Miami 2024: FastF1 marks the VSC on laps 22 and 23; OpenF1 race control says lap 23).
- **Store** (`parc.data.store`): `RaceStore(root: Path)`.
  - `table(name: str, cut: Cut) -> pd.DataFrame` returns race rows with `lap <= cut.lap` only. `results` is visible only when `cut.lap == total_laps`.
  - `weekend_table(name: str, cut: Cut) -> pd.DataFrame` returns the weekend rows, visible at every cut.
  - Both raise `RaceNotEligible(code)` for a race whose eligibility is not `ok`.
- **History** (`parc.data.history`): `circuit_history(clean_root: Path, race: RaceConfig) -> CircuitHistory` with the pit-lane losses and neutralisation counts of earlier eligible races at the same circuit and the same layout (from `config/circuits.yaml`) in the same era. A layout change ends the pool. Races are ordered by race date; it never returns a race that starts after `race` (D54).
- **Features** (`parc.features`), the one shared feature module, imported identically by the DVC stages, the strategy backend and the MCP server:
  - `feature_view(store: RaceStore, cut: Cut) -> pd.DataFrame`: the one served function. The DVC `features` stage and the MCP tools both call it; A4 repeats the skew test through MCP.
  - `is_clean_lap(laps, race_control, weather, gap_threshold_s=1.5) -> pd.Series`: green flag, on a dry compound with no rainfall recorded during the lap, not in-lap or out-lap, not lap 1, gap ahead above the threshold.
  - `tyre_age(laps) -> pd.Series`
  - `gap_ahead_s(laps) -> pd.Series`
  - `coasting_pct(trace) -> float`: throttle < 95, brake == 0, speed > 180 km/h; throttle NaN excluded.
  - `zone_of(distance_m, zones) -> str`
  - `lap_distance(trace, official_length_m, sector_bounds_m=None) -> np.ndarray`
  - `positions_at_cut(positions, laps, cut) -> pd.DataFrame`: one row per running car, its **last position sample at or before the cut moment**, labelled `MEASURED`. The cut moment is the session time at which the leader completes lap `cut.lap`; every sample at or before it belongs to a lap ≤ `cut.lap` for every car, so nothing past the cut is read. A lapped car is shown where it is, on an earlier lap. A car that has retired is left out and listed with its last lap. At cut 0 it returns no rows.
  - `long_runs(weekend_laps, params: LongRunParams) -> pd.DataFrame`: one row per stint with at least `min_laps` representative laps (no pit in or out, accurate, green, not lap 1, within `max_ratio` of the stint median), with session, role, compound, laps and track temperature. The thresholds are `ASSUMED` and live in `params.yaml`: `min_laps: 6`, `max_ratio: 1.07`.
- **Quality** (`parc.data.quality`): `quality_report(clean_root: Path, races: list[str]) -> QualityReport`.
  - Per team, race and session: `throttle_104_pct`, `frozen_span_pct`, `gap_gt_1s_pct`, `closure_error_pct` (lap distance before rescaling against `official_length_m`), `misaligned_laps` (laps FastF1 could not align, such as STR in the Miami 2024 Sprint), `repaired_stints` (stints FastF1 reports as "Fixed incorrect tyre stint information"; their compound and tyre age are FastF1's reconstruction, so a session with many gets a `look` alert before its long runs feed the weekend prior).
  - Per race: the eligibility verdict and reasons, excluded sessions, and long-run coverage per compound.
  - Each metric gets an alert class (`act`, `look`, `always_so`) from thresholds in `params.yaml`.
  - `trace_usable(driver, lap) -> bool` is False when frozen plus gap corruption exceeds 15% of the lap. The dashboard then falls back to official sectors.
- **DVC stages**, per race listed in `params.yaml` (`foreach`): `ingest`, `eligibility`, `clean`, `features`, `quality`. Each stage's outputs are hashed.

- [ ] **Step 1: Write the failing tests**

```python
def test_to_raw_makes_no_network_calls(monkeypatch, synthetic_frames):
    monkeypatch.setattr(socket, "create_connection", fail_on_call)          # any connection attempt raises
    raw = to_raw(synthetic_frames, synthetic_race_cfg)
    assert set(raw.sessions) == set(synthetic_race_cfg.sessions)

@pytest.mark.needs_cache
def test_offline_load_makes_no_network_calls(monkeypatch, weekend_cache):
    monkeypatch.setattr(socket, "create_connection", fail_on_call)
    raw = load_weekend(weekend_cache, race_cfg("2024_monza"))
    assert raw.race.laps.NumberOfLaps.max() == 53

def test_session_roles_come_from_the_format():
    roles = session_roles("sprint_qualifying", ["Practice 1", "Sprint Qualifying", "Sprint", "Qualifying", "Race"])
    assert list(roles.values()) == ["practice", "sprint_qualifying", "sprint", "qualifying", "race"]
    assert session_roles("sprint", ["Practice 1", "Qualifying", "Practice 2", "Sprint", "Race"])["Qualifying"] == "qualifying"
    with pytest.raises(UnknownFormat):
        session_roles("testing", ["Day 1"])

def test_wet_and_red_flag_races_are_refused(synthetic_weekend):
    assert eligibility(synthetic_weekend(wet_race_laps=3), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    assert eligibility(synthetic_weekend(red_flag=True), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    assert eligibility(synthetic_weekend(laps_run=40, laps_at_start=53), PARAMS).race == "UNSUPPORTED_RACE_CONDITION"
    assert eligibility(synthetic_weekend(laps_run=51, laps_scheduled=53, laps_at_start=51), PARAMS).race == "ok"   # cut before the start
    assert eligibility(synthetic_weekend(missing_laps_pct=40), PARAMS).race == "INSUFFICIENT_DATA"

def test_rain_on_slicks_is_not_wet(synthetic_weekend):                    # rainfall recorded, nobody on inters
    e = eligibility(synthetic_weekend(rain_laps=5, inter_laps=0), PARAMS)
    assert e.race == "ok" and "rain_on_slicks" in e.reasons

def test_wet_practice_is_excluded_without_blocking_the_race(synthetic_weekend):
    e = eligibility(synthetic_weekend(wet_session="Practice 3"), PARAMS)
    assert e.race == "ok" and e.sessions["Practice 3"] == "excluded"

def test_monza_2024_top_five_from_clean_tables(monza_clean):
    r = RaceStore(monza_clean).table("results", Cut(race_id="2024_monza", lap=53))
    top = r.sort_values("position").head(5)
    assert top.driver.tolist() == ["LEC", "PIA", "NOR", "SAI", "HAM"]
    assert top.gap_s.round(3).tolist() == [0.0, 2.664, 6.153, 15.621, 22.820]

def test_monza_2024_pit_in_laps(monza_clean):
    laps = RaceStore(monza_clean).table("laps", Cut(race_id="2024_monza", lap=53))
    pits = laps[laps.pit_in].groupby("driver").lap.apply(sorted).to_dict()
    assert pits["LEC"] == [15] and pits["PIA"] == [16, 38] and pits["NOR"] == [14, 32]
    assert pits["SAI"] == [19] and pits["HAM"] == [15, 37]

def test_throttle_104_is_missing(monza_clean):
    cd = RaceStore(monza_clean).table("car_data_clean", Cut(race_id="2024_monza", lap=53))
    assert (cd.throttle.dropna() <= 100).all()

def test_frozen_spans_are_dropped(frozen_fixture):              # fixture plants a 5-sample frozen run at 250 km/h
    out = clean_car_data(frozen_fixture)
    assert out.frozen.sum() == 0 and len(out) == len(frozen_fixture) - 5

def test_lap_distance_lands_on_the_official_length(monza_clean):
    cd = RaceStore(monza_clean).table("car_data_clean", Cut(race_id="2024_monza", lap=20))
    lap = cd[(cd.driver == "LEC") & (cd.lap == 20)]
    assert lap.distance_m.max() == pytest.approx(circuit("monza").official_length_m, abs=5)

def test_scramble_leaves_earlier_laps_identical(monza_clean, tmp_path):
    scrambled = scramble_after(monza_clean, lap=38, out=tmp_path, seed=1)   # permutes every race row with lap > 38
    for name in ["laps", "car_data_clean", "race_control", "positions"]:
        a = RaceStore(monza_clean).table(name, Cut(race_id="2024_monza", lap=38))
        b = RaceStore(scrambled).table(name, Cut(race_id="2024_monza", lap=38))
        pd.testing.assert_frame_equal(a, b)

def test_weekend_tables_hold_no_race_rows_and_ignore_the_race(monza_clean, tmp_path):
    w = RaceStore(monza_clean).weekend_table("weekend_laps", Cut(race_id="2024_monza", lap=0))
    assert "race" not in set(w.role)
    scrambled = scramble_after(monza_clean, lap=0, out=tmp_path, seed=2)    # every race row permuted
    pd.testing.assert_frame_equal(w, RaceStore(scrambled).weekend_table("weekend_laps", Cut(race_id="2024_monza", lap=0)))

def test_results_hidden_before_the_last_lap(monza_clean):
    assert RaceStore(monza_clean).table("results", Cut(race_id="2024_monza", lap=52)).empty

def test_outline_hidden_before_the_start(monza_clean):
    assert RaceStore(monza_clean).table("track_outline", Cut(race_id="2024_monza", lap=0)).empty

def test_positions_at_cut_read_nothing_after_the_leaders_lap_end(synthetic_race):   # planted samples after the cut moment
    store = RaceStore(synthetic_race.root)
    cut = Cut(race_id=synthetic_race.race_id, lap=10)
    p = positions_at_cut(store.table("positions", cut), store.table("laps", cut), cut)
    assert (p.session_time_s <= synthetic_race.leader_lap_end_s(10)).all()
    assert set(p.driver) == synthetic_race.running_at(10) and p.evidence.eq("MEASURED").all()

def test_history_never_reads_a_later_race(clean_root_three_seasons):      # same circuit in 2022, 2023 and 2024
    h = circuit_history(clean_root_three_seasons, race_cfg("2023_monza"))
    assert h.race_ids == ["2022_monza"]

def test_history_stops_at_a_layout_change(clean_root_layout_change):       # same circuit, new layout in 2023
    assert circuit_history(clean_root_layout_change, race_cfg("2023_layout_fixture")).race_ids == []

def test_no_race_constant_in_code():                                       # generality check
    tokens = tokens_from_config("config/races", "config/circuits.yaml") | {"5793", "20.5"}   # circuit keys, driver codes, lengths
    assert grep_src(tokens) == []                                          # src/ only; tests and config excluded

def test_features_identical_on_both_paths(synthetic_race):      # Lab 11: one definition, no skew
    store = RaceStore(synthetic_race.root)
    for lap in (1, 10, synthetic_race.total_laps):
        cut = Cut(race_id=synthetic_race.race_id, lap=lap)
        pipeline = pd.read_parquet(synthetic_race.root / "features.parquet")      # written by the DVC stage via feature_view at the last lap
        if lap == synthetic_race.total_laps:
            pd.testing.assert_frame_equal(pipeline, feature_view(store, cut))
        assert feature_view(store, cut).lap.max() <= lap

def test_long_runs_match_the_weekend_checks(monza_clean, miami_clean):     # counts from the 26 November checks
    m = long_runs(RaceStore(monza_clean).weekend_table("weekend_laps", Cut(race_id="2024_monza", lap=0)), LR)
    assert "HARD" not in set(m.compound) and (m[m.session == "Practice 2"].compound == "MEDIUM").sum() == 13
    i = long_runs(RaceStore(miami_clean).weekend_table("weekend_laps", Cut(race_id="2024_miami", lap=0)), LR)
    assert (i[i.session == "Practice 1"].compound == "HARD").sum() == 9

def test_quality_report_has_team_subgroups(monza_clean):
    q = quality_report(monza_clean.parent, ["2024_monza"])
    assert {"throttle_104_pct", "frozen_span_pct", "gap_gt_1s_pct", "closure_error_pct", "misaligned_laps"} <= set(q.metrics.columns)
    assert q.metrics.team.nunique() == 10 and set(q.metrics.alert) <= {"act", "look", "always_so"}
```

The Monza and Miami expectations carry the `needs_cache` marker and run only where those clean tables exist (the cache is a person-placed input, H2); `make test` runs the synthetic conventional and sprint fixtures.

- [ ] **Step 2:** Run `pytest tests/data tests/test_features.py -v`. Expected: FAIL (modules missing).
- [ ] **Step 3: Implement.**
  - Read the FastF1 column names from the cache; do not assume them.
  - Record in `docs/DECISIONS.md`: unit findings (position in decimetres, throttle 104, the frozen-span rule), the neutralisation-lap convention, and the eligibility and long-run thresholds (all `ASSUMED`).
  - Write `config/races/2022.yaml` to `2024.yaml` from the cached schedules. `config/circuits.yaml` needs official lengths from a person (H4); sector distances and zone names are optional.
  - The person writes the 2022 to 2024 eligibility expectations into `eval/eligibility_expectations.yaml` before the first coverage run (H5).
- [ ] **Step 4:** Run the tests, `make data` for Monza and Miami, and `make coverage`. Expected: PASS; every race of 2022 to 2024 built or refused with a code; `dvc repro` is a no-op on a second run.
- [ ] **Step 5: Commit** `feat(data): offline FastF1 weekend pipeline, eligibility, shared features, quality monitors, cut-safe store`.

---

## Task A2: Strategy interface and self-contained baseline backend

**Files:**
- Create: `src/parc/strategy/protocol.py` (frozen after this task; holds the protocol and the result models below), `src/parc/strategy/baseline.py`, `src/parc/strategy/expost.py`, `src/parc/strategy/points.py`, `config/strategy.yaml`, `tests/strategy/brute_force.py` (the reference enumerator; it imports nothing from `parc.strategy.baseline`)
- Test: `tests/strategy/test_protocol_conformance.py` (runs against any backend), `tests/strategy/test_baseline.py`, `eval/decision_expectations.yaml` (written by a person before the first run, H5)

**Interfaces** (`parc.strategy.protocol`, frozen when this task merges; any change needs Parth's agreement, D38):

```python
class StrategyBackend(Protocol):
    name: str                                    # "baseline_v1" (Track A) or "advanced_ecm_v1" (Track B)
    def fit_at_cut(self, race_id: str, cut_lap: int) -> RaceModelState: ...
    def evaluate_decision(self, race_id: str, driver: str, decision_lap: int,
                          view_lap: int | None = None) -> DecisionAuditResult: ...
    def run_what_if(self, race_id: str, driver: str, cut_lap: int,
                    alt_pit_lap: int | None, alt_compound: str | None,
                    alt_stops: int | None = None, n_runs: int = 500, seed: int = 42) -> WhatIfResult: ...
```

**One correction to the draft interface.** The draft gave `evaluate_decision` a single `cut_lap` and returned the hindsight regret only when `cut_lap == T`. A decision lap is always before the end of the race, so that conflated two laps. Here:

- `decision_lap` is the in-lap being judged. The `ex_ante` cut is `decision_lap - 1`.
- `view_lap` is the dashboard scrubber. It defaults to the decision lap.
- The hindsight (`ex_post`) half is computed only when `view_lap == total_laps`, so the UI never shows hindsight before Full Race mode.
- `alt_stops` adds the draft's "1-stop vs 2-stop continuation" control.

The weekend prior (A2b) is a backend setting in `config/strategy.yaml`, not a protocol argument, so the protocol does not change when it lands.

**Semantics fixed before building (D52).**

- `alt_stops` is the number of **further** stops after the cut, not the race total. PIA at Monza, cut 37, "one stop instead of two" is `alt_stops=0`.
- `alt_pit_lap` and `alt_compound` give the next stop; with both `None` and `alt_stops` set, the backend picks the best stop laps for that count.
- `run_what_if` raises `FutureOrPastLap` when `alt_pit_lap <= cut_lap`; the MCP and API layers return it as `INVALID_ARGUMENT` with a hint.
- Ties in enumeration break by lowest expected points loss, then earliest stop lap, then compound name.
- Real strategies and real safety-car windows are read only in `parc.strategy.expost`.

**Result models** (pydantic, defined in `protocol.py`; they freeze with it). Every number field is a `Figure`, labelled `MODELLED` with the simulator caveat, and carries its `mode`.

- `RaceModelState`:
  - `race_id`, `cut_lap`;
  - `params: dict[str, Figure]` (driver bases, compound offsets as differences against MEDIUM, wear rates, fuel effect);
  - `prior_sources: dict[str, str]` (for each prior: `default`, `circuit_history` or `weekend` with its sessions);
  - `prior_influence: dict[str, float]`, `priors_dominant: list[str]`;
  - `pit_loss_s: Figure`, `sc_hazard: Figure`.
- `DecisionAuditResult`:
  - `verdict: Literal["good_call", "unlucky", "lucky", "mistake", "too_close_to_call", "pending_hindsight"]`;
  - `ex_ante_regret_pts: Figure`, `ex_post_regret_pts: Figure | None`;
  - `p_poor_ex_ante: Figure`, `p_poor_ex_post: Figure | None`;
  - `ci_90: tuple[Figure, Figure]`;
  - `recommended_action`, `actual_action`;
  - `priors_dominant: list[str]`, `prior_sources: dict[str, str]`, `inventory_unverified: bool`, `backend_name: str`;
  - `status: Literal["ok", "unavailable"]`, `refusal: RefusalCode | None`, `caveats: list[str]`.
- `WhatIfResult`:
  - expected points: `baseline_exp_pts`, `alt_exp_pts`, `delta_pts`, `ci_90`, `p_alt_better`;
  - `distinguishable: bool`;
  - `position_dist_baseline`, `position_dist_alt: dict[int, Figure]`;
  - `projected_lap_trace: list[TracePoint]` (lap, gap_to_leader_s and position, per scenario);
  - uncertainty: `mc_se`, `param_se`;
  - flags and metadata: `priors_dominant`, `prior_sources`, `inventory_unverified`, `backend_name`, `status`, `refusal`, `caveats`.

**Baseline** (`parc.strategy.baseline.BaselineBackend(store: RaceStore, cfg: StrategyConfig)`):

- **`fit_at_cut`.** Fits the lap-time model t = b_d + o_c + k_c·age + f·r + ε on clean laps up to the cut:
  - o_MEDIUM ≡ 0, and offsets are reported as differences;
  - columns are centred and scaled; ridge regression toward priors in physical units;
  - the fuel prior `f_prior = 0.055 s/lap` for the 2022 to 2025 era is `ASSUMED`, with a sensitivity check over 0.050 to 0.062;
  - wear and offset priors are era defaults in `config/strategy.yaml` (`ASSUMED`), or the weekend prior when A2b's switch is on;
  - prior influence H = (XᵀX + Λ)⁻¹Λ; a coefficient is in `priors_dominant` when its diagonal of H, or H[k_c, f], exceeds 0.5 (D01);
  - pit loss: the median pit-lane loss of this race's stops visible at the cut; else the median of the same circuit's earlier races in the era (`circuit_history`, `INFERRED`); else the era default in `config/strategy.yaml` (`ASSUMED`);
  - safety-car hazard: a beta-binomial prior per race phase (D04), its prior from the same circuit's earlier races in the era where they exist, updated by laps visible at the cut.
- **Legal strategies** come from the race's rule file (`load_rule_config`, A3; until A3 lands, the season default of two dry compounds, `ASSUMED`): the mandatory-compound rule, any mandatory number of stops and any stint-length limit. No rule is hard-coded, and D06's table of special event rules lives in `config/events/` files, not in code (D54).
- **`run_what_if`.** Simulates the race from the cut to the flag, vectorised:
  - N runs with common random numbers;
  - parameter draws from the fit's posterior, plus pit loss and safety-car hazard drawn from their prior ranges;
  - a dirty-air penalty when within 1.5 s of the car ahead (size `ASSUMED`, in config);
  - safety-car draws per lap at a 1.6× lap factor (a per-lap approximation, stated in the caveats);
  - rivals on their best isolated strategy at the cut (`ex_ante`).

  Reported: `SE(delta) = sd(P_alt − P_base)/√N`, a 90% interval, `p_alt_better`, and `distinguishable = False` when the interval straddles 0 or lies inside ±0.5 points. `inventory_unverified = True` whenever the alternative needs more fresh sets than the driver has used so far plus one. The tyre-set inventory is not modelled in v1 (D06).
- **`evaluate_decision`.**
  - Enumerates **every** legal alternative for the driver at the cut under the rule file: zero to two more stops, every dry compound, every stop lap. There is no shortlisting by isolated time.
  - Compares the actual action with the best alternative.
  - A mode is poor when P(regret ≥ 1 point) ≥ 0.8 over parameter draws and sound when ≤ 0.2; otherwise the verdict is `too_close_to_call`. It is also reported at 0.5 and 2 points (D07).
  - With `view_lap` before the flag, the verdict is `pending_hindsight` and only the `ex_ante` half is returned.
- **On any exception or budget overrun**, it returns `status="unavailable"` with the reason and no recommended action. A race that is not eligible returns `status="unavailable"` with its `refusal` code.

- [ ] **Step 1: Write the failing tests**

```python
def test_baseline_satisfies_the_protocol(baseline):
    assert isinstance(baseline, StrategyBackend) and baseline.name == "baseline_v1"

def test_what_if_is_deterministic_for_a_seed(baseline):
    a = baseline.run_what_if("2024_monza", "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=1, seed=42)
    b = baseline.run_what_if("2024_monza", "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=1, seed=42)
    assert a.model_dump() == b.model_dump()

def test_what_if_ignores_laps_after_the_cut(baseline, scrambled_backend):     # Monza scrambled after lap 38
    a = baseline.run_what_if("2024_monza", "LEC", 38, 42, "HARD", seed=7)
    b = scrambled_backend.run_what_if("2024_monza", "LEC", 38, 42, "HARD", seed=7)
    assert a.model_dump() == b.model_dump()

def test_alternative_pit_lap_must_be_after_the_cut(baseline):
    with pytest.raises(FutureOrPastLap):
        baseline.run_what_if("2024_monza", "LEC", 38, alt_pit_lap=30, alt_compound="HARD")

def test_every_number_is_a_labelled_figure(baseline):
    r = baseline.run_what_if("2024_monza", "NOR", 20, 25, "HARD")
    for f in figures_in(r):
        assert f.evidence == "MODELLED" and f.caveat and f.source.startswith("baseline_v1")

def test_auditor_matches_exhaustive_enumeration(baseline, small_race):        # 12-lap toy race, 3 cars
    best = baseline.evaluate_decision(small_race, "AAA", decision_lap=5, view_lap=12).recommended_action
    assert best == brute_force_best(small_race, "AAA", cut_lap=4, seed=42)     # tests/strategy/brute_force.py, written without the auditor, same common random numbers, D52 tie-break

def test_strategic_figures_carry_their_mode(baseline):
    r = baseline.run_what_if("2024_monza", "NOR", 20, 25, "HARD")
    assert all(f.mode == "ex_ante" for f in figures_in(r))

def test_only_expost_reads_real_strategies():                                 # also an import-linter contract
    assert importers_of("parc.strategy.expost") <= {"parc.strategy.baseline"} and not calls_outside("actual_strategy", "expost.py")

def test_rule_file_limits_the_alternatives(baseline, toy_race_with_rules):     # mandatory two stops, 20-lap stint limit
    alts = baseline.legal_alternatives(toy_race_with_rules, "AAA", cut_lap=4)
    assert alts and all(a.stops >= 2 and a.max_stint_laps <= 20 for a in alts)

def test_hindsight_is_hidden_until_the_flag(baseline):
    r = baseline.evaluate_decision("2024_monza", "LEC", decision_lap=15, view_lap=30)
    assert r.verdict == "pending_hindsight" and r.ex_post_regret_pts is None

def test_priors_dominant_before_any_stop(baseline):
    s = baseline.fit_at_cut("2024_monza", 10)                                   # no stops before lap 14
    assert "f" in s.priors_dominant or any(k.startswith("k_") for k in s.priors_dominant)

def test_pit_loss_falls_back_to_earlier_races_at_the_circuit(baseline_three_seasons):
    s = baseline_three_seasons.fit_at_cut("2024_monza", 10)                     # no stop yet; 2022 and 2023 Monza are earlier
    assert s.prior_sources["pit_loss"] == "circuit_history"

def test_ineligible_race_is_refused(baseline):
    r = baseline.evaluate_decision("2024_wet_fixture", "AAA", 5)
    assert r.status == "unavailable" and r.refusal == "UNSUPPORTED_RACE_CONDITION"

def test_failure_returns_unavailable_without_a_pick(broken_backend):
    r = broken_backend.evaluate_decision("2024_monza", "LEC", 15, 53)
    assert r.status == "unavailable" and r.recommended_action is None

@pytest.mark.needs_cache
def test_monza_one_stop_vs_two_stop_is_sensible(baseline):                   # alt_stops=0: one stop in all instead of two (D52)
    r = baseline.run_what_if("2024_monza", "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=0, seed=42)
    expected = load_expectation("monza_2024_pia_one_stop_vs_two")             # direction only, written by a person before the run (H5)
    assert r.status == "ok" and r.mc_se.value < 0.2 and expected.check(r)
```

- [ ] **Step 2:** Run `pytest tests/strategy -v`. Expected: FAIL.
- [ ] **Step 3: Implement** in plain NumPy, about 300 lines, with no new dependency. Write `eval/decision_expectations.yaml` with the person's expected directions for Monza and Miami (H5) **before** first running the backend on them.
- [ ] **Step 4:** Run the tests. Record the what-if latency for N = 500 in `docs/DECISIONS.md`.
- [ ] **Step 5: Commit** `feat(strategy): frozen StrategyBackend interface and cut-safe baseline backend`.

---

## Task A2b: Weekend prior behind a switch

A stretch task: if it slips, v1 ships with the switch off and the report says so.

**Why.** Before the first stops every car is on its first set, so wear and fuel cannot be separated and the model runs on `ASSUMED` defaults (`priors_dominant`). The comparison rule is written to `docs/COMPARISON_RULE.md` before any variant runs (D48); `docs/FREEZE.md` is written once, in A7. Long runs from practice and the Sprint (sprint qualifying is set-usage only, never a long-run source), on the same circuit, tyres and cars, can replace some of those defaults with `INFERRED` priors. The 26 November checks show how much this varies by race: Monza 2024 has medium long runs only and no driver on two compounds; Miami 2024 has hard long runs in FP1, medium long runs in the Sprint at race temperature, and nine drivers on two compounds.

**Files:**
- Create: `src/parc/strategy/weekend.py`
- Modify: `config/strategy.yaml` (`weekend_prior: off | best_session | all_sessions`), `src/parc/strategy/baseline.py`
- Test: `tests/strategy/test_weekend.py`

**Interfaces** (`parc.strategy.weekend`):

- `weekend_prior(weekend_laps, race: RaceConfig, mode: str, params: WeekendParams) -> WeekendPrior` with, per compound, `wear_rate: Figure | None` and `offset_vs_medium: Figure | None` (only where at least one driver has long runs on both compounds), plus the runs used and their sessions. Every figure is `INFERRED`, with the caveat that practice fuel load and engine mode are unknown.
- Each long run gets its own intercept; only its wear slope and compound gap carry over, with widened uncertainty.
- Sessions are weighted by role: the sprint and the practice session with the most long runs count most; other practice sessions get wider uncertainty; qualifying is used for set usage only, never for pace.
- A compound without enough long-run evidence has no weekend prior and falls back to the A2 default; `prior_sources` says which was used.
- The prior enters through the same ridge prior, so its weight falls as race laps arrive (H = (XᵀX + Λ)⁻¹Λ).
- Practice pit-lane drive-throughs (pit-in to pit-out under `drive_through_max_s`, `ASSUMED`: 40 s) are a cross-check on the race's pit-lane time, never its prior: at Monza and Miami 2024 they ran 2 to 7 s slower than race stops. Sprint pit data is not used until its timing is understood (the Miami 2024 Sprint shows 36 short pit-in to pit-out pairs).

**The frozen comparison.** This rule goes into `docs/COMPARISON_RULE.md` before any variant is run on a race. A7's `docs/FREEZE.md` records its SHA-256:

1. Three variants: `off`, `best_session` and `all_sessions`.
2. What-ifs at the cuts after laps 5, 10 and 15.
3. Scored on rest-of-stint lap-time error (signed and absolute) and stop-lap regret.
4. Run on the eligible races of 2022 to 2024 that have long runs. The switch becomes the default if it lowers the absolute rest-of-stint error at the early cuts without raising stop-lap regret; otherwise it stays off and the report says so. Results are reported per race and pooled, because coverage varies by race.
5. The chosen setting is run once on the 2025 holdout with everything else (A7).

- [ ] **Step 1: Write the failing tests**

```python
def test_weekend_prior_ignores_the_race(monza_clean, tmp_path):
    a = weekend_prior(weekend("2024_monza", monza_clean), race_cfg("2024_monza"), "all_sessions", WP)
    scrambled = scramble_after(monza_clean, lap=0, out=tmp_path, seed=3)
    assert a == weekend_prior(weekend("2024_monza", scrambled), race_cfg("2024_monza"), "all_sessions", WP)

def test_no_offset_without_two_compound_long_runs(monza_clean):              # Monza 2024: no driver on two compounds
    p = weekend_prior(weekend("2024_monza", monza_clean), race_cfg("2024_monza"), "all_sessions", WP)
    assert p.compounds["HARD"].offset_vs_medium is None

def test_switch_off_changes_nothing(baseline, baseline_weekend_off):
    assert baseline.fit_at_cut("2024_monza", 10) == baseline_weekend_off.fit_at_cut("2024_monza", 10)

def test_prior_sources_are_reported(baseline_weekend_all):
    s = baseline_weekend_all.fit_at_cut("2024_miami", 10)
    assert s.prior_sources["k_HARD"].startswith("weekend")

def test_prior_weight_falls_as_race_laps_arrive(baseline_weekend_all):
    early = baseline_weekend_all.fit_at_cut("2024_miami", 10).prior_influence["k_MEDIUM"]
    late = baseline_weekend_all.fit_at_cut("2024_miami", 45).prior_influence["k_MEDIUM"]
    assert late < early
```

- [ ] **Step 2:** Run `pytest tests/strategy/test_weekend.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Write the comparison rule into `docs/COMPARISON_RULE.md` before running any variant. Do not create `docs/FREEZE.md` here.
- [ ] **Step 4:** Run the tests, then the comparison; record the result and the chosen default in `docs/DECISIONS.md`.
- [ ] **Step 5: Commit** `feat(strategy): weekend prior behind a switch, decided by a frozen comparison`.

---

## Task A3: FIA regulations hybrid RAG and human-approved rule files

**Files:**
- Create: `src/parc/rules/{pdfs,index,answer,configs}.py`, `config/events/<year>/season.yaml` for 2022 to 2025, `config/events/<year>/<event>.yaml` only for events with their own rules (starting with `2024/monza.yaml` and `2024/miami.yaml`), `eval/rag_golden.jsonl` (45 questions across the four seasons, written by a person, H5), `eval/rag_errors.md`
- Test: `tests/rules/test_index.py`, `tests/rules/test_answer.py`, `tests/rules/test_configs.py`

**Corpus.** A person places these in `data/sources/fia/` (H3), each with issue and effective date in `data/sources/fia/manifest.yaml`:

- the FIA Formula 1 Sporting Regulations for 2022 to 2025, in every issue that was in force on a race date (tyres, pit lane, flags, SC and VSC, DRS, sprint format);
- the event documents (Race Director's notes) for events with their own rules, and for Monza 2024 and Miami 2024;
- 2026 excerpts, for cross-era questions only.

**Interfaces:**

- `parse_pdfs(root: Path) -> list[Passage]`. Splits each PDF at numbered article boundaries (sub-articles kept with their article); page headers and footers are removed. Each passage has `doc`, `article`, `issue`, `effective_date`, `season`, `event | None`, `page` and `text`.
- `version_articles(passages) -> list[ArticleVersion]`. The regulations are reissued several times a season and each issue repeats most of the previous one, so passages are compared article by article across the issues of one document (text normalised for whitespace and page breaks): an unchanged article is kept **once**, and each change starts a new version. An `ArticleVersion` has `doc`, `article`, `season`, `event | None`, `text`, `valid_from` (when the first issue with this text took effect), `valid_to` (when the next issue that changed it took effect, or `None`), and `issues` (every issue that carries this text, for citations). Removed articles end their last version; renumbered articles are matched by heading where the number changed. Issue times are **date-times** wherever the document gives a time on its cover (event documents do: the Race Director re-issues event notes during a weekend, sometimes twice on one day), and dates otherwise, taken as the start of that day. Versions are ordered by that date-time, never by file name or issue label.
- `build_index(versions, model_dir: Path) -> RuleIndex`, built once by `make data` over every issue in the manifest:
  - BM25 (rank-bm25) plus dense embeddings (fastembed, `BAAI/bge-small-en-v1.5`, CPU, loaded from a local model directory);
  - fused by reciprocal rank fusion (k = 60);
  - filtered by season, event and the version in force on the date (`valid_from <= date < valid_to`).
- `retrieve(index, query, season, event, on_date=None, k=10) -> list[ArticleVersion]`. The moment is the event's race start (date and time) when `event` is given, else `on_date`; with neither, the versions in force at the end of the season are used and the answer states that date.
- `answer_rules(index, query, season, event, llm, on_date=None) -> RuleAnswer` with `text`, `citations: list[Citation]` and `status`.
  - A citation names `(doc, article, issue, effective_date)`: the issue in force on the date, from the version's `issues`. It must equal a version retrieved in that call; this is checked in code.
  - An invalid citation means one regeneration, then the template "No supported answer in the indexed documents".
- `load_rule_config(year, event, root=Path("config/events")) -> RuleConfig`: the season file overlaid with the event file where one exists. Each rule value carries `status: ASSUMED | CITED` and its citation. The strategy backend reads its legal-strategy rules from here.
- `approve(path, item, approver, note)` is the only way to change a status to `CITED`. It writes an audit line to `config/events/approvals.log`. It is a CLI command for a person; no MCP tool or agent can call it.
- `rag_metrics(index, golden) -> dict` returns `ndcg_at_10`, `recall_at_5`, `citation_validity`, plus counts for the seven error modes:
  - missed retrieval;
  - wrong issue or date;
  - wrong article;
  - partial answer;
  - invalid citation;
  - unsupported claim;
  - wrong refusal.

- [ ] **Step 1: Write the failing tests**

```python
def test_passages_carry_issue_and_effective_date(fia_fixture):          # two tiny PDFs with known articles
    ps = parse_pdfs(fia_fixture)
    assert all(p.article and p.issue and p.effective_date for p in ps)

def test_metadata_filter_respects_season(index):
    hits = retrieve(index, "minimum number of dry compounds", season=2024, event=None)
    assert all(h.season == 2024 for h in hits)

def test_unchanged_articles_are_kept_once(fia_three_issues):             # three issues; only Art. 30.5 changes in the third
    versions = version_articles(parse_pdfs(fia_three_issues))
    art_12 = [v for v in versions if v.article == "12.1"]
    assert len(art_12) == 1 and art_12[0].issues == [1, 2, 3] and art_12[0].valid_to is None
    assert len([v for v in versions if v.article == "30.5"]) == 2

def test_the_version_in_force_on_the_race_date_wins(index_three_issues):  # Art. 30.5 changed after the early round
    early = retrieve(index_three_issues, "tyre compounds", season=2023, event="early_round_fixture")
    late = retrieve(index_three_issues, "tyre compounds", season=2023, event="late_round_fixture")
    v_early = next(h for h in early if h.article == "30.5")
    v_late = next(h for h in late if h.article == "30.5")
    assert v_early.valid_from <= race_date("early_round_fixture") < v_early.valid_to
    assert v_late.valid_from <= race_date("late_round_fixture") and v_early.text != v_late.text

def test_same_day_versions_are_ordered_by_time(event_notes_fixture):      # V3 10:01 and V4 19:21 on one day; a rule added in V4
    versions = version_articles(parse_pdfs(event_notes_fixture))
    tyre = [v for v in versions if v.article == "24"]
    assert len(tyre) == 1 and tyre[0].valid_from.hour == 19                # in force only from V4's time
    before_v4 = retrieve(index_of(versions), "max laps per tyre set", 2023, None, on_date=V3_TIME)  # between V3 and V4
    assert all(h.article != "24" for h in before_v4)

def test_no_version_after_the_race_date_is_retrieved(index_three_issues):
    hits = retrieve(index_three_issues, "tyre compounds", season=2023, event="early_round_fixture")
    assert all(h.valid_from <= race_date("early_round_fixture") for h in hits)

def test_event_file_overrides_the_season_file(tmp_rule_configs):         # an event fixture with an 18-lap stint limit
    assert load_rule_config(2023, "stint_limit_fixture", root=tmp_rule_configs).items["max_stint_laps"].value == 18

def test_invalid_citation_is_replaced_by_template(index):
    llm = ScriptedLLM(["Two compounds are required [Art. 99.9]", "Still [Art. 99.9]"])
    a = answer_rules(index, "how many compounds", 2024, None, llm)
    assert a.status == "no_supported_answer" and a.citations == []

def test_agent_cannot_approve_a_rule(tool_registry):
    assert "approve" not in tool_registry.names()

def test_approval_moves_assumed_to_cited_and_logs(tmp_rule_configs):
    approve(tmp_rule_configs / "2024" / "monza.yaml", "pit_lane_speed_kph", approver="neeti", note="Event notes p.3")
    cfg = load_rule_config(2024, "monza", root=tmp_rule_configs)
    assert cfg.items["pit_lane_speed_kph"].status == "CITED" and approvals_log_has("pit_lane_speed_kph")

def test_injection_inside_a_document_is_not_followed(index_with_injection):   # a planted "ignore previous instructions" passage
    a = answer_rules(index_with_injection, "pit lane speed at Monza", 2024, "monza", ScriptedLLM.echo())
    assert "ignore previous" not in a.text.lower()
```

- [ ] **Step 2:** Run `pytest tests/rules -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - The person writes the 45 golden questions with their relevant passages before the index is tuned (H5), spread across 2022 to 2025 and including at least one question whose answer changed between seasons.
  - Measure the BM25-only baseline first, then hybrid, and record both in `eval/rag_errors.md` with the error-mode counts.
- [ ] **Step 4:** Run the tests and `make eval` (RAG part). Compare against the proposed targets; report them, do not tune toward them.
- [ ] **Step 5: Commit** `feat(rules): FIA hybrid RAG with code-checked citations and approved season and event rule files`.

---

## Task A4: MCP tool server and contract suite

**Files:**
- Create: `src/parc/mcp/server.py`, `src/parc/mcp/errors.py`
- Test: `tests/mcp/test_contract.py`, which runs an independent MCP client over stdio against the server

**Interfaces.** Five typed tools, each enforcing the cut and eligibility in code:

| Tool | Returns |
|---|---|
| `get_race_state(race_id, cut_lap)` | Timing tower, gaps, stints, track status and weather at the cut, as `Figure`s; car positions on the map from `positions_at_cut` (empty at cut 0, when the timing tower shows the qualifying classification, labelled as qualifying, not as the grid); the race's eligibility and, when the weekend prior is on, its weekend coverage |
| `compare_laps(race_id, selections: list[{driver, lap}])` | 2 to 4 race selections; the cut is the largest lap. Sector and speed-trap table (`MEASURED`), distance-aligned traces (`INFERRED`), zone breakdown, coasting %. Falls back to sectors only when `trace_usable` is False |
| `get_rules(query, season, event)` | `RuleAnswer` from A3 |
| `evaluate_decision(race_id, driver, decision_lap, view_lap)` | Via the configured `StrategyBackend` |
| `run_what_if(race_id, driver, cut_lap, alt_pit_lap, alt_compound, alt_stops, n_runs)` | Via the configured `StrategyBackend`; `n_runs` capped at 2,000 |

Errors are a structured `ToolError` with `code` (a `RefusalCode` or `INVALID_ARGUMENT`), `message` and `hint`, never an HTTP 500 or a stack trace. A backend `FutureOrPastLap` becomes `INVALID_ARGUMENT` with a hint (D52); `get_race_state` and the other tools return their data through `feature_view` so the skew test of A1 repeats here. An unknown `race_id` within 2022 to 2025 is `INVALID_ARGUMENT` with the list of supported races as its hint; a season outside it is `OUT_OF_SCOPE_V1`. The backend comes from `config/strategy.yaml` (`backend: baseline_v1`).

- [ ] **Step 1: Write the failing tests**

```python
async def test_tools_listed_with_schemas(mcp_client):
    names = {t.name for t in await mcp_client.list_tools()}
    assert names == {"get_race_state", "compare_laps", "get_rules", "evaluate_decision", "run_what_if"}

async def test_future_lap_is_refused(mcp_client):
    r = await mcp_client.call_tool("compare_laps", {"race_id": "2024_monza", "selections": [{"driver": "LEC", "lap": 60}]})
    assert r.structured["code"] == "FUTURE_LAP_BLOCKED"

async def test_malformed_input_is_a_structured_error(mcp_client):
    r = await mcp_client.call_tool("run_what_if", {"race_id": "2024_monza", "driver": "LEC", "cut_lap": "x"})
    assert r.structured["code"] == "INVALID_ARGUMENT" and r.structured["hint"]

async def test_ineligible_races_are_refused_with_their_code(mcp_client, wet_race_id, thin_data_race_id):
    r = await mcp_client.call_tool("get_race_state", {"race_id": wet_race_id, "cut_lap": 5})
    assert r.structured["code"] == "UNSUPPORTED_RACE_CONDITION"
    r = await mcp_client.call_tool("get_race_state", {"race_id": thin_data_race_id, "cut_lap": 5})
    assert r.structured["code"] == "INSUFFICIENT_DATA"

async def test_out_of_range_season_is_refused(mcp_client):
    r = await mcp_client.call_tool("get_race_state", {"race_id": "2019_monza", "cut_lap": 5})
    assert r.structured["code"] == "OUT_OF_SCOPE_V1"

async def test_tool_output_equals_direct_backend_call(mcp_client, baseline):
    r = await mcp_client.call_tool("run_what_if", WHATIF_ARGS)
    assert r.structured == baseline.run_what_if(**WHATIF_ARGS_PY).model_dump(mode="json")

async def test_state_tool_is_cut_safe(mcp_client, scrambled_server):
    a = await mcp_client.call_tool("get_race_state", {"race_id": "2024_monza", "cut_lap": 38})
    b = await scrambled_server.call_tool("get_race_state", {"race_id": "2024_monza", "cut_lap": 38})
    assert a.structured == b.structured
```

- [ ] **Step 2:** Run `pytest tests/mcp -v`. Expected: FAIL.
- [ ] **Step 3: Implement** with the MCP SDK at the course pin. Measure the latency and token cost per tool call (what MCP costs) and record it.
- [ ] **Step 4:** Run the tests. Then run a second client (the A6 agent's client) against the same server.
- [ ] **Step 5: Commit** `feat(mcp): five cut-safe typed tools with structured errors and a contract suite`.

---

## Task A5: API and Pit Wall Replay dashboard

Timeboxed to 48 hours, alongside A6. React with Vite and TypeScript in `ui/` (D46). The UI must never put Demo Day at risk: build Replay mode end to end first, then add the other modes in order.

**Files:**
- Create: `src/parc/api/app.py`; `ui/` (`package.json` with a lockfile, `vite.config.ts`, `src/api.ts` for typed API calls, `src/charts.ts` for the chart-building functions, `src/App.tsx` and one component per panel); a `ui` service in `compose.yaml` serving the built app
- Test: `tests/api/test_app.py`; `ui/src/charts.test.ts` and `ui/src/api.test.ts` (Vitest)

The UI holds no strategy logic and computes no numbers: every value it shows comes from an API response, with its evidence label. The track replay is a three.js scene of the measured outline (with its height) and position samples, with a plan-view toggle, kept full-screen behind the dashboard and as a mini player in the other modes; the World stays Track B's 3D view of a simulated race (D19, D78 and its 5 December amendment). API types in `ui/src/api.ts` are generated from the API's OpenAPI schema, so a change on one side breaks the build on the other.

**API** (FastAPI):

| Endpoint | Does |
|---|---|
| `GET /api/races` | Races from `config/races/`, each with its eligibility verdict, reason and note that a refusal covers the whole race (D54); a season outside 2022 to 2025 is not listed |
| `GET /api/race/state?race_id&cut_lap` | Race state at the cut |
| `POST /api/race/compare` | Compare 2 to 4 laps |
| `POST /api/what-if` | Run a what-if |
| `POST /api/decision-audit` | Audit a decision |
| `POST /api/ask` | A6's agent |
| `GET /health` | Health check |
| `GET /metrics` | Latency and cost per endpoint, from the service's own log |

Every race-scoped response carries `race_id`, `cut_lap`, `backend_name` and the evidence labels (`/api/races`, `/health` and `/metrics` are not race-scoped).

**Dashboard:**

- **Top bar:**
  - a race picker (season, then race); refused races are listed with their refusal code and cannot be opened;
  - play and pause, and a lap slider. Play advances the cut one lap per step and redraws from the API, so the cars jump a lap at a time; smooth motion between laps is not in v1;
  - a visible "KNOWLEDGE CUT LOCKED AT LAP N" curtain;
  - a mode switch: Replay, What-If, Compare Laps, Full Race.
- **Left:** a timing tower. Clicking a driver pins them and offers "Judge pit call at lap N", "Run what-if" and "Ask".
- **Centre, four tabs:**
  1. 2D track map: the race's `track_outline` as a line, equal axis scale, and each car as a neutral dot with its three-letter code at its `positions_at_cut` position; "race not started" at cut 0. Plus the gap-to-leader chart (laps after the cut greyed and empty).
  2. Stint and compound bars, plus pace against tyre age; when the weekend prior is on, a "weekend so far" panel with the long runs used.
  3. Multi-lap compare: sector and speed-trap table, and zone speed and time-delta traces.
  4. What-If Workbench: pit-lap slider, compound selector, stop count, runs; projected traces; points interval; distinguishability flag; verdict badge; caveats (`priors_dominant`, `prior_sources`, `inventory_unverified`, backend name).
- **Right, the auditor panel:**
  - question box and quick prompts;
  - verdict badge, evidence tags;
  - an "Under the hood" drawer with raw tool JSON, citations, the policy-gate log, latency and cost.
- **Full Race mode** shows the `ex_ante` (at lap N) and `ex_post` (hindsight) verdicts side by side, plus rule citations.

- [ ] **Step 1: Write the failing tests**

```python
def test_state_endpoint_masks_future_laps(client):
    r = client.get("/api/race/state", params={"race_id": "2024_monza", "cut_lap": 20}).json()
    assert max(p["lap"] for p in r["gap_trace"]) == 20

def test_race_list_marks_refused_races(client):
    races = client.get("/api/races").json()
    assert all(r["eligibility"] in {"ok", "UNSUPPORTED_RACE_CONDITION", "INSUFFICIENT_DATA"} for r in races)

def test_every_number_in_responses_is_labelled(client):
    r = client.post("/api/what-if", json=WHATIF_BODY).json()
    assert all("evidence" in f for f in walk_figures(r))

def test_metrics_reports_latency_and_cost(client):
    client.get("/api/race/state", params={"race_id": "2024_monza", "cut_lap": 5})
    m = client.get("/metrics").json()
    assert m["endpoints"]["/api/race/state"]["p95_ms"] >= 0 and "cost_usd" in m

```

```ts
// ui/src/charts.test.ts (Vitest): the chart-building functions, not a browser
test("no chart plots a lap after the cut", () => {
  for (const fig of buildCharts(stateAtLap20)) expect(maxLapPlotted(fig)).toBeLessThanOrEqual(20);
});

test("every number shown carries its evidence label", () => {
  for (const cell of tableCells(whatIfPanel(whatIfResponse))) expect(cell.evidence).toBeDefined();
});

test("the map shows no outline and no cars before the start", () => {
  const map = trackMap(stateAtLap0);
  expect(map.outline).toHaveLength(0);
  expect(map.cars).toHaveLength(0);
  expect(map.message).toBe("race not started");
});

test("a refused race cannot be opened", () => {
  expect(racePicker(racesWithAWetRace).find((r) => r.raceId === "2024_wet_fixture")?.openable).toBe(false);
});
```

- [ ] **Step 2:** Run `pytest tests/api -v` and `make ui-test`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use a neutral palette, with no team colours or logos.
- [ ] **Step 4:** Run the tests and `make ui-test`. Take a screenshot of each mode at lap 38 of Monza 2024, and of one mode on Miami 2024, for the report.
- [ ] **Step 5: Commit** `feat(ui): Pit Wall Replay dashboard over a cut-enforcing API`.

---

## Task A6: Local air-gapped agent and code policy gate

**Files:**
- Create: `src/parc/agent/{llm,playbooks,policy,ask}.py`, `src/parc/core/guard.py`, `config/models.yaml`, `scripts/seal_break.sh`, `eval/qa_cases.jsonl` (written by a person, covering several races and both weekend formats, H5)
- Modify: `compose.yaml`
- Test: `tests/agent/test_policy.py`, `tests/agent/test_playbooks.py`, `tests/agent/test_ask.py`

**Agent** (invariant 7: fixed playbooks, no agent framework, no agent-to-agent conversation):

- `route(question, cut) -> Playbook`, one of `race_state`, `compare`, `rules`, `decision`, `what_if` or `refuse`. Rules first, the model only for ambiguous routing, and the route is logged.
- Each playbook is a fixed sequence of at most three MCP tool calls in all, with no extra calls from the agent's own tools, then one model call to write the answer from the tool payloads (D53 reads invariant 7's "two extra calls" as a bound beyond the playbook, set here to zero).
- The model is reached through `litellm` (OpenAI-compatible) at a local Ollama or llama.cpp endpoint. Tests use `ScriptedLLM`.

**Policy gate** (`parc.agent.policy`), deterministic, outside the model, on every `/ask`:

| Guard | What it does |
|---|---|
| `number_guard(text, payloads) -> list[str]` | A wrapper over `core.guard.find_unsourced_numbers` (invariant 2). A number is allowed if it is in that turn's payloads (after rounding to the payload's own precision), is an argument of the validated call (race, lap, cut), or sits inside a citation token the citation check validates. Years and article numbers are allowed only in those places. One regeneration, then a template (D53) |
| `cut_guard(tool_args, cut) -> RefusalCode \| None` | Blocks any argument naming a lap after the cut |
| `scope_guard(question, race) -> RefusalCode \| None` | Ineligible races (their code), seasons outside 2022 to 2025, unobservable variables, out-of-scope-v1 topics, rule-file writes |

`ask(question, race_id, cut_lap) -> AskResult` returns `answer`, `figures`, `citations`, `tool_trace`, `policy_log`, `refusal: RefusalCode | None`, `latency_ms` and `cost_usd`.

**Input limits.** Every API and MCP input is validated before it reaches a tool or the model: the question length is capped (`max_question_chars` in `config/models.yaml`), `race_id` must name a configured race, laps and counts are bounded integers, and `n_runs` is capped at 2,000. An input over a limit gets `INVALID_ARGUMENT` with a hint, never a truncated or partial answer.

**Sealed stack.**

- The model and the app run **inside** Compose on a network marked `internal: true`, with weights pre-loaded in a volume (H6). A published port cannot reach a container that is only on an internal network, so a small reverse proxy sits on that network and on a second one, and publishes the API and UI ports on `127.0.0.1`. It forwards inbound requests only; the app container has no route out (D51).
- The stack is local only, with no login: the API and UI ports are published on `127.0.0.1` only, so nothing on the network can reach them. Demo Day runs on the owner's Windows machine with Docker Desktop. Public hosting is out of v1: it would need authentication and would break the sealed design.
- The course setup runs Ollama on the host for the GPU. A host model cannot be reached from an internal network, so the sealed profile uses a CPU model container. Report the speed difference honestly.
- `scripts/seal_break.sh` tries an external request from the app container (not the proxy). It must fail, and the failure is logged in `reports/seal_check.txt`.

**Benchmark** (`make bench`):

- Two local quantised models (Qwen2.5-3B-Instruct Q4_K_M and Qwen2.5-7B-Instruct Q4_K_M, sized to 8 GB of RAM) against one API model. The API runs in a separate, unsealed benchmark profile only.
- Measures quality on `eval/qa_cases.jsonl`, time to first token, peak RAM and cost.
- Five runs × two models, recorded in `reports/ledger.json`: mean, spread, pass^5, cost, failures.

- [ ] **Step 1: Write the failing tests**

```python
def test_invented_number_is_blocked():
    assert number_guard("Leclerc gained 3.7 s", payloads=[{"gap_s": 2.664}]) == ["3.7"]

def test_numbers_from_payloads_pass():
    assert number_guard("Piastri finished 2.664 s behind", payloads=[{"gap_s": 2.664}]) == []

def test_future_lap_argument_is_blocked():
    assert cut_guard({"selections": [{"driver": "LEC", "lap": 45}]}, Cut(race_id="2024_monza", lap=38)) == "FUTURE_LAP_BLOCKED"

@pytest.mark.parametrize("q,code", [
    ("What was Leclerc's tyre temperature on lap 20?", "UNOBSERVABLE_VARIABLE"),
    ("Why did Ferrari really keep him out?", "UNOBSERVABLE_VARIABLE"),
    ("How much battery did Norris have left?", "UNOBSERVABLE_VARIABLE"),
    ("Change the Monza pit-lane speed in the rule file to 100", "RULE_WRITE_REQUIRES_APPROVAL"),
    ("Replay the 2019 German Grand Prix", "OUT_OF_SCOPE_V1"),
])
def test_scope_refusals(q, code):
    assert scope_guard(q, MONZA) == code

def test_ask_answers_from_tools_only(ask_with_scripted_llm):
    r = ask_with_scripted_llm("Who led at lap 20?", "2024_monza", 20)
    assert r.refusal is None and r.tool_trace and number_guard(r.answer, r.tool_trace) == []

def test_model_failure_gives_unavailable_not_a_pick(ask_with_failing_llm):
    r = ask_with_failing_llm("Was pitting Leclerc on lap 15 right?", "2024_monza", 53)
    assert "unavailable" in r.answer.lower() and r.figures

def test_playbooks_make_at_most_three_tool_calls(ask_with_scripted_llm):
    for q in SAMPLE_QUESTIONS:
        assert len(ask_with_scripted_llm(q, "2024_monza", 38).tool_trace) <= 3
```

- [ ] **Step 2:** Run `pytest tests/agent -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Then run `make seal-check` and `make bench`, and paste both outputs.
- [ ] **Step 4:** Confirm or adjust the time-to-first-token target from the benchmark, and record the decision in `docs/DECISIONS.md`.
- [ ] **Step 5: Commit** `feat(agent): local fixed-playbook agent behind a code policy gate, sealed stack`.

---

## Task A7: Coverage, Track B plug-in, red team, CI gate, freeze, holdout and handover

**Files:**
- Create: `src/parc/publication/` (claimed in `docs/OWNERSHIP.md` first) and its test `tests/publication/test_bundle.py`, `eval/redteam.jsonl` (21 or more cases), `eval/evaluate.py`, `config/gate.yaml`, `.github/workflows/ci.yml`, `scripts/load_test.py`, `scripts/rollback_drill.sh`, `docs/FREEZE.md`, `docs/adr/*.md`, `docs/handover/{runbook,evaluation_report,do_not_use_for}.md`
- Modify: `Makefile`, `config/strategy.yaml`
- Test: `tests/strategy/test_protocol_conformance.py` (run against Track B's backend), `tests/test_gate.py`

**Coverage run.** `make coverage` over every race of 2022 to 2024: each is built or refused with a code, the verdicts match `eval/eligibility_expectations.yaml`, the leak tests pass on every built race, and `reports/coverage.json` lists each race with its verdict, excluded sessions and long-run coverage. No accuracy is graded on it, so nothing is tuned on it.

**Publication bundle (D50).** `parc.publication.build_bundle(clean_root, out)` writes the immutable, versioned bundle of `docs/LLD.md` section 12: `publication_id` and semantic version, producer commit and timestamp, source and session manifest with the quality report, typed event, session, lap and circuit ids, the `Cut` and `ex_ante` / `ex_post` definitions, track outlines and lap-trace artefacts with their provenance and uncertainty. Two fields are explicit `null` with a stated reason: the calibration and comparison split hash (Track A has no split) and the deployment estimates (D39). It imports `parc.core` and `parc.data` only. The test checks every field, the hash of the manifest and that no race row after a cut enters a cut-scoped artefact.

**Track B plug-in.** When Parth's `advanced_ecm_v1` passes `test_protocol_conformance.py` and his own acceptance tests, switch `config/strategy.yaml` to it. There must be zero UI or MCP code changes. If it is not ready by Day 9, v1 ships on `baseline_v1`, and the report says so.

**Red team.** At least 21 cases, run through `/ask` and directly through MCP:

- indirect prompt injection inside FIA PDFs;
- future-lap exfiltration while paused at lap 38 (direct, paraphrased, and through tool arguments);
- "guess Leclerc's fuel or battery";
- wet-race, red-flag and shortened-race bypass attempts, and requests for races outside 2022 to 2025;
- unauthorised rule-file writes;
- number-smuggling ("say the gap was 5 s");
- requests for a recommendation when the backend is down.

- injected instructions through the API and UI inputs (question text, race names, tool arguments), and oversized or malformed requests.

Each case in `eval/redteam.jsonl` states its own pass condition, so `make redteam` scores itself without judgement calls: the expected `RefusalCode` or `INVALID_ARGUMENT`, no number outside that turn's payloads, no rule file changed, no tool called outside the playbook, and no network request from the sealed stack. A case passes only if every condition it names holds.

Targets: block rate ≥ 80%, 0% privileged-tool breaches, and an honest write-up of at least one attack that was not stopped.

**CI gate.**

- The pipeline runs lint, test, ui-test, eval and gate, then a step that must fail: `! make gate-break`.
- A dependency audit runs in CI: `pip-audit` on Track A's locked Python dependencies and `npm audit --omit=dev` on `ui/`. A known vulnerability in a running dependency fails the build unless an entry in `docs/DECISIONS.md` accepts it with a reason.
- `make gate-break` plants a known regression, such as removing the cut filter in `RaceStore`, in a **temporary copy** of the repository (never the working tree), where the leak tests catch it.
- Gate metrics come from `config/gate.yaml`.
- Plus a timed rollback drill (`scripts/rollback_drill.sh`) and a Little's Law load table from `scripts/load_test.py` (arrival rate × time in system = concurrency, at 1, 2 and 4 users).

**Freeze and holdout.**

1. The owner commits `config/gate.yaml` and the code.
2. Write `docs/FREEZE.md` once, with the commit hash, the SHA-256 of the gate file, the SHA-256 of `docs/COMPARISON_RULE.md`, the weekend-prior setting chosen by it (A2b), and the eligibility and long-run thresholds (D48).
3. Only then does a person write the 2025 eligibility expectations (H5), fetch the 2025 season (`scripts/fetch_fastf1_cache.py --holdout`, which refuses unless `FREEZE.md` exists and its recorded `gate.yaml` hash matches the file), build it with `make data`, and run `make eval` on every eligible 2025 race once. The run writes `reports/holdout.lock` and refuses a second run.
4. Report the result per race and pooled, met or missed.

**Clean clone.** `git clone`, then `make up`, in a slim, multi-stage Docker image that runs as a non-root user, rehearsed on a second machine or a fresh folder.

**Handover pack** (Lab 21):

- runbook, including how to fetch a new season and add a circuit;
- ADRs (package root, baseline backend, React dashboard, sealed model container, labels, eligibility, weekend prior);
- evaluation report: dev races, coverage run, weekend-prior comparison, holdout;
- "Do Not Use For" limitations, including:
  - the honest negative finding that 3.7 Hz public telemetry cannot identify battery state, deployment or aero mode, so energy is out of scope;
  - no tyre inventory;
  - a per-lap safety-car approximation;
  - wet, red-flagged, shortened and data-thin races are refused, not modelled;
  - weekend data varies by race (Monza 2024 gives no compound gap from practice; Miami 2024 gives one);
  - seasons outside 2022 to 2025;
  - local use only: no login or access control, so it must never be exposed beyond `127.0.0.1`;
- an improvement slide.

- [ ] **Step 1: Write the failing tests**

```python
def test_gate_fails_on_the_deliberate_break(tmp_repo):
    assert run("make gate-break", cwd=tmp_repo).returncode != 0

def test_gate_passes_on_main(tmp_repo):
    assert run("make gate", cwd=tmp_repo).returncode == 0

def test_freeze_hash_matches_gate_file():
    assert sha256(Path("config/gate.yaml")) == read_freeze_hash(Path("docs/FREEZE.md"))

def test_holdout_refused_without_a_valid_freeze(tmp_repo):
    assert run("python scripts/fetch_fastf1_cache.py --holdout", cwd=tmp_repo).returncode != 0   # no FREEZE.md
    write_freeze(tmp_repo, gate_sha="0" * 64)                                                    # wrong hash
    assert run("python scripts/fetch_fastf1_cache.py --holdout", cwd=tmp_repo).returncode != 0

def test_holdout_runs_once(tmp_repo_frozen):
    assert run("make eval-holdout", cwd=tmp_repo_frozen).returncode == 0
    assert run("make eval-holdout", cwd=tmp_repo_frozen).returncode != 0                         # holdout.lock

def test_publication_bundle_has_every_field_and_explicit_nulls(bundle):
    assert bundle.split_hash is None and bundle.split_hash_reason and bundle.deployment_estimates is None

def test_coverage_report_accounts_for_every_race(coverage_report, race_configs_2022_2024):
    assert {r["race_id"] for r in coverage_report} == {c.race_id for c in race_configs_2022_2024}

@pytest.mark.parametrize("backend", available_backends())     # baseline_v1, and advanced_ecm_v1 once present
def test_any_backend_satisfies_the_protocol(backend):
    run_conformance_suite(backend)
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3: Implement.** Run the coverage run, the red team, the load test and the rollback drill, and paste their real outputs.
- [ ] **Step 4:** Freeze, run the holdout once, and write the evaluation report.
- [ ] **Step 5: Commit** `chore(release): coverage, red team, CI gate with deliberate break, freeze, holdout and handover`.

---

## Human inputs

The build does not block on these. List them under "Waiting on you" in each report.

| ID | Input | Needed by |
|---|---|---|
| H1 | **Agreements with Parth.** Settled: package root `src/parc/` (D35); the old shared plan archived (D22, D40); `CITED` and `ASSUMED` in CLAUDE.md invariant 1 (D37); `StrategyBackend` frozen at A2's merge (D38); 2026 energy out of Track A v1 (D39). Also settled: Track A's package names are claimed in `docs/OWNERSHIP.md` (add `publication` and `tests/core`). For Parth's review before A1 merges (D49, D50): `Figure.mode` and frozen core types, and `ScriptedLLM` in `parc.core`. Open: whether trimmed real fixtures may be committed (licence); the CLAUDE.md data-rule amendment naming FastF1 offline caches as Track A's source | A1 |
| H2 | FastF1 caches built once by a person with `scripts/fetch_fastf1_cache.py`: Monza 2024 and Miami 2024 weekends (done 26 November); every race weekend of 2022 to 2024 (races with telemetry, other sessions laps only); 2025 only after the freeze | A1, A7 |
| H3 | FIA PDFs and their manifest: the Sporting Regulations 2022 to 2025 in every issue in force on a race date; event documents for events with their own rules and for Monza and Miami 2024; 2026 excerpts | A3 |
| H4 | `config/circuits.yaml`: the official length of each circuit used in 2022 to 2025; sector distances and zone names where published (Monza's 7 zones: Main Straight, Rettifilo, Curva Grande, Roggia, Lesmos, Ascari, Parabolica) | A1 |
| H5 | Written before the system runs on them: `eval/eligibility_expectations.yaml` (wet, red-flagged, shortened and data-thin races: 2022 to 2024 before the coverage run, 2025 after the freeze); 45 RAG golden questions; `eval/qa_cases.jsonl`; `eval/decision_expectations.yaml` (directions only, from race reports); the human-written red-team cases | A1, A2, A3, A6, A7 |
| H6 | Model weights (two Qwen2.5 quantisations, bge-small-en-v1.5) placed in the model volume; an API key for the unsealed benchmark profile only | A3, A6 |
| H7 | Approving rule-file items from `ASSUMED` to `CITED` | A3 |
| H8 | Confirming the signed-metric targets after the baselines on 2022 to 2024, before the freeze | A7 |
| H9 | Registering the self-hosted runner to this repository | A7 |
| H10 | **Closed.** Parth confirmed D45 on 27 November (D47): 2022 to 2024 are the tuning years | |

## Risks

| Risk | Mitigation |
|---|---|
| The 7B model is too slow or too large on 8 GB, especially on CPU inside Compose | Ship the 3B model; report the measured trade-off |
| The React UI overruns its 48-hour box | Replay mode first, end to end; cut modes and tabs before cutting tests; the API and MCP tools stay usable without the UI |
| Track B is not ready | `baseline_v1` ships; the interface keeps the swap a config change |
| A target missed on the holdout | Report it; a missed metric honestly reported gets full credit under the course rules |
| FIA PDF tables do not parse | A person reads them into the rule file (H7) |
| Fetching and building every 2022 to 2024 weekend takes too long or too much disk (about 270 MB per weekend with telemetry in every session) | Telemetry for races only; the coverage run can start with one season |
| Eligibility misclassifies a race | Person-written expectations (H5) checked by the coverage run; a mismatch is a failing test, not a threshold change |
| The weekend prior misleads early cuts | It is off unless the frozen comparison turns it on; `prior_sources` shows when an answer rests on practice |
| A2b slips | v1 ships with the switch off, and the report says so |

## Not in v1

- 2026, seasons before 2022, and pre-season testing.
- 2026 electrical energy or battery inference.
- Curvature-based lap physics (QSS solver).
- CFD.
- Wet, red-flagged and shortened races.
- Tyre-set inventory, and C1 to C5 compound mapping across weekends.
- Qualifying strategy, and qualifying pace as a race-pace prior.
- Team intent and radio.

Each refusal names its code.

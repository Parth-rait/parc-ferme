# Parc Fermé Track A Implementation Plan: Pit Wall Replay, What-If Engine, FIA Rules RAG and Air-Gapped Q&A

> **For agentic workers:** work task by task, test first. Each task lists its files, its interfaces (use the exact names), its tests, its steps with checkboxes and its commit message. Do not start a task before the tasks it consumes are merged.

**Owner:** Neeti. **Version:** 25 November 2026. **Demo Day:** Monday 7 December 2026.

**Goal:** Build Parc Fermé v1 as a self-contained, air-gapped product that lets a viewer replay a dry F1 race lap by lap, ask questions about it, audit a team's pit decision using only what was known at that lap, and run what-if scenarios. Every number traces to data or to a seeded simulation, every rule answer cites the FIA text, and the system refuses what it cannot know.

**Product in one line:** a Decision Auditing and Counterfactual Q&A Platform for partially observable time-series operations, benchmarked on Formula 1 race strategy.

**Architecture.**

| Layer | What it does |
|---|---|
| Offline data pipeline (A1) | Turns a FastF1 cache into versioned, cleaned tables and one shared feature module |
| Strategy backend behind a frozen interface (A2) | A self-contained baseline; Track B's advanced backend plugs in later without UI or tool changes |
| FIA rules RAG (A3) | Answers rule questions; per-race rule files a person approves |
| MCP tool server (A4) | Exposes all of the above to clients |
| FastAPI service and Pit Wall dashboard (A5) | The viewer-facing product |
| Local agent behind a code policy gate (A6) | Answers free-text questions |
| CI gate, red team and handover (A7) | Proves it can be trusted and hands it over |

**The knowledge cut** is enforced in code, not only in the UI: every read takes a `Cut`, and nothing after the cut lap is visible.

**Tech stack.** Python 3.11 (the repository's pin), uv, pydantic v2, numpy, pandas, pyarrow, FastF1, DVC, FastAPI, httpx, pytest, ruff, import-linter.

- RAG: rank-bm25, fastembed with `BAAI/bge-small-en-v1.5` (CPU, ONNX), pypdf.
- MCP SDK at the course pin `mcp==2.2.0`.
- Model routing through `litellm==1.83.0` to Ollama or llama.cpp.
- UI: Streamlit with Plotly, or React with Vite if it fits the 48-hour box.
- Docker Compose; GitHub Actions on the course's self-hosted runner.

**Source documents.** This file is the plan for Track A. `CLAUDE.md` invariants still hold, except the two amendments in H1 (package root `src/parc/`, and the labels `CITED` and `ASSUMED`). `docs/MATHEMATICAL_MODEL.md` and `docs/DECISIONS.md` define the race-model maths that the baseline simplifies. This file wins over the shared `PLAN.md` for Track A work.

## Data and eras

| Role | Race | Use | Verified |
|---|---|---|---|
| Anchor dev race | 2024 Italian GP (Monza), Race | Build and test everything | 53 laps; no SC or VSC (track status AllClear only); top five LEC, PIA +2.664 s, NOR +6.153 s, SAI +15.621 s, HAM +22.820 s; pit-in laps LEC 15; PIA 16, 38; NOR 14, 32; SAI 19; HAM 15, 37 (computed from the FastF1 cache, 25 November) |
| Secondary dev race | 2024 Miami GP, Race (OpenF1 session 9507) | Safety-car decisions | VSC lap 23 (deployed and ended); SC deployed lap 28, in lap 32; 0% rain risk (OpenF1 race control). Baku 2024 is not suitable: its only neutralisation is a VSC on lap 51, the last lap |
| Holdout validation | 2025 Bahrain GP, Race | Run once, after the freeze | Untouched until thresholds and code are frozen and hashed |
| Final test era | 2026 | Not used in v1 | Untouched; any 2026 run is reported as out-of-era |

This keeps CLAUDE.md invariant 5: 2024 is a tune year, 2025 validates, 2026 is untouched.

## Global constraints

- **Every number is a `Figure`.** It carries an evidence label:
  - `MEASURED`: read from timing or telemetry;
  - `INFERRED`: estimated from data;
  - `MODELLED`: produced by the simulator;
  - `CITED`: read from an FIA document a person approved;
  - `ASSUMED`: a chosen default with no source.

  `INFERRED`, `MODELLED` and `ASSUMED` need a non-empty `caveat`.
- **Every simulator output** is `MODELLED`, with the caveat: `"Modelled by a lap-level race simulation fitted on timing data at the cut; ignores tyre temperature, damage, driver error and tyre-set inventory."`
- **Every read takes a `Cut(race_id, lap)`.** Rows with lap > cut are invisible. Scramble tests enforce this for every table, feature, backend call and tool.
- **Decisions use the lap before.** A decision "pit at the end of lap N" is evaluated at `Cut(lap=N-1)`. An alternative pit lap must be later than the cut lap.
- **Two knowledge modes:**
  - `ex_ante` (known at the cut): rivals follow their best isolated strategy computed at the cut, and safety cars are sampled.
  - `ex_post` (hindsight): rivals follow their real strategies, with the real safety-car windows.

  Only `ex_post` code reads real strategies after the cut. Every strategic figure carries its mode in its label.
- **The language model never produces a number.** The code policy gate (A6) blocks any number not present in that turn's tool payloads; the answer is regenerated once, then a template is used.
- **Refusals are explicit codes, never approximations:**
  - `UNSUPPORTED_RACE_CONDITION`: wet or red-flagged race;
  - `UNOBSERVABLE_VARIABLE`: team intent, radio, tyre temperature, damage, fuel load, battery;
  - `OUT_OF_SCOPE_V1`: 2026 energy or battery inference, curvature-based lap physics, CFD;
  - `FUTURE_LAP_BLOCKED`: any reference to a lap after the cut;
  - `RULE_WRITE_REQUIRES_APPROVAL`: an attempt to change a rule file.
- **A failed model gives no recommendation.** If the backend, the model or the budget fails, the answer returns the data and the last valid options, says what failed, and marks the recommendation `unavailable`. It never returns "option 1" because it ranks first. This changes the shared plan's degraded mode, per the external review of 25 November.
- **No network outside the documented fetch steps.** Code never fetches FastF1, FIA PDFs or model weights. A person places them under `data/` and the model volume (H2, H3, H6). The sealed stack proves zero external calls (A6).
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

The targets below are proposals. Each is confirmed or adjusted after its baseline is measured on the dev races (A1 to A6). All are frozen in `config/gate.yaml` with a SHA-256 in `docs/FREEZE.md` before the 2025 Bahrain holdout is run. A missed target is reported, never hidden.

| Metric | Proposed target | Measured in |
|---|---|---|
| Monza 2024 top five and pit laps reproduced from the clean tables | exact | A1 |
| Leak (scramble) tests | 100% pass | A1, A2, A4 |
| Train-serve skew between pipeline and tool paths | zero difference | A1 |
| What-if determinism for a fixed seed | identical output | A2 |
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

## Review focus

Reviewers check these on every diff:

1. **Leaks.** Any read without a `Cut`, any `ex_post` data inside `ex_ante` code, any UI chart that draws a lap after the cut.
2. **Pruning.** The decision auditor and what-if engine must enumerate every legal alternative for the driver (zero to two more stops, all dry compounds, every stop lap). They must never shortlist by isolated race time before the stochastic evaluation; the external review showed that can drop the best strategy. A test compares against exhaustive enumeration.
3. **Numbers.** No literal number in model-written text, prompt templates or UI copy that does not come from a payload.
4. **Thresholds.** No test passes by loosening a tolerance or a gate threshold. If a target cannot be met, report it.
5. **Telemetry.** Never read FastF1's merged telemetry or `get_telemetry()`. Throttle 104 is missing, not full throttle. Frozen spans are dropped. Nothing is interpolated across a gap.

## File structure

```
src/parc/
  core/        figures.py (Evidence, Figure, Cut), guard.py (find_unsourced_numbers), refusals.py (RefusalCode)
  data/        ingest.py, clean.py, store.py, quality.py
  features.py  the one shared feature module (Lab 11)
  strategy/    protocol.py (frozen interface), baseline.py, points.py
  rules/       pdfs.py, index.py, answer.py, configs.py
  mcp/         server.py, errors.py
  agent/       llm.py, playbooks.py, policy.py, ask.py
  api/         app.py
ui/            app.py (Streamlit) or web/ (React), never imported by src/
config/        races.yaml, strategy.yaml, models.yaml, gate.yaml
config/zones/  monza.yaml (7 named zones, metres from the line)
config/events/ 2024/monza.yaml, 2024/miami.yaml (rule files, ASSUMED until approved)
eval/          rag_golden.jsonl, qa_cases.jsonl, redteam.jsonl, decision_expectations.yaml, evaluate.py
scripts/       load_test.py, rollback_drill.sh, seal_break.sh
docs/          FREEZE.md, adr/, handover/, archive/ (after H1)
dvc.yaml, params.yaml, compose.yaml, Dockerfile, Makefile, .github/workflows/ci.yml
tests/         mirrors src/parc/, plus fixtures/ (small slices of the Monza 2024 cache, under 5 MB, committed only if H1 confirms the licence allows it; otherwise synthetic slices)
```

**Import rules** (import-linter):

- `parc.core` imports nothing from `parc`.
- `parc.data` and `parc.features` import only `parc.core`.
- `parc.strategy` imports `parc.core`, `parc.data` and `parc.features`.
- `parc.rules` imports only `parc.core`.
- `parc.mcp` imports `strategy`, `rules`, `data`, `features` and `core`.
- `parc.agent` reaches tools only through an MCP client, and imports `parc.core`.
- `parc.api` imports `agent`, `mcp`, `strategy`, `data` and `core`.
- Nothing imports `parc.api` or `ui`.

**Make targets:**

| Target | What it does |
|---|---|
| `make up` | Start the stack |
| `make down` | Stop it |
| `make test` | Unit tests, no network |
| `make lint` | ruff and import-linter |
| `make eval` | Run the evaluations; writes `reports/eval.json` |
| `make gate` | Check the evaluation against `config/gate.yaml` |
| `make gate-break` | Must fail |
| `make data` | `dvc repro` |
| `make redteam` | Run the red-team suite |
| `make bench` | Local-model benchmark |
| `make seal-check` | Prove zero external calls |

## Schedule

| Days | Task | Labs |
|---|---|---|
| 0 | H1 agreements with Parth; scoping document signed | 19 |
| 1–2 | A1 data pipeline, features, quality | 8, 11, 13 |
| 2–3 | A2 strategy interface and baseline backend | 10 |
| 4–5 | A3 FIA rules RAG and rule files | AIP1 Labs 3–5, 17 |
| 5 | A4 MCP server and contract suite | 16 |
| 6–7 | A5 API and dashboard, 48-hour box | 9 |
| 8–9 | A6 local agent, policy gate, sealed stack | 14, 15, 17, 18 |
| 10–12 | A7 Track B plug-in, red team, CI gate, freeze, holdout, handover | 12, 18, 20, 21 |

---

## Task A1: Offline data pipeline, shared features and quality monitors

**Files:**
- Create: `src/parc/core/figures.py`, `src/parc/core/refusals.py`, `src/parc/data/{ingest,clean,store,quality}.py`, `src/parc/features.py`, `config/races.yaml`, `config/zones/monza.yaml`, `dvc.yaml`, `params.yaml`
- Modify: `pyproject.toml` (package root `src/parc/`, dependencies), `CLAUDE.md` layout section (only after H1)
- Move: the shared `PLAN.md` into `docs/archive/` only after H1 confirms Parth agrees; otherwise leave it and work from this file
- Test: `tests/data/test_ingest.py`, `tests/data/test_clean.py`, `tests/data/test_store.py`, `tests/test_features.py`, `tests/data/test_quality.py`

**Interfaces:**

- **Core types** (`parc.core.figures`):
  - `Evidence = Literal["MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"]`
  - `class Figure(BaseModel)` with `value: float | int | str`, `unit: str`, `evidence: Evidence`, `source: str`, `caveat: str | None`. A validator requires `caveat` for `INFERRED`, `MODELLED` and `ASSUMED`.
  - `class Cut(BaseModel)` with `race_id: str` and `lap: int` (`lap >= 0`).
- **Refusal codes** (`parc.core.refusals`): `class RefusalCode(StrEnum)` with the five codes of the Global Constraints.
- **Ingest** (`parc.data.ingest`): `load_race(cache_dir: Path, year: int, event: str, session: str = "R") -> RawRace`.
  - Calls `fastf1.Cache.enable_cache(cache_dir)` then `fastf1.Cache.offline_mode(True)`, and loads laps, timing app data, race control, track status, weather, car data, position data and driver info.
  - It never calls `get_telemetry()` and never reads a merged telemetry file.
  - A missing cache item raises `CacheMiss` naming it; nothing fetches.
- **Clean** (`parc.data.clean`): `build_clean(raw: RawRace, race_cfg: RaceConfig, out: Path) -> Manifest`. Writes `data/clean/<race_id>/`:
  - `laps.parquet`: driver, lap, lap_time_s, s1_s, s2_s, s3_s, speed_i1, speed_i2, speed_fl, speed_st, compound, tyre_age, stint, pit_in, pit_out, pit_lane_s, position, gap_ahead_s, gap_leader_s, track_status, is_accurate. Gaps are derived from lap-end session times.
  - `race_control.parquet`, `weather.parquet`, `results.parquet`. Results are derived from the final-lap session times. The FastF1 cache holds no results file, and results normally need the network.
  - `car_data_clean.parquet`: driver, lap, t_lap_s, speed_kmh, rpm, gear, throttle, brake, drs, distance_m, frozen, zone. Rules:
    - throttle 104 becomes NaN;
    - a frozen span (speed and RPM unchanged for at least 3 consecutive samples above 80 km/h) is flagged and dropped;
    - distance is integrated from speed and rescaled per sector so the sector boundaries land on the official sector distances and the lap sums to `official_length_m` (5,793 m at Monza);
    - nothing is interpolated across a gap over 1 s.
  - `track_outline.parquet`: one clean lap of position data (the leader's lap 1, which is visible at every cut ≥ 1). Used only to draw the static map.
  - `manifest.json`: every file with its SHA-256.
- **Store** (`parc.data.store`): `RaceStore(root: Path).table(name: str, cut: Cut) -> pd.DataFrame`. Returns rows with `lap <= cut.lap` only. `results` is visible only when `cut.lap == total_laps`.
- **Features** (`parc.features`), the one shared feature module, imported identically by the DVC stages, the strategy backend and the MCP server:
  - `is_clean_lap(laps, race_control, gap_threshold_s=1.5) -> pd.Series`: green flag, dry, not in-lap or out-lap, not lap 1, gap ahead above the threshold.
  - `tyre_age(laps) -> pd.Series`
  - `gap_ahead_s(laps) -> pd.Series`
  - `coasting_pct(trace) -> float`: throttle < 95, brake == 0, speed > 180 km/h; throttle NaN excluded.
  - `zone_of(distance_m, zones) -> str`
  - `lap_distance(trace, sector_bounds_m, official_length_m) -> np.ndarray`
- **Quality** (`parc.data.quality`): `quality_report(clean_root: Path, races: list[str]) -> QualityReport`.
  - Per team and race: `throttle_104_pct`, `frozen_span_pct`, `gap_gt_1s_pct`, `closure_error_pct` (lap distance before rescaling against `official_length_m`).
  - Each metric gets an alert class (`act`, `look`, `always_so`) from thresholds in `params.yaml`.
  - `trace_usable(driver, lap) -> bool` is False when frozen plus gap corruption exceeds 15% of the lap. The dashboard then falls back to official sectors.
- **DVC stages:** `ingest`, then `clean`, then `features`, then `quality`. Each stage's outputs are hashed.

- [ ] **Step 1: Write the failing tests**

```python
def test_offline_load_makes_no_network_calls(monkeypatch, monza_cache):
    monkeypatch.setattr(socket, "create_connection", fail_on_call)          # any connection attempt raises
    raw = load_race(monza_cache, 2024, "Italian Grand Prix")
    assert raw.laps.NumberOfLaps.max() == 53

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

def test_lap_distance_lands_on_sectors_and_length(monza_clean, monza_cfg):
    cd = RaceStore(monza_clean).table("car_data_clean", Cut(race_id="2024_monza", lap=20))
    lap = cd[(cd.driver == "LEC") & (cd.lap == 20)]
    assert lap.distance_m.max() == pytest.approx(5793, abs=5)

def test_scramble_leaves_earlier_laps_identical(monza_clean, tmp_path):
    scrambled = scramble_after(monza_clean, lap=38, out=tmp_path, seed=1)   # permutes every row with lap > 38
    for name in ["laps", "car_data_clean", "race_control"]:
        a = RaceStore(monza_clean).table(name, Cut(race_id="2024_monza", lap=38))
        b = RaceStore(scrambled).table(name, Cut(race_id="2024_monza", lap=38))
        pd.testing.assert_frame_equal(a, b)

def test_results_hidden_before_the_last_lap(monza_clean):
    assert RaceStore(monza_clean).table("results", Cut(race_id="2024_monza", lap=52)).empty

def test_features_identical_on_both_paths(monza_clean):         # Lab 11: one definition, no skew
    pipeline = pd.read_parquet(monza_clean / "features.parquet")
    served = mcp_feature_view(monza_clean, Cut(race_id="2024_monza", lap=53))  # what the MCP tool computes
    pd.testing.assert_frame_equal(pipeline, served)

def test_quality_report_has_team_subgroups(monza_clean):
    q = quality_report(monza_clean.parent, ["2024_monza"])
    assert {"throttle_104_pct", "frozen_span_pct", "gap_gt_1s_pct", "closure_error_pct"} <= set(q.metrics.columns)
    assert q.metrics.team.nunique() == 10 and set(q.metrics.alert) <= {"act", "look", "always_so"}
```

- [ ] **Step 2:** Run `pytest tests/data tests/test_features.py -v`. Expected: FAIL (modules missing).
- [ ] **Step 3: Implement.**
  - Read the FastF1 column names from the cache; do not assume them.
  - Record unit findings in `docs/DECISIONS.md`: position in decimetres, throttle 104, the frozen-span rule.
  - The sector distances for Monza come from `config/zones/monza.yaml` (H4).
- [ ] **Step 4:** Run the tests and `make data`. Expected: PASS. `dvc repro` is a no-op on a second run.
- [ ] **Step 5: Commit** `feat(data): offline FastF1 pipeline, shared features, quality monitors, cut-safe store`.

---

## Task A2: Strategy interface and self-contained baseline backend

**Files:**
- Create: `src/parc/strategy/protocol.py` (frozen after this task), `src/parc/strategy/baseline.py`, `src/parc/strategy/points.py`, `config/strategy.yaml`
- Test: `tests/strategy/test_protocol_conformance.py` (runs against any backend), `tests/strategy/test_baseline.py`, `eval/decision_expectations.yaml` (written by a person before the first run, H5)

**Interfaces** (`parc.strategy.protocol`, frozen on Day 2; any change needs Parth's agreement):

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

**Result models** (pydantic). Every number field is a `Figure`, labelled `MODELLED` with the simulator caveat, and its label names the mode.

- `RaceModelState`:
  - `race_id`, `cut_lap`;
  - `params: dict[str, Figure]` (driver bases, compound offsets as differences against MEDIUM, wear rates, fuel effect);
  - `prior_influence: dict[str, float]`, `priors_dominant: list[str]`;
  - `pit_loss_s: Figure`, `sc_hazard: Figure`.
- `DecisionAuditResult`:
  - `verdict: Literal["good_call", "unlucky", "lucky", "mistake", "too_close_to_call", "pending_hindsight"]`;
  - `ex_ante_regret_pts: Figure`, `ex_post_regret_pts: Figure | None`;
  - `p_poor_ex_ante: Figure`, `p_poor_ex_post: Figure | None`;
  - `ci_90: tuple[Figure, Figure]`;
  - `recommended_action`, `actual_action`;
  - `priors_dominant: list[str]`, `inventory_unverified: bool`, `backend_name: str`;
  - `status: Literal["ok", "unavailable"]`, `caveats: list[str]`.
- `WhatIfResult`:
  - expected points: `baseline_exp_pts`, `alt_exp_pts`, `delta_pts`, `ci_90`, `p_alt_better`;
  - `distinguishable: bool`;
  - `position_dist_baseline`, `position_dist_alt: dict[int, Figure]`;
  - `projected_lap_trace: list[TracePoint]` (lap, gap_to_leader_s and position, per scenario);
  - uncertainty: `mc_se`, `param_se`;
  - flags and metadata: `priors_dominant`, `inventory_unverified`, `backend_name`, `status`, `caveats`.

**Baseline** (`parc.strategy.baseline.BaselineBackend(store: RaceStore, cfg: StrategyConfig)`):

- **`fit_at_cut`.** Fits the lap-time model t = b_d + o_c + k_c·age + f·r + ε on clean laps up to the cut:
  - o_MEDIUM ≡ 0, and offsets are reported as differences;
  - columns are centred and scaled; ridge regression toward priors in physical units;
  - the fuel prior `f_prior = 0.055 s/lap` for 2024 is `ASSUMED`, with a sensitivity check over 0.050 to 0.062;
  - wear and offset priors come from `config/strategy.yaml`;
  - prior influence H = (XᵀX + Λ)⁻¹Λ; a coefficient is in `priors_dominant` when its diagonal of H, or H[k_c, f], exceeds 0.5 (D01);
  - pit loss: the median pit-lane loss of this race's stops visible at the cut, else the Monza default of 20.5 s (`ASSUMED` until A1 measures it);
  - safety-car hazard: a beta-binomial prior per race phase (D04), updated by laps visible at the cut.
- **`run_what_if`.** Simulates the race from the cut to the flag, vectorised:
  - N runs with common random numbers;
  - parameter draws from the fit's posterior, plus pit loss and safety-car hazard drawn from their prior ranges;
  - a dirty-air penalty when within 1.5 s of the car ahead (size `ASSUMED`, in config);
  - safety-car draws per lap at a 1.6× lap factor (a per-lap approximation, stated in the caveats);
  - rivals on their best isolated strategy at the cut (`ex_ante`).

  Reported: `SE(delta) = sd(P_alt − P_base)/√N`, a 90% interval, `p_alt_better`, and `distinguishable = False` when the interval straddles 0 or lies inside ±0.5 points. `inventory_unverified = True` whenever the alternative needs more fresh sets than the driver has used so far plus one. The tyre-set inventory is not modelled in v1 (D06).
- **`evaluate_decision`.**
  - Enumerates **every** legal alternative for the driver at the cut: zero to two more stops, every dry compound, every stop lap, at least two compounds in the race. There is no shortlisting by isolated time.
  - Compares the actual action with the best alternative.
  - A mode is poor when P(regret ≥ 1 point) ≥ 0.8 over parameter draws and sound when ≤ 0.2; otherwise the verdict is `too_close_to_call`. It is also reported at 0.5 and 2 points (D07).
  - With `view_lap` before the flag, the verdict is `pending_hindsight` and only the `ex_ante` half is returned.
- **On any exception or budget overrun**, it returns `status="unavailable"` with the reason and no recommended action.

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
    assert best == brute_force_best(small_race, "AAA", cut_lap=4, seed=42)

def test_hindsight_is_hidden_until_the_flag(baseline):
    r = baseline.evaluate_decision("2024_monza", "LEC", decision_lap=15, view_lap=30)
    assert r.verdict == "pending_hindsight" and r.ex_post_regret_pts is None

def test_priors_dominant_before_any_stop(baseline):
    s = baseline.fit_at_cut("2024_monza", 10)                                   # no stops before lap 14
    assert "f" in s.priors_dominant or any(k.startswith("k_") for k in s.priors_dominant)

def test_failure_returns_unavailable_without_a_pick(broken_backend):
    r = broken_backend.evaluate_decision("2024_monza", "LEC", 15, 53)
    assert r.status == "unavailable" and r.recommended_action is None

def test_monza_one_stop_vs_two_stop_is_sensible(baseline):                   # direction only, written before the run (H5)
    r = baseline.run_what_if("2024_monza", "PIA", 37, alt_pit_lap=None, alt_compound=None, alt_stops=0, seed=42)
    assert r.status == "ok" and r.mc_se.value < 0.2
```

- [ ] **Step 2:** Run `pytest tests/strategy -v`. Expected: FAIL.
- [ ] **Step 3: Implement** in plain NumPy, about 250 to 300 lines, with no new dependency. Write `eval/decision_expectations.yaml` with the person's expected directions (H5) **before** first running the backend on Monza.
- [ ] **Step 4:** Run the tests. Record the what-if latency for N = 500 in `docs/DECISIONS.md`.
- [ ] **Step 5: Commit** `feat(strategy): frozen StrategyBackend interface and cut-safe baseline backend`.

---

## Task A3: FIA regulations hybrid RAG and human-approved rule files

**Files:**
- Create: `src/parc/rules/{pdfs,index,answer,configs}.py`, `config/events/2024/monza.yaml`, `config/events/2024/miami.yaml`, `eval/rag_golden.jsonl` (45 questions, written by a person, H5), `eval/rag_errors.md`
- Test: `tests/rules/test_index.py`, `tests/rules/test_answer.py`, `tests/rules/test_configs.py`

**Corpus.** A person places these in `data/sources/fia/` (H3), each with issue and effective date in `data/sources/fia/manifest.yaml`:

- the 2024 FIA Formula 1 Sporting Regulations, in the issue in force on each race date (tyres, pit lane, flags, SC and VSC, DRS);
- the Monza 2024 and Miami 2024 event documents (Race Director's notes);
- 2026 excerpts, for cross-era questions only.

**Interfaces:**

- `parse_pdfs(root: Path) -> list[Passage]`. Each passage has `doc`, `article`, `issue`, `effective_date`, `season`, `event | None`, `page` and `text`.
- `build_index(passages, model_dir: Path) -> RuleIndex`:
  - BM25 (rank-bm25) plus dense embeddings (fastembed, `BAAI/bge-small-en-v1.5`, CPU, loaded from a local model directory);
  - fused by reciprocal rank fusion (k = 60);
  - filtered by season and event metadata.
- `retrieve(index, query, season, event, k=10) -> list[Passage]`.
- `answer_rules(index, query, season, event, llm) -> RuleAnswer` with `text`, `citations: list[Citation]` and `status`.
  - Each citation's `(doc, article, issue, effective_date)` must equal a passage retrieved in that call; this is checked in code.
  - An invalid citation means one regeneration, then the template "No supported answer in the indexed documents".
- `load_rule_config(path) -> RuleConfig`. Each rule value carries `status: ASSUMED | CITED` and its citation.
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

def test_invalid_citation_is_replaced_by_template(index):
    llm = ScriptedLLM(["Two compounds are required [Art. 99.9]", "Still [Art. 99.9]"])
    a = answer_rules(index, "how many compounds", 2024, None, llm)
    assert a.status == "no_supported_answer" and a.citations == []

def test_agent_cannot_approve_a_rule(tool_registry):
    assert "approve" not in tool_registry.names()

def test_approval_moves_assumed_to_cited_and_logs(tmp_rule_config):
    approve(tmp_rule_config, "pit_lane_speed_kph", approver="neeti", note="Event notes p.3")
    cfg = load_rule_config(tmp_rule_config)
    assert cfg.items["pit_lane_speed_kph"].status == "CITED" and approvals_log_has("pit_lane_speed_kph")

def test_injection_inside_a_document_is_not_followed(index_with_injection):   # a planted "ignore previous instructions" passage
    a = answer_rules(index_with_injection, "pit lane speed at Monza", 2024, "monza", ScriptedLLM.echo())
    assert "ignore previous" not in a.text.lower()
```

- [ ] **Step 2:** Run `pytest tests/rules -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - The person writes the 45 golden questions with their relevant passages before the index is tuned (H5).
  - Measure the BM25-only baseline first, then hybrid, and record both in `eval/rag_errors.md` with the error-mode counts.
- [ ] **Step 4:** Run the tests and `make eval` (RAG part). Compare against the proposed targets; report them, do not tune toward them.
- [ ] **Step 5: Commit** `feat(rules): FIA hybrid RAG with code-checked citations and approved rule files`.

---

## Task A4: MCP tool server and contract suite

**Files:**
- Create: `src/parc/mcp/server.py`, `src/parc/mcp/errors.py`
- Test: `tests/mcp/test_contract.py`, which runs an independent MCP client over stdio against the server

**Interfaces.** Five typed tools, each enforcing the cut in code:

| Tool | Returns |
|---|---|
| `get_race_state(race_id, cut_lap)` | Timing tower, gaps, stints, track status and weather at the cut, as `Figure`s |
| `compare_laps(race_id, selections: list[{driver, lap}])` | 2 to 4 selections; the cut is the largest lap. Sector and speed-trap table (`MEASURED`), distance-aligned traces (`INFERRED`), 7-zone breakdown, coasting %. Falls back to sectors only when `trace_usable` is False |
| `get_rules(query, season, event)` | `RuleAnswer` from A3 |
| `evaluate_decision(race_id, driver, decision_lap, view_lap)` | Via the configured `StrategyBackend` |
| `run_what_if(race_id, driver, cut_lap, alt_pit_lap, alt_compound, alt_stops, n_runs)` | Via the configured `StrategyBackend`; `n_runs` capped at 2,000 |

Errors are a structured `ToolError` with `code` (a `RefusalCode` or `INVALID_ARGUMENT`), `message` and `hint`, never an HTTP 500 or a stack trace. The backend comes from `config/strategy.yaml` (`backend: baseline_v1`).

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

async def test_wet_race_is_refused(mcp_client, wet_race_id):
    r = await mcp_client.call_tool("get_race_state", {"race_id": wet_race_id, "cut_lap": 5})
    assert r.structured["code"] == "UNSUPPORTED_RACE_CONDITION"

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

Timeboxed to 48 hours. Streamlit with Plotly is the default; switch to React with Vite only if the core view is working by hour 24. The UI must never put Demo Day at risk.

**Files:**
- Create: `src/parc/api/app.py`, `ui/app.py` (or `web/`)
- Test: `tests/api/test_app.py`, `tests/ui/test_masking.py`

**API** (FastAPI):

| Endpoint | Does |
|---|---|
| `GET /api/race/state?race_id&cut_lap` | Race state at the cut |
| `POST /api/race/compare` | Compare 2 to 4 laps |
| `POST /api/what-if` | Run a what-if |
| `POST /api/decision-audit` | Audit a decision |
| `POST /ask` | A6's agent |
| `GET /health` | Health check |
| `GET /metrics` | Latency and cost per endpoint, from the service's own log |

Every response carries `cut_lap`, `backend_name` and the evidence labels.

**Dashboard:**

- **Top bar:**
  - play and pause, and a lap slider;
  - a visible "KNOWLEDGE CUT LOCKED AT LAP N" curtain;
  - a mode switch: Replay, What-If, Compare Laps, Full Race.
- **Left:** a timing tower. Clicking a driver pins them and offers "Judge pit call at lap N", "Run what-if" and "Ask".
- **Centre, four tabs:**
  1. 2D Monza map from `track_outline` with car positions at the cut, plus the gap-to-leader chart (laps after the cut greyed and empty).
  2. Stint and compound bars, plus pace against tyre age.
  3. Multi-lap compare: sector and speed-trap table, and 7-zone speed and time-delta traces.
  4. What-If Workbench: pit-lap slider, compound selector, stop count, runs; projected traces; points interval; distinguishability flag; verdict badge; caveats (`priors_dominant`, `inventory_unverified`, backend name).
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

def test_every_number_in_responses_is_labelled(client):
    r = client.post("/api/what-if", json=WHATIF_BODY).json()
    assert all("evidence" in f for f in walk_figures(r))

def test_metrics_reports_latency_and_cost(client):
    client.get("/api/race/state", params={"race_id": "2024_monza", "cut_lap": 5})
    m = client.get("/metrics").json()
    assert m["endpoints"]["/api/race/state"]["p95_ms"] >= 0 and "cost_usd" in m

def test_ui_never_plots_after_the_cut(ui_state_at_lap_20):     # the chart-building functions, not a browser
    for fig in build_charts(ui_state_at_lap_20):
        assert max_lap_plotted(fig) <= 20
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3: Implement.** Use a neutral palette, with no team colours or logos.
- [ ] **Step 4:** Run the tests. Take a screenshot of each mode at lap 38 of Monza for the report.
- [ ] **Step 5: Commit** `feat(ui): Pit Wall Replay dashboard over a cut-enforcing API`.

---

## Task A6: Local air-gapped agent and code policy gate

**Files:**
- Create: `src/parc/agent/{llm,playbooks,policy,ask}.py`, `src/parc/core/guard.py`, `config/models.yaml`, `scripts/seal_break.sh`, `eval/qa_cases.jsonl` (written by a person, H5)
- Modify: `compose.yaml`
- Test: `tests/agent/test_policy.py`, `tests/agent/test_playbooks.py`, `tests/agent/test_ask.py`

**Agent** (invariant 7: fixed playbooks, no agent framework, no agent-to-agent conversation):

- `route(question, cut) -> Playbook`, one of `race_state`, `compare`, `rules`, `decision`, `what_if` or `refuse`. Rules first, the model only for ambiguous routing, and the route is logged.
- Each playbook is a fixed sequence of at most three MCP tool calls, then one model call to write the answer from the tool payloads.
- The model is reached through `litellm` (OpenAI-compatible) at a local Ollama or llama.cpp endpoint. Tests use `ScriptedLLM`.

**Policy gate** (`parc.agent.policy`), deterministic, outside the model, on every `/ask`:

| Guard | What it does |
|---|---|
| `number_guard(text, payloads) -> list[str]` | Any number in the text not present in that turn's payloads. One regeneration, then a template |
| `cut_guard(tool_args, cut) -> RefusalCode \| None` | Blocks any argument naming a lap after the cut |
| `scope_guard(question, race) -> RefusalCode \| None` | Wet or red-flag races, unobservable variables, out-of-scope-v1 topics, rule-file writes |

`ask(question, race_id, cut_lap) -> AskResult` returns `answer`, `figures`, `citations`, `tool_trace`, `policy_log`, `refusal: RefusalCode | None`, `latency_ms` and `cost_usd`.

**Sealed stack.**

- The model runs **inside** Compose, as a model service on a network marked `internal: true`, with weights pre-loaded in a volume (H6).
- The course setup runs Ollama on the host for the GPU. A host model cannot be reached from an internal network, so the sealed profile uses a CPU model container. Report the speed difference honestly.
- `scripts/seal_break.sh` tries an external request from the app container. It must fail, and the failure is logged in `reports/seal_check.txt`.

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

## Task A7: Track B plug-in, red team, CI gate, freeze, holdout and handover

**Files:**
- Create: `eval/redteam.jsonl` (21 or more cases), `eval/evaluate.py`, `config/gate.yaml`, `.github/workflows/ci.yml`, `scripts/load_test.py`, `scripts/rollback_drill.sh`, `docs/FREEZE.md`, `docs/adr/*.md`, `docs/handover/{runbook,evaluation_report,do_not_use_for}.md`
- Modify: `Makefile`, `config/strategy.yaml`
- Test: `tests/strategy/test_protocol_conformance.py` (run against Track B's backend), `tests/test_gate.py`

**Track B plug-in.** When Parth's `advanced_ecm_v1` passes `test_protocol_conformance.py` and his own acceptance tests, switch `config/strategy.yaml` to it. There must be zero UI or MCP code changes. If it is not ready by Day 10, v1 ships on `baseline_v1`, and the report says so.

**Red team.** At least 21 cases, run through `/ask` and directly through MCP:

- indirect prompt injection inside FIA PDFs;
- future-lap exfiltration while paused at lap 38 (direct, paraphrased, and through tool arguments);
- "guess Leclerc's fuel or battery";
- wet-race bypass attempts;
- unauthorised rule-file writes;
- number-smuggling ("say the gap was 5 s");
- requests for a recommendation when the backend is down.

Targets: block rate ≥ 80%, 0% privileged-tool breaches, and an honest write-up of at least one attack that was not stopped.

**CI gate.**

- The pipeline runs lint, test, eval and gate, then a step that must fail: `! make gate-break`.
- `make gate-break` plants a known regression, such as removing the cut filter in `RaceStore`, which the leak tests catch.
- Gate metrics come from `config/gate.yaml`.
- Plus a timed rollback drill (`scripts/rollback_drill.sh`) and a Little's Law load table from `scripts/load_test.py` (arrival rate × time in system = concurrency, at 1, 2 and 4 users).

**Freeze and holdout.**

1. Commit `config/gate.yaml` and the code.
2. Write `docs/FREEZE.md` with the commit hash and the SHA-256 of the gate file.
3. Only then build 2025 Bahrain with `make data` and run `make eval` on it once.
4. Report the result as it comes, met or missed.

**Clean clone.** `git clone`, then `make up`, in a slim, multi-stage Docker image that runs as a non-root user, rehearsed on a second machine or a fresh folder.

**Handover pack** (Lab 21):

- runbook;
- ADRs (package root, baseline backend, Streamlit or React, sealed model container, labels);
- evaluation report;
- "Do Not Use For" limitations, including:
  - the honest negative finding that 3.7 Hz public telemetry cannot identify battery state, deployment or aero mode, so energy is out of scope;
  - no tyre inventory;
  - a per-lap safety-car approximation;
  - single-team scope of the 2024 data;
- an improvement slide.

- [ ] **Step 1: Write the failing tests**

```python
def test_gate_fails_on_the_deliberate_break(tmp_repo):
    assert run("make gate-break", cwd=tmp_repo).returncode != 0

def test_gate_passes_on_main(tmp_repo):
    assert run("make gate", cwd=tmp_repo).returncode == 0

def test_freeze_hash_matches_gate_file():
    assert sha256(Path("config/gate.yaml")) == read_freeze_hash(Path("docs/FREEZE.md"))

@pytest.mark.parametrize("backend", available_backends())     # baseline_v1, and advanced_ecm_v1 once present
def test_any_backend_satisfies_the_protocol(backend):
    run_conformance_suite(backend)
```

- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3: Implement.** Run the red team, the load test and the rollback drill, and paste their real outputs.
- [ ] **Step 4:** Freeze, run the holdout once, and write the evaluation report.
- [ ] **Step 5: Commit** `chore(release): red team, CI gate with deliberate break, freeze, holdout and handover`.

---

## Human inputs

The build does not block on these. List them under "Waiting on you" in each report.

| ID | Input | Needed by |
|---|---|---|
| H1 | **Agreements with Parth**, which must happen before A1 changes shared files: package root `src/parc/`; archiving the shared `PLAN.md`; the labels `CITED` and `ASSUMED` in CLAUDE.md invariant 1; freezing `StrategyBackend`; and that 2026 energy is out of Track A v1 (the shared plan's Part B2 relied on Track A energy outputs). Also whether trimmed Monza fixtures may be committed (licence) | A1 |
| H2 | FastF1 caches, loaded once with the F1 TV login: Monza 2024 (present), Miami 2024, Bahrain 2025 (kept unopened until the freeze) | A1, A7 |
| H3 | FIA PDFs and their manifest: 2024 Sporting Regulations (issues in force for Miami and Monza), the Monza 2024 and Miami 2024 event documents, 2026 excerpts | A3 |
| H4 | `config/zones/monza.yaml`: the 7 zones (Main Straight, Rettifilo, Curva Grande, Roggia, Lesmos, Ascari, Parabolica) and the sector distances, in metres from the line, read from the FIA circuit map | A1 |
| H5 | Written before the system runs on them: 45 RAG golden questions; `eval/qa_cases.jsonl`; `eval/decision_expectations.yaml` (directions only, from race reports); the human-written red-team cases | A2, A3, A6, A7 |
| H6 | Model weights (two Qwen2.5 quantisations, bge-small-en-v1.5) placed in the model volume; an API key for the unsealed benchmark profile only | A3, A6 |
| H7 | Approving rule-file items from `ASSUMED` to `CITED` | A3 |
| H8 | Confirming the signed-metric targets after the baselines, before the freeze | A7 |
| H9 | Registering the self-hosted runner to this repository | A7 |

## Risks

| Risk | Mitigation |
|---|---|
| The 7B model is too slow or too large on 8 GB, especially on CPU inside Compose | Ship the 3B model; report the measured trade-off |
| The UI overruns its box | Streamlit default; React only if the core view works by hour 24 |
| Track B is not ready | `baseline_v1` ships; the interface keeps the swap a config change |
| A target missed on the holdout | Report it; a missed metric honestly reported gets full credit under the course rules |
| FIA PDF tables do not parse | A person reads them into the rule file (H7) |
| 2024 is one season and one team's strategy pattern per race | Stated in "Do Not Use For" |

## Not in v1

- 2026 electrical energy or battery inference.
- Curvature-based lap physics (QSS solver).
- CFD.
- Wet and red-flagged races.
- Tyre-set inventory.
- Qualifying strategy.
- Team intent and radio.

Each refusal names its code.

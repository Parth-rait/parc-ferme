# Shared Makefile. Track B's targets start with lab- (plus architecture); Track A adds its own
# targets as PLAN_TRACK_A.md defines them. See docs/OWNERSHIP.md.

UV ?= uv
LAB_RUN = $(UV) run --extra lab --extra optim --extra dev

# Track B's Python packages and their tests. $(wildcard) keeps only the ones that exist, so a package
# added at W0 or W9 is linted and tested the moment its directory appears, never silently skipped.
SRC_B   = $(wildcard src/parc/lab src/parc/runs src/parc/world src/parc/bridge)
TESTS_B = $(wildcard tests/lab tests/runs tests/world tests/bridge)

.PHONY: lab-sync lab-test lab-lint lab-demo architecture lab-verify learn-lint learn-test learn-verify lab-platform-test lab-platform-lint lab-platform-verify

lab-sync:
	$(UV) sync --inexact --extra lab --extra optim --extra dev

lab-test:
	$(LAB_RUN) pytest $(TESTS_B) -q

lab-lint:
	$(LAB_RUN) ruff check $(SRC_B) $(TESTS_B)
	$(LAB_RUN) ruff format --check $(SRC_B) $(TESTS_B)

lab-demo:
	$(LAB_RUN) parc-lab demo

architecture:
	python3 scripts/verify_architecture.py

lab-verify: lab-lint lab-test lab-demo architecture

learn-lint:
	$(UV) run --extra track-a --extra lab --extra optim --extra dev ruff check src/parc/learn tests/learn
	$(UV) run --extra track-a --extra lab --extra optim --extra dev ruff format --check src/parc/learn tests/learn

learn-test:
	$(UV) run --extra track-a --extra lab --extra optim --extra dev pytest tests/learn -q

learn-verify: learn-lint learn-test

# Narrow CI gate for the registered Rust ↔ Lab graph boundary. The full Lab lint gate also
# checks legacy modules outside this integration slice.
lab-platform-test:
	$(LAB_RUN) pytest tests/lab/test_runtime_graph.py tests/lab/test_platform_lab_runner.py tests/world/test_qss_replay_comparison.py tests/world/test_agreement.py tests/contracts -q

lab-platform-lint:
	$(LAB_RUN) ruff check src/parc/lab/runtime.py scripts/platform_lab_runner.py tests/lab/test_runtime_graph.py tests/lab/test_platform_lab_runner.py src/parc/world/agreement.py src/parc/world/qss_replay_comparison.py tests/world/test_qss_replay_comparison.py
	$(LAB_RUN) ruff format --check src/parc/lab/runtime.py scripts/platform_lab_runner.py tests/lab/test_runtime_graph.py tests/lab/test_platform_lab_runner.py src/parc/world/agreement.py src/parc/world/qss_replay_comparison.py tests/world/test_qss_replay_comparison.py

lab-platform-verify: lab-platform-lint lab-platform-test

# ---- Parc Fermé integration platform and front-door site ----
PLATFORM_DIR = platform

.PHONY: platform-build platform-test platform-verify site-install site-build results-catalog integration-verify

platform-build:
	cd $(PLATFORM_DIR) && cargo build --locked

platform-test:
	cd $(PLATFORM_DIR) && cargo test --locked

platform-verify: platform-build platform-test

site-install:
	cd site && npm ci

site-build:
	cd site && npm run build

# Generate the historical archive index from the preserved source tree; never edits source files.
results-catalog:
	@test -n "$(RESULTS_INPUT)" || { echo "set RESULTS_INPUT to the root holding results/ and results_2026-12-04/"; exit 2; }
	python3 scripts/results_catalog.py "$(RESULTS_INPUT)" outputs/catalog

integration-verify: lab-platform-verify learn-verify platform-verify site-build architecture

# ---- Track A (PLAN_TRACK_A.md, D55). Explicit paths only: never bare pytest, never Track B's code. ----
A_RUN    = $(UV) run --extra track-a
SRC_A    = $(wildcard src/parc/core src/parc/data src/parc/features.py src/parc/strategy src/parc/rules src/parc/mcp src/parc/agent src/parc/api src/parc/publication)
TESTS_A  = $(wildcard tests/core tests/data tests/strategy tests/rules tests/mcp tests/agent tests/api tests/publication tests/test_features.py tests/test_synth.py tests/test_conftest_lazy.py tests/test_no_race_constants.py tests/test_gate.py)
# Linted but not collected as tests: the shared fixtures and the synthetic generators.
SUPPORT_A = $(wildcard tests/conftest.py tests/synth.py eval/evaluate.py scripts/freeze_lib.py scripts/write_freeze.py scripts/gate_break.py scripts/audit_check.py eval/redteam.py scripts/load_test.py)

.PHONY: sync test lint data coverage ui-install ui-test ui-build up down

sync:
	$(UV) sync --inexact --extra track-a --extra lab --extra dev

test:
	$(A_RUN) pytest $(TESTS_A) -q -m "not needs_cache"

lint:
	$(A_RUN) ruff check $(SRC_A) $(TESTS_A) $(SUPPORT_A)
	$(A_RUN) ruff format --check $(SRC_A) $(TESTS_A) $(SUPPORT_A)
	$(A_RUN) lint-imports

data:
	$(A_RUN) dvc repro

coverage:
	$(A_RUN) python -m parc.data.coverage

# ---- Track A dashboard (ui/, A5). `make ui-install` once; the API is started as ui/README.md says. ----
ui-install:
	cd ui && npm install

ui-test:
	cd ui && npm test

ui-build:
	cd ui && npm run build

# The sealed stack (compose.yaml, D51): model, app and ui on an internal network; a proxy on 127.0.0.1.
.PHONY: seal-check bench rules-index

up:
	docker compose up -d --build

down:
	docker compose down

# Proves the app container cannot reach the outside. Needs `make up`; writes reports/seal_check.txt.
seal-check:
	@docker compose ps --status running --services | grep -qx app || { echo "The stack is not up: run 'make up' first."; exit 1; }
	bash scripts/seal_break.sh

# The local models against the agent's question set: five runs each, mechanical pass conditions, the
# ledger in reports/ledger.json (A6). Needs a reachable Ollama endpoint (PARC_LLM_BASE_URL, default
# http://localhost:11434); exits non-zero with none. The API model runs only with
# `make bench BENCH_ARGS=--include-api` (unsealed profile). Never part of `make test`.
bench:
	$(A_RUN) python scripts/bench.py $(BENCH_ARGS)

# Builds the rules index cache in data/models/rules_index (about 16 minutes of embedding, 1 GB peak; D71).
# Run by a person, again after any edit to src/parc/rules/index.py or pdfs.py, before sealing or building the container.
rules-index:
	$(A_RUN) python scripts/build_rules_index.py

# ---- A7: load and rollback (the plan's Little's Law table and timed rollback drill) ----
.PHONY: load-test rollback-drill

# Little's Law table at 1, 2 and 4 users against the API started in-process on localhost; writes
# reports/load_test.md. Needs data/clean. Pass LOAD_ARGS="--url http://127.0.0.1:8000" to use a running stack.
load-test:
	$(A_RUN) python scripts/load_test.py $(LOAD_ARGS)

# Brings up the previous commit (a throwaway worktree, project parc-rollback), health-checks it and
# prints the elapsed seconds. Stops the running stack first. Run by a person: ROLLBACK_REF=HEAD~1.
rollback-drill:
	bash scripts/rollback_drill.sh $(ROLLBACK_REF)

# ---- A7: the CI gate, the deliberate break, the freeze and the holdout (config/gate.yaml; D48, D55) ----
.PHONY: eval gate gate-break eval-holdout audit-pip

# Measures every metric of config/gate.yaml and prints the real numbers; writes reports/eval_summary.json.
# Always exits 0 when it could measure: a missed target is printed MISSED, never hidden or loosened.
eval:
	$(A_RUN) python eval/evaluate.py eval

# Exits 1 if any measured metric misses its target. GATE_ARGS=--strict also fails on a metric that
# could not be measured here (the freeze run uses it); GATE_ARGS=--from-summary reuses `make eval`.
gate:
	$(A_RUN) python eval/evaluate.py gate $(GATE_ARGS)

# Plants a regression (the cut filter removed in RaceStore) in a TEMPORARY COPY of the repository and
# requires the leak tests to catch it. Exit 1 means caught (so CI runs it as `! make gate-break`), 0 means
# the gate has a hole, 3 means the break could not be set up. GATE_BREAK_ARGS=--full runs every leak test.
gate-break:
	$(A_RUN) python scripts/gate_break.py $(GATE_BREAK_ARGS)

# The 2025 holdout, once: needs docs/FREEZE.md with matching hashes, writes reports/holdout.lock and
# reports/holdout.json, refuses a second run. Run by a person (PLAN_TRACK_A.md A7, "Freeze and holdout").
eval-holdout:
	$(A_RUN) python eval/evaluate.py eval-holdout

# Dependency audit of Track A's locked Python dependencies (needs `uvx pip-audit`, network). A finding
# fails unless docs/DECISIONS.md carries an `ACCEPTED-VULN: <id> <reason>` line. CI also audits ui/.
audit-pip:
	$(UV) export --frozen --no-dev --extra track-a --no-hashes --no-emit-project -o reports/audit-requirements.txt
	-uvx pip-audit -r reports/audit-requirements.txt --no-deps --disable-pip -f json -o reports/pip-audit.json
	$(A_RUN) python scripts/audit_check.py pip reports/pip-audit.json

# ---- A7 red team: eval/redteam.jsonl through /api/ask and the MCP tools (scripted model, no network) ----
.PHONY: redteam

# Runs every case of eval/redteam.jsonl (a Claude-drafted, provisional file) against the real API, agent and
# tool server over data/clean; writes reports/redteam.json. Exits 1 when the block rate is under 80% or any
# privileged-tool breach happens; a case that is not stopped is printed NOT STOPPED, never hidden.
redteam:
	$(A_RUN) python eval/redteam.py $(REDTEAM_ARGS)

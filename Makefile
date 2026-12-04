# Shared Makefile. Track B's targets start with lab- (plus architecture); Track A adds its own
# targets as PLAN_TRACK_A.md defines them. See docs/OWNERSHIP.md.

UV ?= uv
LAB_RUN = $(UV) run --extra lab --extra optim --extra dev

# Track B's Python packages and their tests. $(wildcard) keeps only the ones that exist, so a package
# added at W0 or W9 is linted and tested the moment its directory appears, never silently skipped.
SRC_B   = $(wildcard src/parc/lab src/parc/runs src/parc/world src/parc/bridge)
TESTS_B = $(wildcard tests/lab tests/runs tests/world tests/bridge)

.PHONY: lab-sync lab-test lab-lint lab-demo architecture lab-verify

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

# ---- Track A (PLAN_TRACK_A.md, D55). Explicit paths only: never bare pytest, never Track B's code. ----
A_RUN    = $(UV) run --extra track-a
SRC_A    = $(wildcard src/parc/core src/parc/data src/parc/features.py src/parc/strategy src/parc/rules src/parc/mcp src/parc/agent src/parc/api src/parc/publication)
TESTS_A  = $(wildcard tests/core tests/data tests/strategy tests/rules tests/mcp tests/agent tests/api tests/publication tests/test_features.py tests/test_synth.py tests/test_conftest_lazy.py tests/test_no_race_constants.py)
# Linted but not collected as tests: the shared fixtures and the synthetic generators.
SUPPORT_A = $(wildcard tests/conftest.py tests/synth.py)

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

# The stack (PLAN_TRACK_A.md Make targets). Today compose.yaml has the ui service only; A6 and the
# platform task add the API and the model service to it.
up:
	docker compose up -d --build

down:
	docker compose down

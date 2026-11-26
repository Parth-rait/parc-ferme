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

# Shared Makefile. Track B's targets start with lab- (plus architecture); Track A adds its own
# targets as PLAN_TRACK_A.md defines them. See docs/OWNERSHIP.md.

UV ?= uv
LAB_RUN = $(UV) run --extra lab --extra optim --extra dev

.PHONY: lab-sync lab-test lab-lint lab-demo architecture lab-verify

lab-sync:
	$(UV) sync --inexact --extra lab --extra optim --extra dev

lab-test:
	$(LAB_RUN) pytest tests/lab -q

lab-lint:
	$(LAB_RUN) ruff check src/parc/lab tests/lab
	$(LAB_RUN) ruff format --check src/parc/lab tests/lab

lab-demo:
	$(LAB_RUN) parc-lab demo

architecture:
	python3 scripts/verify_architecture.py

lab-verify: lab-lint lab-test lab-demo architecture

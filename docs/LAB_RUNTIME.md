# Current platform execution status

The registered graph `world_ggv_to_qss@1` is exposed through `GET /api/v1/lab/graphs` and submitted through `POST /api/v1/runs`. Rust invokes only `scripts/platform_lab_runner.py` with a fixed program and catalog-pinned inputs. The Python graph runtime validates registered functions and executes the existing GGV adapter, envelope and QSS solver. It writes a run-scoped JSON artifact; Rust verifies the returned graph/config/input hashes and registers the artifact before reporting success.

This is a fixed vertical slice, not arbitrary graph execution. The pinned World capability fixture is `MODELLED`; the track line is `SYNTHETIC`. See [`DATA_CONTRACTS.md`](DATA_CONTRACTS.md) and [`PHASE_1_BUILD_PLAN.md`](PHASE_1_BUILD_PLAN.md).

# Lab Runtime foundation

`parc.lab.runtime` is the first execution layer for the Lab Workbench. A graph document contains input values, unit declarations, provenance, registered function identifiers, and explicit output-to-input bindings. It cannot provide Python code, module paths, or arbitrary expressions.

The initial vertical slice connects two existing components:

1. `world.ggv.capability_to_envelope@1` validates a World capability export through the existing `envelope_from_capability` adapter. The top-knot policy is a registered choice and its assumption stays labelled.
2. `lab.qss.fixed_line@1` runs the existing fixed-line QSS solver with that envelope and a supplied track line. Its integrator is a registered choice; no new vehicle or tyre physics is added.

Inputs and outputs declare value types and units. Graph input bindings must include provenance labels and a source. Execution checks registered function versions, exact input ports, edge type and unit agreement, parameter choices, and cycles before returning node outputs and inherited provenance.

The runtime is currently a Python library foundation. The Rust platform submission API and Lab page do not yet expose graph execution. The next integration slice is to add a bounded, allow-listed platform program for graph requests, persist its run manifest and artifacts, then add graph discovery and controls to the Lab page. The graph format and registry should remain stable while that adapter is added.

The integration test at `tests/lab/test_runtime_graph.py` uses the checked-in World g-g-v capability fixture and a synthetic track-line fixture. It proves the World export is validated, passed to the existing Lab solver, and labelled with both inherited and modelled/assumed provenance. This is a software integration fixture, not a live World run.

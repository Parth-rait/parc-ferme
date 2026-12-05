import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from parc.lab.runtime import GraphValidationError, run_graph

ROOT = Path(__file__).resolve().parents[2]
CAPABILITY = json.loads((ROOT / "tests/world/fixtures/ggv/ggv_capability.json").read_text())
GRAPH_SCHEMA = json.loads((ROOT / "contracts/lab/v1/graph.schema.json").read_text())


def graph_request():
    return {
        "schema": "parc.lab.graph/1",
        "inputs": {
            "capability": {
                "unit": "World GGV capability schema 1.0",
                "value": CAPABILITY,
                "provenance": {
                    "evidence_class": ["MODELLED"],
                    "source": "tests/world/fixtures/ggv/ggv_capability.json",
                    "caveat": "Synthetic World export fixture.",
                },
            },
            "track": {
                "unit": "ds_m, curvature_inv_m; SI",
                "value": {
                    "ds_m": [50.0] * 24,
                    "curvature_inv_m": [0.0] * 24,
                    "name": "synthetic straight loop",
                },
                "provenance": {
                    "evidence_class": ["SYNTHETIC"],
                    "source": "runtime graph test fixture",
                },
            },
        },
        "nodes": [
            {
                "id": "envelope",
                "function": "world.ggv.capability_to_envelope",
                "version": "1",
                "bindings": {"capability_export": {"input": "capability"}},
                "parameters": {"top_knot_policy": "cap_at_last_valid"},
            },
            {
                "id": "lap",
                "function": "lab.qss.fixed_line",
                "version": "1",
                "bindings": {
                    "track_line": {"input": "track"},
                    "envelope": {"node": "envelope", "output": "envelope"},
                },
                "parameters": {"integrator": "implicit_trapezoid"},
            },
        ],
        "outputs": {"lap_time_s": {"node": "lap", "output": "lap_time_s"}},
    }


def test_graph_runs_world_envelope_through_lab_qss_and_keeps_provenance():
    result = run_graph(graph_request())

    assert result.outputs["lap_time_s"] > 0
    assert len(result.nodes["lap"]["speed_mps"]) == 24
    assert result.provenance["envelope"]["evidence_class"] == ["MODELLED", "ASSUMED"]
    assert (
        result.provenance["envelope"]["world_commit"] == "70b4bf7fb42e410c91782687f49af1bb3ae0161b"
    )
    assert result.provenance["lap"]["evidence_class"] == ["MODELLED", "ASSUMED", "SYNTHETIC"]
    assert result.provenance["lap"]["source_export_sha256"].startswith("sha256:")


def test_graph_request_matches_the_versioned_contract():
    Draft202012Validator(GRAPH_SCHEMA).validate(graph_request())


def test_graph_contract_requires_input_provenance():
    request = graph_request()
    del request["inputs"]["track"]["provenance"]

    errors = list(Draft202012Validator(GRAPH_SCHEMA).iter_errors(request))
    assert errors
    assert any("provenance" in error.message for error in errors)


def test_graph_refuses_unregistered_functions():
    request = graph_request()
    request["nodes"][0]["function"] = "python.eval"

    with pytest.raises(GraphValidationError, match="not registered"):
        run_graph(request)


def test_graph_refuses_dependency_cycles():
    request = graph_request()
    request["nodes"][0]["bindings"]["capability_export"] = {
        "node": "lap",
        "output": "speed_mps",
    }

    with pytest.raises(GraphValidationError, match="cycle"):
        run_graph(request)

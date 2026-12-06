"""Allow-listed runner used by the platform for registered Lab programs."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import platform
import sys
from pathlib import Path

import numpy

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "src"
sys.path.insert(0, str(SOURCE_ROOT))

# An environment may contain an editable install of a different Parc Fermé checkout. Pin
# the package namespace to this runner's repository before importing any registered functions.
parc = importlib.import_module("parc")
parc.__path__ = [str(SOURCE_ROOT / "parc")]
lab_cli = importlib.import_module("parc.lab.cli")
lab_runtime = importlib.import_module("parc.lab.runtime")
run_demo = lab_cli.run_demo
FUNCTIONS = lab_runtime.FUNCTIONS
GraphValidationError = lab_runtime.GraphValidationError
run_graph = lab_runtime.run_graph

GRAPH_CATALOG = ROOT / "contracts/lab/v1/graph_catalog.json"
GGV_FIXTURE = ROOT / "contracts/lab/v1/fixtures/world_ggv_capability_v1.json"
TRACK_FIXTURE = ROOT / "contracts/lab/v1/fixtures/synthetic_track_line_v1.json"
GRAPH_ID = "world_ggv_to_qss"
GRAPH_VERSION = "1"
QSS_WORLD_GRAPH_ID = "world_ggv_qss_vs_world_replay"
QSS_WORLD_SCHEMA = "parc.lab.qss_world_comparison/1"


def sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def run_world_ggv_to_qss(
    top_knot_policy: str, integrator: str, world_ggv_relpath: str | None = None
) -> dict:
    catalog = json.loads(GRAPH_CATALOG.read_text(encoding="utf-8"))
    graph = next((item for item in catalog["graphs"] if item["graph_id"] == GRAPH_ID), None)
    if graph is None or graph["version"] != GRAPH_VERSION:
        raise GraphValidationError("the registered World GGV → QSS graph is unavailable")
    registered_functions = {(item["function_id"], item["version"]) for item in FUNCTIONS.describe()}
    if any(
        (item["function_id"], item["version"]) not in registered_functions
        for item in graph["functions"]
    ):
        raise GraphValidationError("graph catalog refers to an unregistered Lab function")

    ggv_path = GGV_FIXTURE
    if world_ggv_relpath is not None:
        relative = Path(world_ggv_relpath)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or relative.parts[:2] != ("outputs", "world_inputs")
        ):
            raise GraphValidationError(
                "registered World GGV path must be under outputs/world_inputs"
            )
        ggv_path = (ROOT / relative).resolve()
        if not ggv_path.is_file() or not ggv_path.is_relative_to(ROOT.resolve()):
            raise GraphValidationError(
                "registered World GGV file is unavailable or outside the repository"
            )
    ggv = json.loads(ggv_path.read_text(encoding="utf-8"))
    ggv_manifest = ggv.get("manifest", {})
    ggv_provenance = ggv_manifest.get("provenance", {})
    if (
        ggv_manifest.get("export_kind") != "capability"
        or ggv_provenance.get("origin") != "world"
        or ggv_provenance.get("label") != "MODELLED"
    ):
        raise GraphValidationError("input must be a World-generated MODELLED GGV capability export")
    track = json.loads(TRACK_FIXTURE.read_text(encoding="utf-8"))
    configuration = {
        "graph_catalog": sha256(GRAPH_CATALOG),
        **{
            name: sha256(ROOT / relpath) for name, relpath in catalog["configuration_files"].items()
        },
        "world_ggv": sha256(ggv_path),
        "track_line": sha256(TRACK_FIXTURE),
    }
    graph_request = {
        "schema": "parc.lab.graph/1",
        "inputs": {
            "capability": {
                "unit": "World GGV capability schema 1.0",
                "value": ggv,
                "provenance": {
                    "evidence_class": [ggv_provenance["label"]],
                    "source": world_ggv_relpath
                    or "contracts/lab/v1/fixtures/world_ggv_capability_v1.json",
                    "caveat": ggv_provenance["caveat"],
                },
            },
            "track": {
                "unit": "ds_m, curvature_inv_m; SI",
                "value": track["track_line"],
                "provenance": track["provenance"],
            },
        },
        "nodes": [
            {
                "id": "envelope",
                "function": "world.ggv.capability_to_envelope",
                "version": "1",
                "bindings": {"capability_export": {"input": "capability"}},
                "parameters": {"top_knot_policy": top_knot_policy},
            },
            {
                "id": "lap",
                "function": "lab.qss.fixed_line",
                "version": "1",
                "bindings": {
                    "track_line": {"input": "track"},
                    "envelope": {"node": "envelope", "output": "envelope"},
                },
                "parameters": {"integrator": integrator},
            },
        ],
        "outputs": {
            "lap_time_s": {"node": "lap", "output": "lap_time_s"},
            "speed_mps": {"node": "lap", "output": "speed_mps"},
            "lateral_accel_mps2": {"node": "lap", "output": "lateral_accel_mps2"},
            "converged": {"node": "lap", "output": "converged"},
            "max_lateral_utilisation": {
                "node": "lap",
                "output": "max_lateral_utilisation",
            },
        },
    }
    result = run_graph(graph_request)
    return {
        "schema": "parc.lab.graph_result/1",
        "graph_id": GRAPH_ID,
        "graph_version": GRAPH_VERSION,
        "functions": graph["functions"],
        "parameters": {
            "top_knot_policy": top_knot_policy,
            "integrator": integrator,
        },
        "configuration": configuration,
        "inputs": {
            "world_ggv": {
                "relpath": world_ggv_relpath
                or "contracts/lab/v1/fixtures/world_ggv_capability_v1.json",
                "sha256": sha256(ggv_path),
            },
            "track_line": {
                "relpath": "contracts/lab/v1/fixtures/synthetic_track_line_v1.json",
                "sha256": sha256(TRACK_FIXTURE),
            },
        },
        "outputs": result.outputs,
        "nodes": result.nodes,
        "provenance": result.provenance,
        "notes": [
            f"World input is a checksum-pinned MODELLED capability export from {world_ggv_relpath or 'the registered fixture'}; it is not real telemetry.",
            "The track line is SYNTHETIC geometry; this execution is not a circuit lap prediction.",
            "QSS is a reduced Lab model; transient World physics are not simulated.",
        ],
    }


def _registered_graph(catalog: dict, graph_id: str) -> dict:
    graph = next((item for item in catalog["graphs"] if item["graph_id"] == graph_id), None)
    if graph is None or graph["version"] != GRAPH_VERSION:
        raise GraphValidationError(f"the registered graph {graph_id} is unavailable")
    registered_functions = {(item["function_id"], item["version"]) for item in FUNCTIONS.describe()}
    if any(
        (item["function_id"], item["version"]) not in registered_functions
        for item in graph["functions"]
    ):
        raise GraphValidationError("graph catalog refers to an unregistered Lab function")
    return graph


def run_world_qss_vs_replay(qss_inputs_relpath: str, top_knot_policy: str, integrator: str) -> dict:
    """Solve the registered World GGV envelope on the registered circuit, then compare with the World replay lap.

    The registration is validated in full by parc.world.qss_inputs; nothing here falls back to synthetic inputs.
    The comparison is model against model and carries verdict NOT_REVIEWED.
    """
    relative = Path(qss_inputs_relpath)
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or len(relative.parts) != 4
        or relative.parts[:2] != ("outputs", "world_inputs")
        or relative.name != "qss_inputs.json"
    ):
        raise GraphValidationError(
            "the registration must be outputs/world_inputs/<set_id>/qss_inputs.json"
        )
    # Imported here so that the other programs run without the World registration code.
    from parc.world.qss_inputs import track_line_input, validate_registration
    from parc.world.qss_replay_comparison import compare_qss_to_world

    catalog = json.loads(GRAPH_CATALOG.read_text(encoding="utf-8"))
    graph = _registered_graph(catalog, QSS_WORLD_GRAPH_ID)
    validated = validate_registration(ROOT, relative.as_posix())
    registration = validated.registration
    ggv_provenance = validated.ggv["manifest"]["provenance"]
    graph_request = {
        "schema": "parc.lab.graph/1",
        "inputs": {
            "capability": {
                "unit": "World GGV capability schema 1.0",
                "value": validated.ggv,
                "provenance": {
                    "evidence_class": [ggv_provenance["label"]],
                    "source": registration["ggv"]["relpath"],
                    "caveat": ggv_provenance["caveat"],
                },
            },
            "track": track_line_input(validated),
        },
        "nodes": [
            {
                "id": "envelope",
                "function": "world.ggv.capability_to_envelope",
                "version": "1",
                "bindings": {"capability_export": {"input": "capability"}},
                "parameters": {"top_knot_policy": top_knot_policy},
            },
            {
                "id": "lap",
                "function": "lab.qss.fixed_line",
                "version": "1",
                "bindings": {
                    "track_line": {"input": "track"},
                    "envelope": {"node": "envelope", "output": "envelope"},
                },
                "parameters": {"integrator": integrator},
            },
        ],
        "outputs": {
            "lap_time_s": {"node": "lap", "output": "lap_time_s"},
            "speed_mps": {"node": "lap", "output": "speed_mps"},
            "lateral_accel_mps2": {"node": "lap", "output": "lateral_accel_mps2"},
            "converged": {"node": "lap", "output": "converged"},
            "max_lateral_utilisation": {"node": "lap", "output": "max_lateral_utilisation"},
        },
    }
    result = run_graph(graph_request)
    qss = {
        "speed_mps": result.outputs["speed_mps"],
        "lap_time_s": result.outputs["lap_time_s"],
        "converged": result.outputs["converged"],
        "max_lateral_utilisation": result.outputs["max_lateral_utilisation"],
    }
    comparison = compare_qss_to_world(qss, validated.track, validated.replay)
    session = validated.replay["session"]
    processing = registration["geometry"]["processing"]
    configuration = {
        "graph_catalog": sha256(GRAPH_CATALOG),
        **{
            name: sha256(ROOT / relpath) for name, relpath in catalog["configuration_files"].items()
        },
        **{name: sha256(ROOT / relpath) for name, relpath in graph["configuration_files"].items()},
        "qss_registration": validated.registration_sha256,
        "qss_ggv": validated.ggv_sha256,
        "qss_geometry": validated.geometry_sha256,
    }
    return {
        "schema": QSS_WORLD_SCHEMA,
        "graph_id": QSS_WORLD_GRAPH_ID,
        "graph_version": GRAPH_VERSION,
        "functions": graph["functions"],
        "parameters": {
            "top_knot_policy": top_knot_policy,
            "integrator": integrator,
            "ds_m": processing["ds_m"],
            "curvature_window_m": processing["curvature_window_m"],
            "ds_m_label": processing["label"],
            "curvature_window_m_label": processing["label"],
        },
        "configuration": configuration,
        "source_files": dict(sorted(validated.file_hashes.items())),
        "runtime": {"python": platform.python_version(), "numpy": numpy.__version__},
        "inputs": {
            "qss_registration": {
                "relpath": relative.as_posix(),
                "sha256": validated.registration_sha256,
            },
            "qss_ggv": {"relpath": registration["ggv"]["relpath"], "sha256": validated.ggv_sha256},
            "qss_geometry": {
                "relpath": registration["geometry"]["relpath"],
                "sha256": validated.geometry_sha256,
            },
        },
        "outputs": {
            "qss": {
                "lap_time_s": float(result.outputs["lap_time_s"]),
                "converged": result.outputs["converged"],
                "max_lateral_utilisation": float(result.outputs["max_lateral_utilisation"]),
                "speed_mps": [float(v) for v in result.outputs["speed_mps"]],
            },
            "world": {
                "replay_id": validated.replay["replay_id"],
                "source_run_id": session["source_run_id"],
                "race_id": session["race_id"],
                "lap_number": session["lap_number"],
                "lap_time_s": float(session["lap_time_s"]),
                "world_commit": session["world_commit"],
                "vehicle_id": session["vehicle_id"],
                "track_id": session["track_id"],
            },
            "comparison": comparison,
        },
        "compatibility": validated.compatibility,
        "limitations": [
            *validated.limitations,
            "Model against model: the QSS lap and the World replay are two simulators, not measured data, and this is not validation.",
            "No tolerance is applied; the verdict is NOT_REVIEWED until a person reviews the metrics.",
        ],
        "provenance": {
            "evidence_class": ["MODELLED", "ASSUMED"],
            "caveats": {
                "world": session["provenance_caveat"],
                "qss": "Reduced Lab quasi-steady model on the World geometry; it does not simulate transient World physics.",
            },
        },
        "verdict": "NOT_REVIEWED",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--program",
        choices=("synthetic_demo", "world_ggv_to_qss", "world_qss_vs_replay"),
        default="synthetic_demo",
    )
    parser.add_argument(
        "--top-knot-policy",
        choices=("cap_at_last_valid", "hold_last_clip_drive"),
        default="cap_at_last_valid",
    )
    parser.add_argument(
        "--integrator",
        choices=("implicit_trapezoid", "explicit_heun"),
        default="implicit_trapezoid",
    )
    parser.add_argument("--world-ggv-relpath")
    parser.add_argument("--qss-inputs-relpath")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.program == "world_qss_vs_replay" and not args.qss_inputs_relpath:
        parser.error(
            "world_qss_vs_replay requires --qss-inputs-relpath; there is no synthetic fallback"
        )
    args.out_dir.mkdir(parents=True, exist_ok=False)
    if args.program == "synthetic_demo":
        result = run_demo()
        filename = "synthetic_demo_result.json"
    elif args.program == "world_qss_vs_replay":
        result = run_world_qss_vs_replay(
            args.qss_inputs_relpath, args.top_knot_policy, args.integrator
        )
        filename = "qss_world_comparison.json"
    else:
        result = run_world_ggv_to_qss(args.top_knot_policy, args.integrator, args.world_ggv_relpath)
        filename = "lab_graph_result.json"
    (args.out_dir / filename).write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()

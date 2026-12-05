"""Allow-listed, unit-aware execution of small Lab model graphs.

Graph documents contain data and references only. They cannot provide Python module names,
expressions, paths to executable code, or callables. Every callable is registered below.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal

import numpy as np

from parc.lab.envelope import GGVEnvelope
from parc.lab.ggv_adapter import envelope_from_capability
from parc.lab.qss import TrackLine, solve_qss

ValueKind = Literal["object", "number", "number_array", "string", "boolean"]
EVIDENCE_LABELS = {
    "MEASURED",
    "INFERRED",
    "MODELLED",
    "CITED",
    "ASSUMED",
    "SYNTHETIC",
    "EXPERIMENTAL",
}


class GraphValidationError(ValueError):
    """The graph requests an unknown or ill-typed operation."""


@dataclass(frozen=True)
class PortSpec:
    name: str
    kind: ValueKind
    unit: str


@dataclass(frozen=True)
class ParameterSpec:
    name: str
    kind: ValueKind
    default: Any
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class FunctionSpec:
    function_id: str
    version: str
    inputs: tuple[PortSpec, ...]
    outputs: tuple[PortSpec, ...]
    parameters: tuple[ParameterSpec, ...]
    execute: Callable[[dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]]


@dataclass(frozen=True)
class GraphResult:
    outputs: dict[str, Any]
    nodes: dict[str, dict[str, Any]]
    provenance: dict[str, dict[str, Any]]


def _check_value(value: Any, kind: ValueKind, where: str) -> None:
    if kind == "object":
        valid = isinstance(value, dict)
    elif kind == "number":
        valid = isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)
    elif kind == "number_array":
        valid = isinstance(value, list) and all(
            isinstance(item, (int, float)) and not isinstance(item, bool) and isfinite(item)
            for item in value
        )
    elif kind == "string":
        valid = isinstance(value, str)
    else:
        valid = isinstance(value, bool)
    if not valid:
        raise GraphValidationError(f"{where} must be {kind}")


def _json_envelope(envelope: GGVEnvelope) -> dict[str, Any]:
    return {
        "speed_mps": envelope.speed_mps.tolist(),
        "lateral_fraction": envelope.lateral_fraction.tolist(),
        "lateral_max_mps2": envelope.lateral_max_mps2.tolist(),
        "drive_ax_mps2": envelope.drive_ax_mps2.tolist(),
        "brake_ax_mps2": envelope.brake_ax_mps2.tolist(),
        "source": envelope.source,
        "world_commit": envelope.world_commit,
        "combined_law": envelope.combined_law,
    }


def _capability_to_envelope(
    inputs: dict[str, Any], parameters: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    capability = inputs["capability_export"]
    converted = envelope_from_capability(capability, top_knot_policy=parameters["top_knot_policy"])
    manifest = capability.get("manifest", {})
    world_provenance = manifest.get("provenance", {})
    evidence = [str(world_provenance.get("label", "MODELLED")), converted.combined_demand_label]
    provenance = {
        "evidence_class": list(dict.fromkeys(evidence)),
        "world_commit": converted.world_commit,
        "source_export_sha256": converted.export_hash,
        "caveat": str(world_provenance.get("caveat", "")),
        "assumption_note": converted.combined_demand_note,
        "top_knot_policy": converted.top_knot_policy,
        "top_knot_policy_note": converted.policy_note,
    }
    payload = _json_envelope(converted.envelope)
    payload["source_export_sha256"] = converted.export_hash
    return {"envelope": payload}, provenance


def _fixed_line_qss(
    inputs: dict[str, Any], parameters: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_env = inputs["envelope"]
    env = GGVEnvelope(
        speed_mps=np.asarray(raw_env["speed_mps"], dtype=float),
        lateral_fraction=np.asarray(raw_env["lateral_fraction"], dtype=float),
        lateral_max_mps2=np.asarray(raw_env["lateral_max_mps2"], dtype=float),
        drive_ax_mps2=np.asarray(raw_env["drive_ax_mps2"], dtype=float),
        brake_ax_mps2=np.asarray(raw_env["brake_ax_mps2"], dtype=float),
        source=str(raw_env["source"]),
        world_commit=str(raw_env["world_commit"]),
        combined_law=str(raw_env["combined_law"]),
    )
    line = inputs["track_line"]
    track = TrackLine(
        ds_m=np.asarray(line["ds_m"], dtype=float),
        curvature_inv_m=np.asarray(line["curvature_inv_m"], dtype=float),
        speed_limit_mps=(
            None
            if line.get("speed_limit_mps") is None
            else np.asarray(line["speed_limit_mps"], dtype=float)
        ),
        name=str(line.get("name", "unnamed")),
    )
    solved = solve_qss(track, env, integrator=parameters["integrator"])
    return (
        {
            "lap_time_s": solved.lap_time_s,
            "speed_mps": solved.speed_mps.tolist(),
            "lateral_accel_mps2": solved.lateral_accel_mps2.tolist(),
            "iterations": solved.iterations,
            "converged": solved.converged,
            "track_length_m": solved.track_length_m,
            "max_lateral_utilisation": solved.max_lateral_utilisation,
        },
        {
            "evidence_class": ["MODELLED", "ASSUMED"],
            "world_commit": env.world_commit,
            "source_export_sha256": raw_env["source_export_sha256"],
            "caveat": "Lab QSS fixed-line result on a World-exported envelope; transient World physics are not simulated.",
        },
    )


class FunctionRegistry:
    def __init__(self, functions: tuple[FunctionSpec, ...]):
        self._functions: dict[tuple[str, str], FunctionSpec] = {}
        for function in functions:
            key = (function.function_id, function.version)
            if key in self._functions:
                raise ValueError(f"duplicate Lab function registration: {key}")
            self._functions[key] = function

    def get(self, function_id: str, version: str) -> FunctionSpec:
        try:
            return self._functions[(function_id, version)]
        except KeyError as error:
            raise GraphValidationError(
                f"Lab function {function_id}@{version} is not registered"
            ) from error

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "function_id": function.function_id,
                "version": function.version,
                "inputs": [port.__dict__ for port in function.inputs],
                "outputs": [port.__dict__ for port in function.outputs],
                "parameters": [
                    {
                        "name": param.name,
                        "kind": param.kind,
                        "default": param.default,
                        "choices": list(param.choices),
                    }
                    for param in function.parameters
                ],
            }
            for function in sorted(self._functions.values(), key=lambda item: item.function_id)
        ]


FUNCTIONS = FunctionRegistry(
    (
        FunctionSpec(
            function_id="world.ggv.capability_to_envelope",
            version="1",
            inputs=(PortSpec("capability_export", "object", "World GGV capability schema 1.0"),),
            outputs=(PortSpec("envelope", "object", "Lab GGV envelope SI"),),
            parameters=(
                ParameterSpec(
                    "top_knot_policy",
                    "string",
                    "cap_at_last_valid",
                    ("cap_at_last_valid", "hold_last_clip_drive"),
                ),
            ),
            execute=_capability_to_envelope,
        ),
        FunctionSpec(
            function_id="lab.qss.fixed_line",
            version="1",
            inputs=(
                PortSpec("track_line", "object", "ds_m, curvature_inv_m; SI"),
                PortSpec("envelope", "object", "Lab GGV envelope SI"),
            ),
            outputs=(
                PortSpec("lap_time_s", "number", "s"),
                PortSpec("speed_mps", "number_array", "m/s"),
                PortSpec("lateral_accel_mps2", "number_array", "m/s^2"),
                PortSpec("iterations", "number", "count"),
                PortSpec("converged", "boolean", "dimensionless"),
                PortSpec("track_length_m", "number", "m"),
                PortSpec("max_lateral_utilisation", "number", "dimensionless"),
            ),
            parameters=(
                ParameterSpec(
                    "integrator",
                    "string",
                    "implicit_trapezoid",
                    ("implicit_trapezoid", "explicit_heun"),
                ),
            ),
            execute=_fixed_line_qss,
        ),
    )
)


def _topological_order(nodes: list[dict[str, Any]]) -> list[str]:
    by_id = {node.get("id"): node for node in nodes}
    if len(by_id) != len(nodes) or None in by_id or "" in by_id:
        raise GraphValidationError("node ids must be non-empty and unique")
    dependencies: dict[str, set[str]] = defaultdict(set)
    dependents: dict[str, set[str]] = defaultdict(set)
    for node_id, node in by_id.items():
        for binding in node.get("bindings", {}).values():
            if isinstance(binding, dict) and "node" in binding:
                dependency = binding["node"]
                if dependency not in by_id:
                    raise GraphValidationError(
                        f"node {node_id} references unknown node {dependency}"
                    )
                dependencies[node_id].add(dependency)
                dependents[dependency].add(node_id)
    ready = deque(sorted(node_id for node_id in by_id if not dependencies[node_id]))
    order = []
    while ready:
        node_id = ready.popleft()
        order.append(node_id)
        for child in sorted(dependents[node_id]):
            dependencies[child].remove(node_id)
            if not dependencies[child]:
                ready.append(child)
    if len(order) != len(by_id):
        raise GraphValidationError("Lab graph contains a dependency cycle")
    return order


def _parameters(spec: FunctionSpec, raw: Any, node_id: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GraphValidationError(f"parameters for node {node_id} must be an object")
    declared = {parameter.name: parameter for parameter in spec.parameters}
    extras = set(raw) - set(declared)
    if extras:
        raise GraphValidationError(f"unknown parameters for node {node_id}: {sorted(extras)}")
    resolved = {}
    for name, parameter in declared.items():
        value = raw.get(name, parameter.default)
        _check_value(value, parameter.kind, f"parameter {node_id}.{name}")
        if parameter.choices and value not in parameter.choices:
            raise GraphValidationError(
                f"parameter {node_id}.{name} must be one of {parameter.choices}"
            )
        resolved[name] = value
    return resolved


def run_graph(request: dict[str, Any], *, registry: FunctionRegistry = FUNCTIONS) -> GraphResult:
    if request.get("schema") != "parc.lab.graph/1":
        raise GraphValidationError("schema must be parc.lab.graph/1")
    inputs = request.get("inputs")
    nodes = request.get("nodes")
    outputs_spec = request.get("outputs")
    if (
        not isinstance(inputs, dict)
        or not isinstance(nodes, list)
        or not all(isinstance(node, dict) for node in nodes)
        or not isinstance(outputs_spec, dict)
    ):
        raise GraphValidationError("inputs, nodes and outputs must be objects/lists/objects")

    node_specs = {node.get("id"): node for node in nodes if isinstance(node, dict)}
    order = _topological_order(nodes)
    values: dict[str, dict[str, Any]] = {}
    provenance: dict[str, dict[str, Any]] = {}
    function_specs: dict[str, FunctionSpec] = {}

    for node_id in order:
        node = node_specs[node_id]
        spec = registry.get(node.get("function", ""), node.get("version", ""))
        function_specs[node_id] = spec
        bindings = node.get("bindings")
        if not isinstance(bindings, dict):
            raise GraphValidationError(f"bindings for node {node_id} must be an object")
        ports = {port.name: port for port in spec.inputs}
        if set(bindings) != set(ports):
            raise GraphValidationError(
                f"node {node_id} bindings must match input ports {sorted(ports)}"
            )
        node_inputs = {}
        input_provenance = []
        for port_name, binding in bindings.items():
            port = ports[port_name]
            if not isinstance(binding, dict) or len(binding) not in (1, 2):
                raise GraphValidationError(f"binding {node_id}.{port_name} is invalid")
            if set(binding) == {"input"}:
                input_name = binding["input"]
                if input_name not in inputs:
                    raise GraphValidationError(f"graph input {input_name} is missing")
                descriptor = inputs[input_name]
                if not isinstance(descriptor, dict) or set(descriptor) != {
                    "unit",
                    "value",
                    "provenance",
                }:
                    raise GraphValidationError(
                        f"graph input {input_name} must declare unit, value and provenance"
                    )
                if descriptor["unit"] != port.unit:
                    raise GraphValidationError(
                        f"unit mismatch for graph input {input_name}: expected {port.unit}, got {descriptor['unit']}"
                    )
                input_provenance.append(descriptor["provenance"])
                value = descriptor["value"]
            elif set(binding) == {"node", "output"}:
                source_node, output_name = binding["node"], binding["output"]
                source_spec = function_specs.get(source_node)
                if source_spec is None:
                    raise GraphValidationError(
                        f"dependency {source_node} must run before node {node_id}"
                    )
                source_port = next(
                    (item for item in source_spec.outputs if item.name == output_name), None
                )
                if source_port is None:
                    raise GraphValidationError(f"node {source_node} has no output {output_name}")
                if (source_port.kind, source_port.unit) != (port.kind, port.unit):
                    raise GraphValidationError(
                        f"unit/type mismatch from {source_node}.{output_name} to {node_id}.{port_name}"
                    )
                value = values[source_node][output_name]
                input_provenance.append(provenance[source_node])
            else:
                raise GraphValidationError(
                    f"binding {node_id}.{port_name} must name one graph input or node output"
                )
            _check_value(value, port.kind, f"input {node_id}.{port_name} ({port.unit})")
            node_inputs[port_name] = value

        raw_parameters = node.get("parameters", {})
        node_outputs, node_provenance = spec.execute(
            node_inputs, _parameters(spec, raw_parameters, node_id)
        )
        declared_outputs = {port.name: port for port in spec.outputs}
        if set(node_outputs) != set(declared_outputs):
            raise RuntimeError(
                f"registered function {spec.function_id} returned undeclared outputs"
            )
        for name, value in node_outputs.items():
            _check_value(value, declared_outputs[name].kind, f"output {node_id}.{name}")
        values[node_id] = node_outputs
        inherited_labels = []
        inherited_sources = []
        inherited_caveats = []
        for upstream in input_provenance:
            if not isinstance(upstream, dict):
                raise GraphValidationError(
                    f"provenance for node {node_id} inputs must be an object"
                )
            labels = upstream.get("evidence_class")
            source = upstream.get("source")
            sources = upstream.get("sources", [source] if source else [])
            if (
                not isinstance(labels, list)
                or not labels
                or any(label not in EVIDENCE_LABELS for label in labels)
                or not isinstance(sources, list)
                or not sources
                or any(not isinstance(item, str) or not item.strip() for item in sources)
            ):
                raise GraphValidationError(
                    f"provenance for node {node_id} inputs needs evidence_class and source"
                )
            inherited_labels.extend(labels)
            inherited_sources.extend(sources)
            if upstream.get("caveat"):
                inherited_caveats.append(str(upstream["caveat"]))
            inherited_caveats.extend(str(item) for item in upstream.get("caveats", []))
        local_labels = node_provenance.get("evidence_class", [])
        local_caveat = node_provenance.get("caveat")
        provenance[node_id] = {
            **node_provenance,
            "function": spec.function_id,
            "version": spec.version,
            "evidence_class": list(dict.fromkeys([*local_labels, *inherited_labels])),
            "sources": list(dict.fromkeys(inherited_sources)),
            "caveats": list(
                dict.fromkeys([*inherited_caveats, *([local_caveat] if local_caveat else [])])
            ),
        }

    outputs = {}
    for name, binding in outputs_spec.items():
        if not isinstance(binding, dict) or set(binding) != {"node", "output"}:
            raise GraphValidationError(f"graph output {name} must reference a node output")
        node_id, output_name = binding["node"], binding["output"]
        if node_id not in values or output_name not in values[node_id]:
            raise GraphValidationError(f"graph output {name} references an unknown node output")
        outputs[name] = values[node_id][output_name]
    return GraphResult(outputs=outputs, nodes=values, provenance=provenance)

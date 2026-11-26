"""SimulationRequest (LLD 4.2), the W0 subset."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from parc.runs.canonical import canonical_json, content_hash

RunKind = Literal[
    "world_race", "lab_qss", "lab_ocp", "lab_strategy_search", "calibration", "comparison"
]
Engine = Literal["world_full_physics", "lab_qss", "lab_ocp", "lab_race_surrogate"]
Fidelity = Literal["full_physics", "reduced_optimisation", "reduced_monte_carlo"]

# The only allowed (run_kind, engine, fidelity) combinations. Anything else is rejected.
ALLOWED_COMBINATIONS: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("world_race", "world_full_physics", "full_physics"),
        ("lab_qss", "lab_qss", "reduced_optimisation"),
        ("lab_ocp", "lab_ocp", "reduced_optimisation"),
        ("lab_strategy_search", "lab_race_surrogate", "reduced_monte_carlo"),
        ("calibration", "lab_qss", "reduced_optimisation"),
        ("calibration", "lab_race_surrogate", "reduced_monte_carlo"),
        ("comparison", "world_full_physics", "full_physics"),
        ("comparison", "lab_qss", "reduced_optimisation"),
        ("comparison", "lab_race_surrogate", "reduced_monte_carlo"),
    }
)

_CONFIG_HASH = re.compile(r"sha256:[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_EXCLUDED_FROM_HASH = {"request_id", "created_at_utc"}

# Version of the canonical serialisation and hashed-body layout. Bump on any change to
# either; it is part of every request hash, so old and new hashes can never collide.
CANONICALIZATION_VERSION = 1


def _freeze(value: Any) -> Any:
    """Recursively turn dicts into read-only mappings and lists into tuples."""
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, list | tuple):
        return tuple(_freeze(v) for v in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _thaw(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [_thaw(v) for v in value]
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Cut(_Strict):
    mode: Literal["ex_ante", "ex_post", "not_applicable"] = "not_applicable"
    event_id: str | None = Field(default=None, min_length=1)
    session_id: str | None = Field(default=None, min_length=1)
    lap_number: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def ex_ante_is_complete(self) -> Cut:
        if self.mode == "ex_ante" and None in (self.event_id, self.session_id, self.lap_number):
            raise ValueError("an ex_ante cut needs event_id, session_id and lap_number")
        return self


class Inputs(_Strict):
    world_export_refs: tuple[str, ...] = ()
    model_bundle_ref: str | None = None
    scenario_bundle_ref: str | None = None


class Execution(_Strict):
    seed: int
    replicate_count: int = Field(default=1, ge=1)
    max_runtime_s: float = Field(gt=0)
    resource_profile: str = Field(min_length=1)
    output_profile: Literal["summary", "race", "traces", "full"]


class Solver(_Strict):
    name: str | None = None
    version: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("options", mode="after")
    @classmethod
    def _freeze_options(cls, value: dict[str, Any]) -> Any:
        return _freeze(value)

    @field_serializer("options")
    def _thaw_options(self, value: Any) -> Any:
        return _thaw(value)


class SimulationRequest(_Strict):
    schema_version: Literal["1.0"]
    request_id: str = Field(min_length=1)
    run_kind: RunKind
    engine: Engine
    fidelity: Fidelity
    created_at_utc: datetime
    parent_run_id: str | None = None
    cut: Cut = Field(default_factory=Cut)
    configuration: dict[str, str] = Field(min_length=1)
    inputs: Inputs = Field(default_factory=Inputs)
    execution: Execution
    solver: Solver = Field(default_factory=Solver)
    world_commit: str | None = None

    @field_validator("configuration", mode="after")
    @classmethod
    def _freeze_configuration(cls, value: dict[str, str]) -> Any:
        return _freeze(value)

    @field_serializer("configuration")
    def _thaw_configuration(self, value: Any) -> Any:
        return _thaw(value)

    @model_validator(mode="after")
    def check_contract(self) -> SimulationRequest:
        if (self.run_kind, self.engine, self.fidelity) not in ALLOWED_COMBINATIONS:
            raise ValueError(
                f"unsupported combination run_kind={self.run_kind} engine={self.engine} "
                f"fidelity={self.fidelity}"
            )
        stamp = self.created_at_utc
        if stamp.tzinfo is None or stamp.utcoffset() != UTC.utcoffset(stamp):
            raise ValueError("created_at_utc must be a timezone-aware UTC time")
        for name, value in self.configuration.items():
            if not _CONFIG_HASH.fullmatch(value):
                raise ValueError(f"configuration {name!r} is not a sha256:<64 hex> hash")
        if self.world_commit is not None and not _COMMIT.fullmatch(self.world_commit):
            raise ValueError("world_commit must be a full 40-character lowercase hex SHA")
        if self.engine == "world_full_physics" and self.world_commit is None:
            raise ValueError("world_full_physics runs require world_commit")
        return self


def request_document(request: SimulationRequest) -> dict[str, Any]:
    """The full document stored as request.json (canonical JSON of this is the snapshot)."""
    return {
        "canonicalization_version": CANONICALIZATION_VERSION,
        "request_schema_version": request.schema_version,
        "request": request.model_dump(mode="json"),
    }


def hashed_body(request: SimulationRequest) -> dict[str, Any]:
    """The body that is hashed: the document minus request_id and created_at_utc."""
    return {
        "canonicalization_version": CANONICALIZATION_VERSION,
        "request_schema_version": request.schema_version,
        "request": request.model_dump(mode="json", exclude=_EXCLUDED_FROM_HASH),
    }


def request_hash(request: SimulationRequest) -> str:
    """sha256 of the canonical JSON of ``hashed_body(request)``.

    The body is ``canonicalization_version``, ``request_schema_version`` and the request
    content EXCLUDING request_id and created_at_utc. Those two identify one submission, not
    its content, so two submissions with identical content get an identical hash. Everything
    else (seed, configuration hashes, cut, parent_run_id, solver options, world_commit) is
    part of the hash. The version fields mean a change of serialisation or schema changes
    every hash instead of silently colliding with old ones.
    """
    return content_hash(canonical_json(hashed_body(request)))

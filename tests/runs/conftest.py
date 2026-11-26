from datetime import UTC, datetime

import pytest

from parc.runs.request import SimulationRequest

HASH = "sha256:" + "a" * 64
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def make_request_dict(**overrides):
    base = {
        "schema_version": "1.0",
        "request_id": "req-1",
        "run_kind": "lab_qss",
        "engine": "lab_qss",
        "fidelity": "reduced_optimisation",
        "created_at_utc": datetime(2026, 11, 26, 12, 0, tzinfo=UTC),
        "parent_run_id": None,
        "cut": {"mode": "not_applicable"},
        "configuration": {
            "car_config_hash": HASH,
            "rules_config_hash": "sha256:" + "b" * 64,
        },
        "inputs": {},
        "execution": {
            "seed": 20261125,
            "replicate_count": 1,
            "max_runtime_s": 900,
            "resource_profile": "local_cpu",
            "output_profile": "summary",
        },
        "solver": {},
    }
    base.update(overrides)
    return base


@pytest.fixture
def request_dict():
    return make_request_dict()


@pytest.fixture
def request_obj(request_dict):
    return SimulationRequest.model_validate(request_dict)


@pytest.fixture
def store(tmp_path):
    from parc.runs.store import RunStore

    return RunStore(tmp_path / "store")

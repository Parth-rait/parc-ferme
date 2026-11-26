import copy

import pytest
from pydantic import ValidationError

from parc.runs.request import SimulationRequest, request_hash

from .conftest import COMMIT, make_request_dict


def build(**overrides):
    return SimulationRequest.model_validate(make_request_dict(**overrides))


def test_valid_request(request_obj):
    assert request_obj.engine == "lab_qss"


@pytest.mark.parametrize("bad", ["sha256:abc", "abc", "sha256:" + "A" * 64, "md5:" + "a" * 32])
def test_invalid_config_hash_rejected(bad):
    with pytest.raises(ValidationError):
        build(configuration={"car_config_hash": bad})


def test_missing_config_hash_rejected():
    with pytest.raises(ValidationError):
        build(configuration={})


def test_unknown_kind_engine_pair_rejected():
    with pytest.raises(ValidationError):
        build(run_kind="lab_qss", engine="lab_ocp", fidelity="reduced_optimisation")
    with pytest.raises(ValidationError):
        build(run_kind="world_race", engine="lab_qss", fidelity="reduced_optimisation")
    with pytest.raises(ValidationError):
        build(run_kind="bogus")


def test_extra_field_rejected():
    with pytest.raises(ValidationError):
        build(command="rm -rf /")


def world(**overrides):
    return build(
        run_kind="world_race",
        engine="world_full_physics",
        fidelity="full_physics",
        **overrides,
    )


def test_world_run_needs_full_commit():
    assert world(world_commit=COMMIT).world_commit == COMMIT
    for bad in (None, "abc1234", COMMIT.upper(), COMMIT + "0"):
        with pytest.raises(ValidationError):
            world(world_commit=bad)
    with pytest.raises(ValidationError):
        world()


def test_ex_ante_requires_complete_cut():
    full = {"mode": "ex_ante", "event_id": "e", "session_id": "s", "lap_number": 38}
    assert build(cut=full).cut.lap_number == 38
    for key in ("event_id", "session_id", "lap_number"):
        partial = {k: v for k, v in full.items() if k != key}
        with pytest.raises(ValidationError):
            build(cut=partial)


def test_request_hash_ignores_id_and_time_but_not_content(request_dict):
    base = SimulationRequest.model_validate(request_dict)
    other = copy.deepcopy(request_dict)
    other["request_id"] = "different"
    other["created_at_utc"] = other["created_at_utc"].replace(year=2027)
    same = SimulationRequest.model_validate(other)
    assert request_hash(base) == request_hash(same)
    assert request_hash(base).startswith("sha256:")

    seeded = copy.deepcopy(request_dict)
    seeded["execution"]["seed"] += 1
    assert request_hash(base) != request_hash(SimulationRequest.model_validate(seeded))


def test_request_is_frozen(request_obj):
    with pytest.raises(ValidationError):
        request_obj.engine = "lab_ocp"

"""Tests for the registered QSS input set (parc.world.qss_inputs/1).

Every fixture is generated here, in a tmp_path source tree. The generator never imports the code under test.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pytest

from parc.world.qss_inputs import (
    SCHEMA,
    QssInputError,
    stage_inputs,
    track_line_input,
    validate_registration,
)

REPO = Path(__file__).resolve().parents[2]
GGV_FIXTURE = REPO / "contracts" / "lab" / "v1" / "fixtures" / "world_ggv_capability_v1.json"
WORLD_COMMIT = "70b4bf7fb42e410c91782687f49af1bb3ae0161b"
TRACK = "synthetic_circle"
SET_ID = "synthetic_set"
REG_REL = f"outputs/world_inputs/{SET_ID}/qss_inputs.json"
COLUMNS = [
    "race_id",
    "driver_id",
    "sample_index",
    "elapsed_time_s",
    "lap_number",
    "distance_m",
    "cumulative_distance_m",
    "speed_mps",
    "x_m",
    "y_m",
    "z_m",
    "yaw_rad",
    "roll_rad",
    "pitch_rad",
    "longitudinal_accel_mps2",
    "lateral_accel_mps2",
    "vertical_accel_mps2",
    "throttle_fraction",
    "brake_fraction",
    "steering_input",
    "gear",
    "engine_rpm",
]
N_SAMPLES = 40


def _digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, doc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return path


def make_source(
    src: Path,
    *,
    radius: float = 80.0,
    lap: int = 2,
    first_speed: float = 40.0,
    first_distance: float = 1.0,
    events: list | None = None,
    pit_lap: bool = False,
    track_state: str = "green",
    dry: bool = True,
    ggv_kind: str = "capability",
    ggv_origin: str = "world",
    ggv_label: str = "MODELLED",
    ggv_commit: str = WORLD_COMMIT,
    ggv_car: str = "f12026-car",
    export_commit: str = WORLD_COMMIT,
    export_track: str = TRACK,
    track_hash: str | None | object = "geometry",
    pack_id: str = TRACK,
    pack_asset_sha: str = "bare",
    bad_trace_digest: bool = False,
    run_input_hash: str | None = None,
) -> Path:
    """Write a synthetic World track pack, GGV capability, and single-driver World run under ``src``."""
    # --- track pack: a closed circle of radius `radius` metres, 64 samples, 12 m road width
    pack = src / "pack"
    samples = []
    for k in range(64):
        theta = 2 * math.pi * k / 64
        samples.append({"p": [radius * math.cos(theta), 0.0, radius * math.sin(theta)], "w": 12.0})
    track_path = _write(
        pack / "track_data.json", {"metadata": {"shortName": TRACK}, "samples": samples}
    )
    track_bare = _digest(track_path).split(":", 1)[1]
    if pack_asset_sha == "bare":
        asset = track_bare
    elif pack_asset_sha == "prefixed":
        asset = "sha256:" + track_bare
    else:
        asset = "0" * 64
    _write(
        pack / "manifest.json",
        {
            "id": pack_id,
            "assets": [{"path": "track_data.json", "sha256": asset, "status": "GENERATED"}],
        },
    )

    # --- GGV capability: the contract fixture, edited for this scenario
    ggv_doc = json.loads(GGV_FIXTURE.read_text(encoding="utf-8"))
    ggv_doc["manifest"]["export_kind"] = ggv_kind
    ggv_doc["manifest"]["provenance"]["origin"] = ggv_origin
    ggv_doc["manifest"]["provenance"]["label"] = ggv_label
    ggv_doc["manifest"]["world_commit"] = ggv_commit
    ggv_doc["context"]["car_id"] = ggv_car
    ggv_doc["context"]["dry"] = dry
    _write(src / "ggv" / "ggv_capability.json", ggv_doc)

    # --- World run: export, inputs, run record
    run = src / "run"
    export = run / "export"
    traces = export / "traces"
    rows = []
    for i in range(N_SAMPLES):
        theta = 0.02 * i
        speed = first_speed
        rows.append(
            [
                "race-test",
                "REF",
                i,
                round(0.1 * i, 6),
                lap,
                first_distance + 4.0 * i,
                first_distance + 4.0 * i,
                speed,
                radius * math.cos(theta),
                0.0,
                radius * math.sin(theta),
                theta,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                0.8,
                0.0,
                0.0,
                7,
                9000.0,
            ]
        )
    trace_path = _write(traces / "REF.json", rows)
    laps_rows = [
        {
            "race_id": "race-test",
            "driver_id": "REF",
            "lap_number": 1,
            "lap_time_s": 3.9,
            "compound_id": "soft",
            "fuel_mass_kg": 84.0,
            "pit_in": False,
            "pit_out": False,
            "track_state": "green",
        },
        {
            "race_id": "race-test",
            "driver_id": "REF",
            "lap_number": 2,
            "lap_time_s": 3.9,
            "compound_id": "soft",
            "fuel_mass_kg": 82.69,
            "pit_in": pit_lap,
            "pit_out": False,
            "track_state": track_state,
        },
    ]
    laps_path = _write(export / "laps.json", laps_rows)
    race_path = _write(
        export / "race.json",
        {
            "schema_version": "1.0",
            "world_commit": export_commit,
            "cars": [],
            "final_order": [],
            "inputs": {},
        },
    )
    if track_hash == "geometry":
        cfg_track = {
            "hash": _digest(track_path),
            "availability": {"status": "available", "reason": None},
        }
    else:
        cfg_track = {"hash": track_hash, "availability": {"status": "available", "reason": None}}
    export_manifest = {
        "export_kind": "replay",
        "provenance": {
            "origin": "world",
            "label": "MODELLED",
            "caveat": "World simulation output.",
        },
        "world_commit": export_commit,
        "track_id": export_track,
        "race_id": "race-test",
        "seed": 1,
        "trace_sample_interval_s": 0.1,
        "config_hashes": {"track": cfg_track, "car": {"hash": None}},
        "tables": {"traces": {"availability": {"status": "available"}}},
        "replay": {
            "trace": {"format": "arrays", "columns_order": COLUMNS},
            "files": [
                {
                    "path": "traces/REF.json",
                    "sha256": "sha256:" + "1" * 64 if bad_trace_digest else _digest(trace_path),
                }
            ],
        },
    }
    manifest_path = _write(export / "manifest.json", export_manifest)
    inputs = run / "inputs"
    inputs_docs = {
        "field.json": {
            "schema": "parc.world-field-json/1",
            "drivers": [{"code": "REF", "pace": 1.0, "name": "Reference Driver"}],
        },
        "pit_plan.json": {"schema": "parc.pit-plan/1", "stops": []},
        "race_events.json": {"schema": "parc.race-events/1", "events": events or []},
        "run_request.json": {"schema": "parc.run-request/1"},
    }
    input_files = {}
    for name, doc in inputs_docs.items():
        p = _write(inputs / name, doc)
        input_files[name] = _digest(p)
    if run_input_hash is not None:
        input_files["field.json"] = run_input_hash
    _write(
        run / "w6_run.json",
        {
            "run_id": "w6-synthetic",
            "origin": "world",
            "status": "finished",
            "exit_code": 0,
            "circuit": export_track,
            "argv": ["node", "race-export.ts", "--track", export_track, "--car", "f12026-car"],
            "export_manifest": {"world_commit": export_commit},
            "export_files": {
                "manifest.json": _digest(manifest_path),
                "laps.json": _digest(laps_path),
                "race.json": _digest(race_path),
            },
            "input_files": input_files,
        },
    )
    return src


def stage(
    root: Path,
    src: Path,
    *,
    lap: int = 2,
    driver: str = "REF",
    ds: float = 5.0,
    window: float = 60.0,
    set_id: str = SET_ID,
) -> Path:
    return stage_inputs(
        root,
        set_id=set_id,
        ggv=src / "ggv" / "ggv_capability.json",
        track_pack_dir=src / "pack",
        world_run_dir=src / "run",
        driver_code=driver,
        lap_number=lap,
        ds_m=ds,
        curvature_window_m=window,
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "root"
    r.mkdir()
    return r


@pytest.fixture
def src(tmp_path: Path) -> Path:
    return make_source(tmp_path / "src")


def test_registration_passes_and_is_consistent(root: Path, src: Path) -> None:
    reg_path = stage(root, src)
    assert reg_path == root / REG_REL
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    assert reg["schema"] == SCHEMA
    assert reg["set_id"] == SET_ID
    assert reg["geometry"]["track_id"] == TRACK
    assert reg["geometry"]["processing"]["label"] == "ASSUMED"

    v = validate_registration(root, REG_REL)
    assert v.track_id == TRACK
    assert v.geometry_sha256 == _digest(src / "pack" / "track_data.json")
    assert v.replay["session"]["vehicle_id"] == "f12026-car"
    assert v.replay["session"]["track_id"] == TRACK
    assert v.compatibility["compound"]["status"] == "matched"
    assert v.compatibility["track_id"]["status"] == "recorded_difference"
    assert v.compatibility["fuel_mass_kg"]["status"] == "recorded_difference"
    assert v.compatibility["car_config_hash"]["status"] == "unavailable"
    assert v.compatibility["driver_pace"]["status"] == "recorded_difference"
    assert v.compatibility["top_speed_mps"]["status"] == "recorded_difference"
    assert v.limitations[-1].startswith("World and QSS outputs are MODELLED")
    assert "outputs/world_inputs/synthetic_set/ggv/ggv_capability.json" in v.file_hashes


def test_track_line_input_labels_are_modelled_and_assumed(root: Path, src: Path) -> None:
    stage(root, src)
    line = track_line_input(validate_registration(root, REG_REL))
    assert line["unit"] == "ds_m, curvature_inv_m; SI"
    assert set(line["value"]) == {"ds_m", "curvature_inv_m", "name"}
    assert line["value"]["name"] == TRACK
    assert line["provenance"]["evidence_class"] == ["MODELLED", "ASSUMED"]
    assert line["provenance"]["source"] == f"outputs/world_inputs/{SET_ID}/geometry/track_data.json"
    text = json.dumps(line)
    assert "MEASURED" not in text
    assert "SYNTHETIC" not in text


def test_registration_is_byte_reproducible(tmp_path: Path, src: Path) -> None:
    first = tmp_path / "a"
    second = tmp_path / "b"
    first.mkdir()
    second.mkdir()
    stage(first, src)
    stage(second, src)
    assert (first / REG_REL).read_bytes() == (second / REG_REL).read_bytes()


def test_refuses_to_overwrite_existing_set(root: Path, src: Path) -> None:
    stage(root, src)
    before = (root / REG_REL).read_bytes()
    with pytest.raises(QssInputError, match="already exists"):
        stage(root, src)
    assert (root / REG_REL).read_bytes() == before


def test_refuses_bad_set_id(root: Path, src: Path) -> None:
    with pytest.raises(QssInputError, match="set_id"):
        stage(root, src, set_id="bad/id")


def test_failed_stage_leaves_no_directory(root: Path, tmp_path: Path) -> None:
    bad = make_source(tmp_path / "bad", lap=1, first_speed=0.0, first_distance=-6.0)
    with pytest.raises(QssInputError, match="standing start"):
        stage(root, bad, lap=1)
    assert not (root / "outputs" / "world_inputs" / SET_ID).exists()


@pytest.mark.parametrize(
    "relpath",
    [
        "/abs/outputs/world_inputs/synthetic_set/qss_inputs.json",
        "outputs/world_inputs/../world_inputs/synthetic_set/qss_inputs.json",
        "outputs/other/synthetic_set/qss_inputs.json",
    ],
)
def test_refuses_bad_registration_paths(root: Path, src: Path, relpath: str) -> None:
    stage(root, src)
    with pytest.raises(QssInputError):
        validate_registration(root, relpath)


def test_refuses_symlink_escaping_set_directory(root: Path, src: Path, tmp_path: Path) -> None:
    stage(root, src)
    staged = root / f"outputs/world_inputs/{SET_ID}/ggv/ggv_capability.json"
    outside = tmp_path / "outside.json"
    outside.write_bytes(staged.read_bytes())
    staged.unlink()
    staged.symlink_to(outside)
    with pytest.raises(QssInputError, match="resolves outside the set directory"):
        validate_registration(root, REG_REL)


def test_refuses_modified_staged_file(root: Path, src: Path) -> None:
    stage(root, src)
    trace = root / f"outputs/world_inputs/{SET_ID}/world_run/export/traces/REF.json"
    trace.write_bytes(b"[]")
    with pytest.raises(QssInputError, match="sha256 mismatch"):
        validate_registration(root, REG_REL)


def test_refuses_registration_pack_id_mismatch(root: Path, src: Path) -> None:
    stage(root, src)
    reg_path = root / REG_REL
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    reg["geometry"]["track_id"] = "other_circuit"
    reg_path.write_text(json.dumps(reg, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(QssInputError, match="pack manifest id"):
        validate_registration(root, REG_REL)


@pytest.mark.parametrize("pack_asset_sha", ["bare", "prefixed"])
def test_accepts_pack_asset_hash_in_either_form(
    root: Path, tmp_path: Path, pack_asset_sha: str
) -> None:
    s = make_source(tmp_path / "src_form", pack_asset_sha=pack_asset_sha)
    stage(root, s)
    assert validate_registration(root, REG_REL).track_id == TRACK


def test_refuses_wrong_pack_asset_hash(root: Path, tmp_path: Path) -> None:
    s = make_source(tmp_path / "src_wrong", pack_asset_sha="wrong")
    with pytest.raises(QssInputError, match="asset hash"):
        stage(root, s)


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"ggv_kind": "replay"}, "World capability export"),
        ({"ggv_origin": "measured"}, "World capability export"),
        ({"ggv_label": "MEASURED"}, "World capability export"),
        ({"ggv_commit": "not-a-commit"}, "40-hex"),
        ({"ggv_commit": "a" * 40}, "differs from the World export"),
    ],
)
def test_refuses_bad_ggv_source(tmp_path: Path, root: Path, kwargs: dict, match: str) -> None:
    s = make_source(tmp_path / "src_ggv", **kwargs)
    with pytest.raises(QssInputError, match=match):
        stage(root, s)


def test_refuses_car_mismatch(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_car", ggv_car="other-car")
    with pytest.raises(QssInputError, match="car_id"):
        stage(root, s)


def test_refuses_null_track_config_hash(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_null", track_hash=None)
    with pytest.raises(QssInputError, match="config hash"):
        stage(root, s)


def test_refuses_replay_track_differs_from_geometry(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_track", export_track="other_circuit")
    with pytest.raises(QssInputError, match="replay track_id"):
        stage(root, s)


def test_refuses_run_input_hash_mismatch(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_input", run_input_hash="sha256:" + "0" * 64)
    with pytest.raises(QssInputError, match="field.json"):
        stage(root, s)


def test_refuses_world_replay_build_error(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_replay", bad_trace_digest=True)
    with pytest.raises(QssInputError, match="World replay refused.*checksum"):
        stage(root, s)


def test_refuses_standing_start_lap_one(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_lap1", lap=1, first_speed=0.0, first_distance=-6.0)
    with pytest.raises(QssInputError, match="standing start"):
        stage(root, s, lap=1)


def test_refuses_slow_first_frame(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_slow", first_speed=0.5)
    with pytest.raises(QssInputError, match="below 5.0 m/s"):
        stage(root, s)


def test_refuses_negative_first_distance(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_neg", first_distance=-6.0)
    with pytest.raises(QssInputError, match="distance_m"):
        stage(root, s)


def test_refuses_race_events(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_events", events=[{"type": "safety_car", "lap": 2}])
    with pytest.raises(QssInputError, match="race events"):
        stage(root, s)


def test_refuses_pit_lap(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_pit", pit_lap=True)
    with pytest.raises(QssInputError, match="pit"):
        stage(root, s)


def test_refuses_non_green_lap(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_green", track_state="safety_car")
    with pytest.raises(QssInputError, match="not green"):
        stage(root, s)


def test_refuses_not_dry_context(tmp_path: Path, root: Path) -> None:
    s = make_source(tmp_path / "src_wet", dry=False)
    with pytest.raises(QssInputError, match="dry"):
        stage(root, s)


def test_refuses_geometry_tighter_than_lowest_envelope_speed(tmp_path: Path, root: Path) -> None:
    # R = 10 m gives |kappa| = 0.1 1/m, above lateral_max(15 m/s) / 15^2 (about 0.081 1/m).
    s = make_source(tmp_path / "src_tight", radius=10.0)
    with pytest.raises(QssInputError, match=r"node at .* m has radius \d+\.\d m"):
        stage(root, s, window=0.0)


def test_limitations_never_call_simulated_inputs_measured(root: Path, src: Path) -> None:
    stage(root, src)
    v = validate_registration(root, REG_REL)
    track_notes = [s for s in v.limitations if s.startswith("track_id ")]
    assert track_notes, v.limitations
    assert (
        "the GGV was swept on a simulated flat pad; the World run is on a circuit" in track_notes[0]
    )
    for s in v.limitations:
        low = s.lower()
        assert "measured" not in low or "against measured telemetry" in low, s

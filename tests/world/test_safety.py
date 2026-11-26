"""W0 safety checks: the executed tree, installed dependencies, node identity, validator identity."""

import hashlib
import json
import math
from pathlib import Path

import pytest

from parc.runs.orchestrator import run_request
from parc.runs.status import RunStatus
from parc.runs.store import RunStore
from parc.world import engine as E
from parc.world import validate as V
from parc.world.engine import WorldRaceEngine

from .test_engine import (
    COMMIT,
    EXPECTED,
    FakeAdapter,
    good_race,
    make_request,
    needs_node,
    run_checks,
)

S = RunStatus


def _h(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_world(root: Path, *, deps: bool = True) -> Path:
    """A small fake World: two manifest files, a parc scripts dir, a lock and installed deps."""
    world = root / "world"
    (world / "src").mkdir(parents=True)
    (world / "scripts/parc").mkdir(parents=True)
    (world / "UPSTREAM.json").write_text(json.dumps({"pinned_sha": COMMIT}))
    files = {"src/a.ts": b"export const a = 1;\n", "LICENSE": b"licence\n"}
    for rel, data in files.items():
        (world / rel).write_bytes(data)
    (world / "MANIFEST.sha256").write_text(
        "".join(f"{_h(d)}  {rel}\n" for rel, d in sorted(files.items()))
    )
    (world / "scripts/parc/race-canonical.ts").write_text("// parc\n")
    pkgs = {
        "": {"name": "fake", "version": "1.0.0"},
        "node_modules/left": {"version": "1.2.3", "integrity": "sha512-AAA", "dev": True},
        "node_modules/right": {"version": "2.0.0", "integrity": "sha512-BBB"},
    }
    (world / "package-lock.json").write_text(json.dumps({"lockfileVersion": 3, "packages": pkgs}))
    if deps:
        installed = {k: v for k, v in pkgs.items() if k}
        (world / "node_modules").mkdir()
        (world / "node_modules/.package-lock.json").write_text(
            json.dumps({"lockfileVersion": 3, "packages": installed})
        )
    return world


def test_good_fake_tree_has_no_problems(tmp_path):
    assert E.executed_tree_problems(make_world(tmp_path)) == []


def test_changed_manifest_file_is_named(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_text("tampered")
    problems = E.executed_tree_problems(world)
    assert any("src/a.ts" in p and "changed" in p for p in problems)


def test_missing_manifest_file_is_named(tmp_path):
    world = make_world(tmp_path)
    (world / "LICENSE").unlink()
    assert any("LICENSE" in p and "missing" in p for p in E.executed_tree_problems(world))


def test_only_first_ten_offenders_are_named(tmp_path):
    world = make_world(tmp_path)
    lines = []
    for i in range(15):
        (world / f"f{i:02d}.txt").write_text("x")
        lines.append(f"{'0' * 64}  f{i:02d}.txt\n")
    with (world / "MANIFEST.sha256").open("a") as fh:
        fh.writelines(lines)
    problems = E.manifest_problems(world)
    assert len(problems) == 1
    assert "f09.txt" in problems[0] and "f10.txt" not in problems[0]
    assert "15" in problems[0]


def test_missing_installed_lock_means_dependencies_not_installed(tmp_path):
    world = make_world(tmp_path, deps=False)
    assert any("dependencies not installed" in p for p in E.executed_tree_problems(world))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p["node_modules/left"].update(version="9.9.9"),
        lambda p: p["node_modules/left"].update(integrity="sha512-ZZZ"),
        lambda p: p.update({"node_modules/extra": {"version": "1.0.0", "integrity": "sha512-C"}}),
    ],
    ids=["version", "integrity", "extra package"],
)
def test_installed_dependency_mismatch_is_rejected(tmp_path, mutate):
    world = make_world(tmp_path)
    path = world / "node_modules/.package-lock.json"
    doc = json.loads(path.read_text())
    mutate(doc["packages"])
    path.write_text(json.dumps(doc))
    assert any("node_modules" in p for p in E.executed_tree_problems(world))


def test_installed_subset_of_lock_is_fine(tmp_path):
    """npm skips optional packages that do not apply to this platform."""
    world = make_world(tmp_path)
    path = world / "node_modules/.package-lock.json"
    doc = json.loads(path.read_text())
    del doc["packages"]["node_modules/right"]
    path.write_text(json.dumps(doc))
    assert E.executed_tree_problems(world) == []


def test_parc_scripts_hash_changes_with_content_name_and_extra_files(tmp_path):
    world = make_world(tmp_path)
    base = E.parc_scripts_sha256(world)
    assert base == E.parc_scripts_sha256(world)
    f = world / "scripts/parc/race-canonical.ts"
    f.write_text("// changed\n")
    changed = E.parc_scripts_sha256(world)
    assert changed != base
    (world / "scripts/parc/new.ts").write_text("")
    added = E.parc_scripts_sha256(world)
    assert added not in (base, changed)
    f.rename(world / "scripts/parc/renamed.ts")
    assert E.parc_scripts_sha256(world) != added


def test_validate_rejects_a_bad_tree_with_the_reason(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_text("tampered")
    problems = WorldRaceEngine(world_dir=world).validate(make_request())
    assert any("src/a.ts" in p for p in problems)


def test_validate_accepts_a_good_fake_tree(tmp_path):
    assert WorldRaceEngine(world_dir=make_world(tmp_path)).validate(make_request()) == []


@needs_node
def test_a_bad_tree_ends_rejected_and_nothing_runs(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_text("tampered")
    adapter = FakeAdapter()
    store = RunStore(tmp_path / "store")
    run_id = run_request(store, WorldRaceEngine(adapter=adapter, world_dir=world), make_request())
    assert store.status(run_id) is S.REJECTED
    assert adapter.calls == []


@needs_node
def test_provenance_records_tree_node_and_dependency_identity(tmp_path):
    world = make_world(tmp_path)
    staging = tmp_path / "stage"
    staging.mkdir()
    WorldRaceEngine(adapter=FakeAdapter(), world_dir=world).execute(make_request(), staging)
    stable = json.loads((staging / "provenance.json").read_bytes())["stable"]
    node = Path(stable["node_executable"])
    assert stable["node_binary_sha256"] == "sha256:" + _h(node.resolve().read_bytes())
    assert stable["parc_scripts_sha256"] == E.parc_scripts_sha256(world)
    assert stable["installed_dependencies_sha256"] == "sha256:" + _h(
        (world / "node_modules/.package-lock.json").read_bytes()
    )
    assert stable["node_version"].startswith("v")


# ---- validator additions ---------------------------------------------------------------------


def test_duplicate_car_codes_are_rejected():
    race = good_race(cars=2)
    race["cars"][1]["code"] = race["cars"][0]["code"]
    race["final_order"] = [race["cars"][0]["code"]] * 2
    _, checks = run_checks(race)
    assert "unique_car_codes" in [c["name"] for c in checks if not c["ok"]]


def test_result_count_must_match_the_effective_car_count():
    race = good_race(cars=3)
    race["inputs"]["cars"] = 2  # the file itself says it raced two
    expected = {**EXPECTED, "cars": 3}
    _, checks = V.validate_race_output(race, expected, COMMIT)
    assert "result_count" in [c["name"] for c in checks if not c["ok"]]
    race = good_race(cars=2)
    race["final_order"] = race["final_order"][:1]
    _, checks = run_checks(race)
    assert "result_count" in [c["name"] for c in checks if not c["ok"]]


def test_good_race_passes_new_checks():
    ok, checks = run_checks(good_race())
    assert ok, [c for c in checks if not c["ok"]]
    names = {c["name"] for c in checks}
    assert {"unique_car_codes", "result_count"} <= names


@pytest.mark.parametrize("bad", [math.inf, -math.inf])
def test_infinity_anywhere_is_rejected(bad, tmp_path):
    race = good_race()
    race["cars"][0]["extra"] = {"deep": [1.0, bad]}
    _, checks = run_checks(race)
    assert "no_nan" in [c["name"] for c in checks if not c["ok"]]
    # and as a token in the file itself
    text = json.dumps(race)
    path = tmp_path / "race.json"
    path.write_text(text)  # json.dumps writes Infinity / -Infinity
    assert "Infinity" in text
    ok, checks = V.validate_race_file(path, EXPECTED | {"laps": 2}, COMMIT)
    assert ok is False and checks[0]["name"] == "parse"


# ---- validator code identity -----------------------------------------------------------------


def test_validator_hash_is_of_the_validator_file():
    assert V.validator_code_sha256() == "sha256:" + _h(Path(V.__file__).read_bytes())


@needs_node
def test_report_records_validator_hash_and_verify_flags_a_different_build(tmp_path):
    store = RunStore(tmp_path / "store")
    engine = WorldRaceEngine(adapter=FakeAdapter())
    run_id = run_request(store, engine, make_request())
    assert store.status(run_id) is S.COMPLETED, store.failure_reason(run_id)
    report_path = store.run_dir(run_id) / "validation/report.json"
    report = json.loads(report_path.read_bytes())
    assert report["validator_code_sha256"] == V.validator_code_sha256()
    assert store.verify_completed(run_id, extra_check=engine.verify_run_dir) == []

    class OtherBuild(WorldRaceEngine):
        def current_validator_sha256(self) -> str:
            return "sha256:" + "0" * 64

    problems = store.verify_completed(run_id, extra_check=OtherBuild().verify_run_dir)
    assert any("different validator build" in p for p in problems)


@needs_node
def test_check_outputs_fails_on_a_report_from_another_validator_build(tmp_path):
    engine = WorldRaceEngine(adapter=FakeAdapter())
    staging = tmp_path / "stage"
    staging.mkdir()
    request = make_request()
    engine.execute(request, staging)
    (staging / "validation").mkdir()
    report = {"validator_code_sha256": "sha256:" + "1" * 64}
    (staging / "validation/report.json").write_text(json.dumps(report))
    ok, checks = engine.check_outputs(request, staging)
    assert ok is False
    assert "validator_build_matches" in [c["name"] for c in checks if not c["ok"]]
    report["validator_code_sha256"] = V.validator_code_sha256()
    (staging / "validation/report.json").write_text(json.dumps(report))
    ok, checks = engine.check_outputs(request, staging)
    assert ok is True, [c for c in checks if not c["ok"]]

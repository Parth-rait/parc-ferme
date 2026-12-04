"""The executed-tree check with Parc Fermé's patch set (W2 T5).

MANIFEST.sha256 stays the upstream record. world/PATCHES.json lists each inherited file Parc Fermé patched, with its
pre-patch sha256 (which must equal the MANIFEST line), its post-patch sha256 and the hooks it carries. A listed file
passes only at its post-patch hash; any other change, or a malformed list, is a problem.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from parc.runs.canonical import content_hash
from parc.world import engine as E
from parc.world.adapter import WORLD_DIR

from .test_safety import make_world

PRE = b"export const a = 1;\n"
POST = "// Modified by Parc Fermé: hook\nexport const a = 1;\n".encode()


def h(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_patches(world: Path, **override) -> None:
    entry = {
        "file": "src/a.ts",
        "upstream_sha256": h(PRE),
        "patched_sha256": h(POST),
        "hooks": ["hookA"],
    }
    entry.update(override)
    doc = {"schema": "parc.world-patches/1", "patches": [entry]}
    (world / "PATCHES.json").write_text(json.dumps(doc))


def test_no_patches_file_changes_nothing(tmp_path):
    world = make_world(tmp_path)
    assert E.manifest_problems(world) == []
    assert E.patch_set_sha256(world) is None


def test_a_listed_file_at_its_post_patch_hash_is_accepted(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_bytes(POST)
    write_patches(world)
    assert E.manifest_problems(world) == []
    assert E.executed_tree_problems(world) == []


def test_without_the_list_a_patched_file_is_still_refused(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_bytes(POST)
    assert any("src/a.ts" in p and "changed" in p for p in E.manifest_problems(world))


def test_a_listed_file_still_at_its_pre_patch_hash_is_refused(tmp_path):
    world = make_world(tmp_path)
    write_patches(world)  # the patch is listed but the file is still upstream
    problems = E.manifest_problems(world)
    assert any("src/a.ts" in p and "not applied" in p for p in problems)


def test_a_listed_file_at_a_third_hash_is_refused(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_bytes(POST + b"// edited later\n")
    write_patches(world)
    assert any("src/a.ts" in p and "post-patch" in p for p in E.manifest_problems(world))


def test_a_listed_path_not_in_the_manifest_is_refused(tmp_path):
    world = make_world(tmp_path)
    (world / "src/new.ts").write_text("x")
    write_patches(world, file="src/new.ts", upstream_sha256=h(b"x"), patched_sha256=h(b"x"))
    assert any("src/new.ts" in p and "not in" in p for p in E.manifest_problems(world))


def test_a_pre_patch_hash_that_is_not_the_manifest_line_is_refused(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_bytes(POST)
    write_patches(world, upstream_sha256=h(b"something else"))
    assert any("src/a.ts" in p and "upstream_sha256" in p for p in E.manifest_problems(world))


def test_a_changed_file_that_is_not_listed_is_refused(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_bytes(POST)
    (world / "LICENSE").write_text("tampered")
    write_patches(world)
    problems = E.manifest_problems(world)
    assert any("LICENSE" in p and "changed" in p for p in problems)
    assert not any("src/a.ts (changed)" in p for p in problems)


def test_a_malformed_patches_file_is_refused(tmp_path):
    for text in (
        "not json",
        "[]",
        json.dumps({"schema": "other/1", "patches": []}),
        json.dumps({"schema": "parc.world-patches/1", "patches": [{"file": "src/a.ts"}]}),
        json.dumps({"schema": "parc.world-patches/1", "patches": "x"}),
    ):
        world = make_world(tmp_path / h(text.encode())[:8])
        (world / "PATCHES.json").write_text(text)
        problems = E.manifest_problems(world)
        assert any("PATCHES.json" in p for p in problems), text


def test_a_path_that_escapes_the_world_is_refused(tmp_path):
    world = make_world(tmp_path)
    write_patches(world, file="../outside.ts")
    assert any("outside.ts" in p for p in E.manifest_problems(world))


def test_the_patch_set_hash_is_the_hash_of_the_file_bytes(tmp_path):
    world = make_world(tmp_path)
    (world / "src/a.ts").write_bytes(POST)
    write_patches(world)
    assert E.patch_set_sha256(world) == content_hash((world / "PATCHES.json").read_bytes())


def test_the_real_world_tree_is_accepted_and_its_patches_are_recorded():
    patches = json.loads((WORLD_DIR / "PATCHES.json").read_text())
    assert patches["schema"] == "parc.world-patches/1"
    files = {p["file"] for p in patches["patches"]}
    sim = {
        "src/lib/sim/f12026-car/VehiclePhysics.ts",
        "src/lib/sim/f12026-car/F12026CarSim.ts",
        "src/lib/sim/ai-opponents.ts",
        "src/lib/sim/ai/drive-plan.ts",  # W5 labTargets hook (owner yes 2026-12-03)
    }
    assert sim <= files
    # the rebrand and design patches (UI name, links, credits, tokens) never touch the simulation or the Parc Fermé scripts
    ui = files - sim
    assert ui and not any(f.startswith(("src/lib/sim/", "scripts/parc/")) for f in ui)
    assert E.manifest_problems(WORLD_DIR) == []
    for p in patches["patches"]:
        if p["file"] in ui:
            assert p["hooks"] and set(p["hooks"]) <= {"rebrand", "design", "circuits"}, p["file"]
        if p["file"].endswith((".txt", ".md", ".json")):  # no comment syntax to carry a header
            continue
        text = (WORLD_DIR / p["file"]).read_text(encoding="utf-8")
        mark = (
            "/* Modified by Parc Fermé"
            if p["file"].endswith(".css")
            else "// Modified by Parc Fermé"
        )
        assert text.startswith(mark), p["file"]
        assert all(hook in text for hook in p["hooks"]), p["file"]

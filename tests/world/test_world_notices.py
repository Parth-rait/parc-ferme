"""The World's notices agree with what is in world/ (W0 exit gate).

Checks take the world directory, so tests can run them against a copy with one value altered:

- world/UPSTREAM.md names the pinned commit from world/UPSTREAM.json and the SHA-256 of world/LICENSE.
- world/UPSTREAM.json lists exactly the patched files and hashes in world/PATCHES.json.
- every file under world/public/ has a row in world/ASSETS.md, and every row names a file that exists.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest

from parc.world.adapter import WORLD_DIR

ROW = re.compile(r"^\| `([^`]+)` \|", re.MULTILINE)


@pytest.fixture
def world_dir() -> Path:
    return WORLD_DIR


def upstream_problems(world_dir: Path) -> list[str]:
    problems = []
    upstream_md = (world_dir / "UPSTREAM.md").read_text(encoding="utf-8")
    pinned = json.loads((world_dir / "UPSTREAM.json").read_text(encoding="utf-8"))["pinned_sha"]
    if pinned not in upstream_md:
        problems.append(f"UPSTREAM.md does not contain pinned_sha {pinned}")
    digest = hashlib.sha256((world_dir / "LICENSE").read_bytes()).hexdigest()
    if digest not in upstream_md:
        problems.append(f"UPSTREAM.md does not contain sha256 of LICENSE {digest}")
    return problems


def assets_problems(world_dir: Path) -> list[str]:
    problems = []
    public = world_dir / "public"
    assets_md = (world_dir / "ASSETS.md").read_text(encoding="utf-8")
    rows = set(ROW.findall(assets_md))
    files = sorted(p.relative_to(public).as_posix() for p in public.rglob("*") if p.is_file())
    for rel in files:
        if f"| `{rel}` |" not in assets_md:
            problems.append(f"no ASSETS.md row for public/{rel}")
    for rel in sorted(rows):
        if not (public / rel).is_file():
            problems.append(f"ASSETS.md row names a missing file: public/{rel}")
    return problems


def test_upstream_md_names_pinned_sha_and_licence_hash(world_dir):
    assert upstream_problems(world_dir) == []


def test_upstream_json_modifications_match_patch_manifest(world_dir):
    upstream = json.loads((world_dir / "UPSTREAM.json").read_text(encoding="utf-8"))
    manifest = json.loads((world_dir / "PATCHES.json").read_text(encoding="utf-8"))
    expected = [
        {key: patch[key] for key in ("file", "hooks", "upstream_sha256", "patched_sha256")}
        for patch in manifest["patches"]
    ]
    actual = sorted(upstream["modifications"], key=lambda patch: patch["file"])
    assert actual == sorted(expected, key=lambda patch: patch["file"])


def test_every_public_file_has_an_assets_row_and_rows_name_real_files(world_dir):
    assert assets_problems(world_dir) == []

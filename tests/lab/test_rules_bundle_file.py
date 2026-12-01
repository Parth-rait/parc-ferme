"""The committed 2026 rules bundle: shape, sources, quotes, statuses, and regeneration (LLD 6, W2 T1).

The source sha256 values are checked against references/fia/SOURCES.json. That folder is gitignored,
so these checks skip, with the reason stated, on a clone that does not have it.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "config/rules/2026/fia-2026-rules-bundle.yaml"
INVENTORY = REPO / "config/rules/2026/sources/rule_inventory_v1.json"
SOURCES = REPO / "references/fia/SOURCES.json"
BUILDER = REPO / "scripts/rules/build_bundle.py"

REQUIRED_KEYS = {
    "rule_id",
    "article",
    "source",
    "quote",
    "effective_from",
    "effective_to",
    "scope",
    "conditions",
    "value",
    "status",
    "open_question",
    "notes",
}
SOURCE_KEYS = {"file", "sha256", "issue", "issue_date", "pdf_page"}
STATUSES = {"SOURCED", "SOURCED_UNVERIFIED", "ASSUMED", "OPEN"}
SKIP_NO_REFERENCES = (
    "references/fia/ is gitignored and absent on this clone; SOURCES.json not available"
)


def load_entries() -> list[dict]:
    data = yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))
    assert isinstance(data, list), "bundle must be a YAML list of entries"
    return data


def load_sources_by_name() -> dict[str, str]:
    doc = json.loads(SOURCES.read_text(encoding="utf-8"))
    return {d["file"]: d["sha256"] for d in doc["documents"]}


def test_bundle_exists_and_has_entries():
    assert BUNDLE.is_file()
    assert len(load_entries()) > 0


def test_every_entry_has_all_required_keys():
    for entry in load_entries():
        missing = REQUIRED_KEYS - set(entry)
        assert not missing, f"{entry.get('rule_id')}: missing {sorted(missing)}"
        assert set(entry["source"]) == SOURCE_KEYS, f"{entry['rule_id']}: source keys"


@pytest.mark.skipif(not SOURCES.is_file(), reason=SKIP_NO_REFERENCES)
def test_every_source_sha256_matches_sources_json():
    known = load_sources_by_name()
    for entry in load_entries():
        src = entry["source"]
        name = Path(src["file"]).name
        assert name in known, f"{entry['rule_id']}: {name} is not in SOURCES.json"
        assert src["sha256"] == known[name], f"{entry['rule_id']}: sha256 differs from SOURCES.json"


def test_every_quote_is_under_25_words():
    for entry in load_entries():
        words = len(entry["quote"].split())
        assert words < 25, f"{entry['rule_id']}: quote has {words} words"


def test_rule_ids_are_unique():
    ids = [entry["rule_id"] for entry in load_entries()]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    assert not dupes, f"duplicate rule_ids: {dupes}"


def test_status_is_one_of_the_four():
    for entry in load_entries():
        assert entry["status"] in STATUSES, f"{entry['rule_id']}: status {entry['status']!r}"


def test_open_entries_have_null_value_and_an_open_question():
    for entry in load_entries():
        if entry["status"] != "OPEN":
            continue
        assert entry["value"] is None, f"{entry['rule_id']}: OPEN entry has a value"
        assert isinstance(entry["open_question"], str) and entry["open_question"].strip(), (
            f"{entry['rule_id']}: OPEN entry has no open_question"
        )


def test_non_open_entries_have_no_open_question_and_a_value():
    for entry in load_entries():
        if entry["status"] == "OPEN":
            continue
        assert entry["open_question"] is None, (
            f"{entry['rule_id']}: open_question on a non-OPEN entry"
        )
        assert entry["value"] is not None, f"{entry['rule_id']}: non-OPEN entry has no value"


def test_no_entry_is_sourced_without_being_verified_by_the_owner():
    # Only the owner promotes an entry to SOURCED (LLD 6); the builder must never emit it.
    assert all(entry["status"] != "SOURCED" for entry in load_entries())


@pytest.mark.skipif(not SOURCES.is_file(), reason=SKIP_NO_REFERENCES)
def test_regeneration_reproduces_the_committed_bundle_byte_for_byte(tmp_path):
    outs = []
    for i in range(2):
        out = tmp_path / f"run{i}.yaml"
        subprocess.run(
            [
                sys.executable,
                str(BUILDER),
                "--inventory",
                str(INVENTORY),
                "--sources",
                str(SOURCES),
                "--out",
                str(out),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        outs.append(out.read_bytes())
    assert outs[0] == outs[1], "two runs of the builder differ"
    assert outs[0] == BUNDLE.read_bytes(), "committed bundle is not what the builder produces"


def test_bundle_has_no_placeholder_text():
    text = BUNDLE.read_text(encoding="utf-8")
    assert not re.search(r"\bTODO\b|\bTBD\b", text)

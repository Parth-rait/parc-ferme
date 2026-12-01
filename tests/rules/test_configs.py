"""Rule files: season and event overlay, and the person-only approval path (PLAN_TRACK_A.md A3)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from parc.rules.approval import approve
from parc.rules.configs import RuleCitation, RuleItem, RuleItems, load_rule_config

# A3 M2/M9: approve now requires a citation and the race start it must be in force by (the plan's own
# test called it without either, so it passes both here).
KW = {
    "citation": RuleCitation(doc="SR 2024", article="34.7", issue=1, effective_date="2024-02-01"),
    "in_force_by": datetime(2024, 3, 2, 15, 0, tzinfo=UTC),
}


def _item(value, unit="x", **kw):
    return {"value": value, "unit": unit, "status": "ASSUMED", **kw}


def _write(path: Path, items: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"items": items}), encoding="utf-8")


@pytest.fixture
def tmp_rule_configs(tmp_path: Path) -> Path:
    _write(
        tmp_path / "2023" / "season.yaml",
        {
            "min_distinct_dry_compounds": _item(2, "compounds"),
            "max_stint_laps": _item(40, "laps"),
        },
    )
    _write(tmp_path / "2023" / "stint_limit_fixture.yaml", {"max_stint_laps": _item(18, "laps")})
    _write(
        tmp_path / "2024" / "season.yaml",
        {
            "pit_lane_speed_kph": _item(80, "km/h"),
            "min_distinct_dry_compounds": _item(2, "compounds"),
        },
    )
    _write(tmp_path / "2024" / "monza.yaml", {"pit_lane_speed_kph": _item(60, "km/h")})
    return tmp_path


def test_season_only_load(tmp_rule_configs):
    cfg = load_rule_config(2023, None, root=tmp_rule_configs)
    assert cfg.items["max_stint_laps"].value == 40
    assert cfg.items["max_stint_laps"].status == "ASSUMED"
    # an event with no file falls back to the season file
    assert load_rule_config(2023, "no_such_event", root=tmp_rule_configs).items == cfg.items


def test_missing_season_file_is_a_clear_error(tmp_rule_configs):
    with pytest.raises(FileNotFoundError, match="2031"):
        load_rule_config(2031, None, root=tmp_rule_configs)


def test_event_file_overrides_the_season_file(tmp_rule_configs):
    cfg = load_rule_config(2023, "stint_limit_fixture", root=tmp_rule_configs)
    assert cfg.items["max_stint_laps"].value == 18
    assert cfg.items["min_distinct_dry_compounds"].value == 2  # season item kept


def test_cited_without_note_or_approver_is_rejected():
    with pytest.raises(ValidationError):
        RuleItem(value=1, unit="x", status="CITED", approved_by="neeti")
    with pytest.raises(ValidationError):
        RuleItem(value=1, unit="x", status="CITED", note="p.3")
    with pytest.raises(ValidationError):
        RuleItem(value=1, unit="x", status="CITED", approved_by="neeti", note="  ")


def test_cited_without_citation_is_rejected():
    full = {
        "value": 1,
        "unit": "x",
        "status": "CITED",
        "approved_by": "neeti",
        "note": "p.3",
        "approved_on": "2024-09-01",
    }
    with pytest.raises(ValidationError, match="citation"):
        RuleItem(**full)
    cite = KW["citation"]
    assert RuleItem(**full, citation=cite).citation == cite
    # an ASSUMED item needs no citation
    assert RuleItem(value=1, unit="x", status="ASSUMED").citation is None


def test_citation_effective_date_forms():
    kw = {"doc": "d", "article": "1", "issue": 1}
    assert (
        RuleCitation(**kw, effective_date="2024-02-01").effective_date.isoformat() == "2024-02-01"
    )
    aware = RuleCitation(**kw, effective_date="2024-02-01T10:00:00+02:00")
    assert aware.effective_date.utcoffset() is not None
    with pytest.raises(ValidationError):
        RuleCitation(**kw, effective_date="2024-02-01T10:00:00")


def test_hand_edited_cited_without_citation_fails_to_load(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["items"]["pit_lane_speed_kph"].update(
        status="CITED", approved_by="neeti", approved_on="2024-09-01", note="by hand"
    )
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    (tmp_rule_configs / "approvals.log").write_text(
        "2024-09-01T00:00:00+00:00\t2024/monza.yaml\tpit_lane_speed_kph\tneeti\tby hand\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="citation"):
        load_rule_config(2024, "monza", root=tmp_rule_configs)


def test_shipped_files_load_and_are_all_assumed():
    root = Path(__file__).resolve().parents[2] / "config" / "events"
    for year in (2022, 2023, 2024, 2025):
        cfg = load_rule_config(year, None, root=root)
        assert cfg.items["min_distinct_dry_compounds"].value == 2
        assert all(i.status == "ASSUMED" and i.source_hint for i in cfg.items.values())
    for ev in ("monza", "miami"):
        assert load_rule_config(2024, ev, root=root).items["pit_lane_speed_kph"].value == 80


def test_load_returns_rule_items(tmp_rule_configs):
    assert isinstance(load_rule_config(2023, None, root=tmp_rule_configs), RuleItems)


def test_shipped_event_files_qatar_and_monaco():
    root = Path(__file__).resolve().parents[2] / "config" / "events"
    qatar = load_rule_config(2023, "qatar", root=root).items
    assert qatar["max_stint_laps"].value == 18 and qatar["max_stint_laps"].unit == "laps"
    assert qatar["max_stint_laps"].status == "ASSUMED" and qatar["max_stint_laps"].source_hint
    season = load_rule_config(2025, None, root=root).items
    monaco = load_rule_config(2025, "monaco", root=root).items
    assert "min_sets_used" not in season and monaco["min_sets_used"].value == 3
    assert monaco["min_distinct_dry_compounds"] != season["min_distinct_dry_compounds"]
    assert monaco["pit_lane_speed_kph"] == season["pit_lane_speed_kph"]
    assert all(i.status == "ASSUMED" and i.source_hint for i in monaco.values())


def test_hand_edited_cited_without_log_line_fails_to_load(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["items"]["pit_lane_speed_kph"].update(
        status="CITED",
        approved_by="neeti",
        approved_on="2024-09-01",
        note="by hand",
        citation={"doc": "SR", "article": "34.7", "issue": 1, "effective_date": "2024-02-01"},
    )
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="no approval line"):
        load_rule_config(2024, "monza", root=tmp_rule_configs)
    # a log line for another item does not help
    (tmp_rule_configs / "approvals.log").write_text(
        "2024-09-01T00:00:00+00:00\t2024/monza.yaml\tother_item\tneeti\tp.3\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="no approval line"):
        load_rule_config(2024, "monza", root=tmp_rule_configs)


def test_approved_item_loads(tmp_rule_configs):
    approve(tmp_rule_configs / "2024" / "monza.yaml", "pit_lane_speed_kph", "neeti", "p.3", **KW)
    approve(tmp_rule_configs / "2024" / "season.yaml", "pit_lane_speed_kph", "neeti", "p.4", **KW)
    assert (
        load_rule_config(2024, "monza", root=tmp_rule_configs).items["pit_lane_speed_kph"].status
        == "CITED"
    )


def _hash_cols(root: Path) -> list[list[str]]:
    return [ln.split("\t") for ln in (root / "approvals.log").read_text("utf-8").splitlines()]


def test_edit_of_value_or_citation_after_approval_fails_to_load(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    approve(path, "pit_lane_speed_kph", "neeti", "p.3", **KW)
    assert load_rule_config(2024, "monza", root=tmp_rule_configs)  # the approved file loads
    good = path.read_text(encoding="utf-8")
    edits = [
        ("value", lambda d: d.update(value=999)),
        ("citation", lambda d: d["citation"].update(article="1.1")),
        ("note", lambda d: d.update(note="changed")),
        ("approver", lambda d: d.update(approved_by="someone")),
    ]
    for _name, edit in edits:
        data = yaml.safe_load(good)
        edit(data["items"]["pit_lane_speed_kph"])
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        with pytest.raises(ValueError, match="changed after approval"):
            load_rule_config(2024, "monza", root=tmp_rule_configs)
    path.write_text(good, encoding="utf-8")
    assert load_rule_config(2024, "monza", root=tmp_rule_configs)


def test_hand_appended_log_line_with_a_wrong_hash_fails(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    approve(path, "pit_lane_speed_kph", "neeti", "p.3", **KW)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["items"]["pit_lane_speed_kph"]["value"] = 999
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    log = tmp_rule_configs / "approvals.log"
    first = _hash_cols(tmp_rule_configs)[0]
    with log.open("a", encoding="utf-8") as fh:  # a forged line: right path and item, wrong hash
        fh.write("\t".join([*first[:5], "0" * 64]) + "\n")
    with pytest.raises(ValueError, match="changed after approval"):
        load_rule_config(2024, "monza", root=tmp_rule_configs)
    # a forged line with no hash column at all is refused too
    log.write_text("\t".join(first[:5]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed after approval"):
        load_rule_config(2024, "monza", root=tmp_rule_configs)

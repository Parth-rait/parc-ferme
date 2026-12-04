"""Person-only approval of rule items (A3, invariant 8): the log, the CLI, the import fence."""

from __future__ import annotations

import ast
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

import parc.rules
from parc.rules.approval import approve, main
from parc.rules.configs import RuleCitation, load_rule_config

FIRST_RACE = datetime(2024, 3, 2, 15, 0, tzinfo=UTC)
CITE = RuleCitation(
    doc="Sporting Regulations 2024", article="34.7", issue=1, effective_date="2024-02-01"
)
KW = {"citation": CITE, "in_force_by": FIRST_RACE}
CLI_CITE = [
    "--doc",
    "SR 2024",
    "--article",
    "34.7",
    "--issue",
    "1",
    "--effective-date",
    "2024-02-01",
]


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
    (tmp_path / "race_starts.yaml").write_text(
        yaml.safe_dump(
            {
                "starts": {
                    "2024": "2024-03-02T15:00:00+00:00",
                    "2024_monza": "2024-09-01T15:00:00+02:00",
                }
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_approval_moves_assumed_to_cited_and_logs(tmp_rule_configs):
    approve(
        tmp_rule_configs / "2024" / "monza.yaml",
        "pit_lane_speed_kph",
        approver="neeti",
        note="Event notes p.3",
        **KW,
    )
    cfg = load_rule_config(2024, "monza", root=tmp_rule_configs)
    item = cfg.items["pit_lane_speed_kph"]
    assert item.status == "CITED" and item.approved_by == "neeti" and item.approved_on is not None
    log = (tmp_rule_configs / "approvals.log").read_text(encoding="utf-8")
    assert "pit_lane_speed_kph" in log


def test_audit_line_content(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    approve(path, "pit_lane_speed_kph", approver="neeti", note="Event notes p.3", **KW)
    lines = (tmp_rule_configs / "approvals.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    when, logged_path, item, approver, note, digest = lines[0].split("\t")
    assert len(digest) == 64
    assert when.endswith("+00:00") and when[:4].isdigit()
    assert logged_path.endswith("2024/monza.yaml")
    assert (item, approver, note) == ("pit_lane_speed_kph", "neeti", "Event notes p.3")


def test_other_items_untouched_by_approval(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "season.yaml"
    before = load_rule_config(2024, None, root=tmp_rule_configs).items
    approve(path, "pit_lane_speed_kph", approver="neeti", note="Art. 34.7", **KW)
    after = load_rule_config(2024, None, root=tmp_rule_configs).items
    assert after["min_distinct_dry_compounds"] == before["min_distinct_dry_compounds"]
    assert after["pit_lane_speed_kph"].status == "CITED"
    assert after["pit_lane_speed_kph"].value == 80


def test_approving_an_unknown_item_errors(tmp_rule_configs):
    with pytest.raises(KeyError):
        approve(
            tmp_rule_configs / "2024" / "monza.yaml",
            "no_such_rule",
            approver="neeti",
            note="x",
            **KW,
        )
    assert not (tmp_rule_configs / "approvals.log").exists()


def test_double_approval_errors(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    approve(path, "pit_lane_speed_kph", approver="neeti", note="p.3", **KW)
    with pytest.raises(ValueError, match="already CITED"):
        approve(path, "pit_lane_speed_kph", approver="neeti", note="again", **KW)
    assert len((tmp_rule_configs / "approvals.log").read_text(encoding="utf-8").splitlines()) == 1


def test_cli_approves_and_refuses(tmp_rule_configs, capsys):
    path = str(tmp_rule_configs / "2024" / "monza.yaml")
    assert (
        main(
            [
                "approve",
                path,
                "pit_lane_speed_kph",
                "--approver",
                "neeti",
                "--note",
                "p.3",
                *CLI_CITE,
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "approve",
                path,
                "pit_lane_speed_kph",
                "--approver",
                "neeti",
                "--note",
                "p.3",
                *CLI_CITE,
            ]
        )
        == 1
    )
    assert "already CITED" in capsys.readouterr().err


def test_agent_cannot_approve_a_rule():
    # Toy check on the package surface. The real assertion, that "approve" is absent from the
    # tool registry, belongs to A4 (MCP tool server) and replaces this one there.
    assert "approve" not in getattr(parc.rules, "__all__", [])
    assert not hasattr(parc.rules, "approve")


def test_approve_with_citation_sets_it(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    approve(path, "pit_lane_speed_kph", approver="neeti", note="p.3", **KW)
    item = load_rule_config(2024, "monza", root=tmp_rule_configs).items["pit_lane_speed_kph"]
    assert item.status == "CITED" and item.citation == CITE


def test_approve_requires_citation_and_in_force_by(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    with pytest.raises(TypeError):
        approve(path, "pit_lane_speed_kph", "neeti", "p.3", in_force_by=FIRST_RACE)
    with pytest.raises(TypeError):
        approve(path, "pit_lane_speed_kph", "neeti", "p.3", CITE)
    assert not (tmp_rule_configs / "approvals.log").exists()


def test_cli_requires_every_citation_flag(tmp_rule_configs, capsys):
    path = str(tmp_rule_configs / "2024" / "monza.yaml")
    base = ["approve", path, "pit_lane_speed_kph", "--approver", "neeti", "--note", "p.3"]
    for drop in range(0, len(CLI_CITE), 2):  # drop each flag and its value in turn
        args = CLI_CITE[:drop] + CLI_CITE[drop + 2 :]
        with pytest.raises(SystemExit) as exc:
            main([*base, *args])
        assert exc.value.code == 2
    capsys.readouterr()
    assert main([*base, *CLI_CITE]) == 0
    item = load_rule_config(2024, "monza", root=tmp_rule_configs).items["pit_lane_speed_kph"]
    assert item.citation is not None and item.citation.issue == 1
    assert item.citation.article == "34.7"


def _cite_on(when):
    return RuleCitation(doc="SR", article="34.7", issue=7, effective_date=when)


def test_refused_when_issue_not_yet_in_force_at_first_race(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    for later in ("2024-07-31", "2024-03-02T15:00:01+00:00", "2024-03-03"):
        with pytest.raises(ValueError, match="not in force"):
            approve(
                path,
                "pit_lane_speed_kph",
                approver="neeti",
                note="p.3",
                citation=_cite_on(later),
                in_force_by=FIRST_RACE,
            )
    assert not (tmp_rule_configs / "approvals.log").exists()
    assert (
        load_rule_config(2024, "monza", root=tmp_rule_configs).items["pit_lane_speed_kph"].status
        == "ASSUMED"
    )


def test_accepted_when_effective_equal_or_earlier(tmp_rule_configs):
    ok = [
        "2024-03-02T15:00:00+00:00",  # equal
        "2024-03-02T18:00:00+03:00",  # equal in another offset
        "2024-03-02",  # a date is the start of that day, UTC: earlier
        "2024-02-01",
    ]
    path = tmp_rule_configs / "2024" / "monza.yaml"
    for when in ok:
        _write(path, {"pit_lane_speed_kph": _item(60, "km/h")})
        (tmp_rule_configs / "approvals.log").unlink(missing_ok=True)
        approve(
            path,
            "pit_lane_speed_kph",
            approver="neeti",
            note="p.3",
            citation=_cite_on(when),
            in_force_by=FIRST_RACE,
        )
        assert (
            load_rule_config(2024, "monza", root=tmp_rule_configs)
            .items["pit_lane_speed_kph"]
            .status
            == "CITED"
        )


def test_a_date_is_start_of_day_utc(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    cite = _cite_on(date(2024, 3, 2))
    approve(path, "pit_lane_speed_kph", "neeti", "p.3", cite, in_force_by=FIRST_RACE)


def test_naive_datetimes_are_refused(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    with pytest.raises(ValueError, match="time zone"):
        approve(
            path,
            "pit_lane_speed_kph",
            approver="neeti",
            note="p.3",
            citation=CITE,
            in_force_by=datetime(2024, 3, 2, 15, 0),
        )
    with pytest.raises(ValueError):
        _cite_on("2024-03-02T15:00:00")  # naive effective date-time
    base = ["approve", str(path), "pit_lane_speed_kph", "--approver", "neeti", "--note", "p.3"]
    naive = [("--effective-date", "2024-02-01T10:00")]
    for flag, val in naive:
        args = list(CLI_CITE)
        args[args.index(flag) + 1] = val
        assert main([*base, *args]) == 1
    assert not (tmp_rule_configs / "approvals.log").exists()
    # a naive race start in the table is refused as well
    table = tmp_rule_configs / "race_starts.yaml"
    table.write_text(yaml.safe_dump({"starts": {"2024_monza": "2024-09-01T15:00:00"}}))
    assert main([*base, *CLI_CITE]) == 1
    assert not (tmp_rule_configs / "approvals.log").exists()


def test_cli_refuses_a_later_issue_with_a_clear_message(tmp_rule_configs, capsys):
    path = str(tmp_rule_configs / "2024" / "monza.yaml")
    args = list(CLI_CITE)
    args[args.index("--effective-date") + 1] = "2024-09-02"
    base = ["approve", path, "pit_lane_speed_kph", "--approver", "neeti", "--note", "p.3"]
    assert main([*base, *args]) == 1
    assert "not in force" in capsys.readouterr().err


def test_other_offsets_compare_as_instants(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    start = datetime(2024, 3, 2, 15, 0, tzinfo=timezone(timedelta(hours=-5)))  # 20:00 UTC
    cite = _cite_on("2024-03-02T19:59:00+00:00")
    approve(path, "pit_lane_speed_kph", "neeti", "p.3", cite, in_force_by=start)


def test_approve_rejects_tab_or_newline_in_approver_or_note(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    for kw in ({"approver": "ne\teti", "note": "p"}, {"approver": "n", "note": "a\nb"}):
        with pytest.raises(ValueError, match="tab or a newline"):
            approve(path, "pit_lane_speed_kph", **kw, **KW)
    assert not (tmp_rule_configs / "approvals.log").exists()


def test_failed_log_write_leaves_the_file_assumed(tmp_rule_configs):
    path = tmp_rule_configs / "2024" / "monza.yaml"
    (tmp_rule_configs / "approvals.log").mkdir()  # appending to a directory fails
    with pytest.raises(OSError):
        approve(path, "pit_lane_speed_kph", approver="neeti", note="p.3", **KW)
    assert (
        load_rule_config(2024, "monza", root=tmp_rule_configs).items["pit_lane_speed_kph"].status
        == "ASSUMED"
    )
    assert not list(path.parent.glob("*.tmp"))


def test_only_the_approval_module_imports_approval():
    src = Path(__file__).resolve().parents[2] / "src"
    own = src / "parc" / "rules" / "approval.py"
    offenders = []
    for py in src.rglob("*.py"):
        if py == own:
            continue
        for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                names = [mod] + [f"{mod}.{a.name}" for a in node.names]
                if node.level:  # relative import: resolve against the file's package
                    pkg = ".".join(py.relative_to(src).with_suffix("").parts[: -node.level])
                    base = f"{pkg}.{mod}" if mod else pkg
                    names = [base] + [f"{base}.{a.name}" for a in node.names]
            if any(
                n == "parc.rules.approval" or n.startswith("parc.rules.approval.") for n in names
            ):
                offenders.append(str(py))
    assert not offenders, offenders


def _cli(path, extra=()):
    cite = list(CLI_CITE)
    for flag, val in extra:
        cite[cite.index(flag) + 1] = val
    return main(
        ["approve", str(path), "pit_lane_speed_kph", "--approver", "neeti", "--note", "p.3", *cite]
    )


def test_event_file_is_checked_against_that_events_race_start(tmp_rule_configs, capsys):
    # Issue effective 2024-08-01: after the season opener (2024-03-02), before Monza (2024-09-01).
    late = ("--effective-date", "2024-08-01")
    assert _cli(tmp_rule_configs / "2024" / "season.yaml", [late]) == 1
    assert "not in force" in capsys.readouterr().err
    assert _cli(tmp_rule_configs / "2024" / "monza.yaml", [late]) == 0
    # and one effective after Monza is refused for Monza
    _write(tmp_rule_configs / "2024" / "monza.yaml", {"pit_lane_speed_kph": _item(60, "km/h")})
    assert _cli(tmp_rule_configs / "2024" / "monza.yaml", [("--effective-date", "2024-09-02")]) == 1


def test_cli_refuses_when_the_race_start_key_is_missing(tmp_rule_configs, capsys):
    _write(tmp_rule_configs / "2024" / "imola.yaml", {"pit_lane_speed_kph": _item(60, "km/h")})
    assert _cli(tmp_rule_configs / "2024" / "imola.yaml") == 1
    assert "no race start" in capsys.readouterr().err
    (tmp_rule_configs / "race_starts.yaml").unlink()
    assert _cli(tmp_rule_configs / "2024" / "monza.yaml") == 1
    assert "race_starts" in capsys.readouterr().err
    assert not (tmp_rule_configs / "approvals.log").exists()


def test_cli_takes_no_free_text_race_start(tmp_rule_configs):
    args = ["approve", str(tmp_rule_configs / "2024" / "monza.yaml"), "pit_lane_speed_kph"]
    args += ["--approver", "n", "--note", "n", *CLI_CITE]
    with pytest.raises(SystemExit) as exc:
        main([*args, "--first-race-start", "2024-03-02T15:00:00+00:00"])
    assert exc.value.code == 2

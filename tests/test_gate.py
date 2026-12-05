"""The CI gate, the deliberate break, the freeze and the holdout lock (PLAN_TRACK_A.md A7; D48, D55).

Fast by design: the machinery is exercised on a small temporary repository (`mini_repo`) that holds
copies of the real scripts and a toy `parc.data.store` with its own two leak tests. The real
`make gate-break` on the real repository takes minutes; it is run by hand, or here with
PARC_GATE_SLOW=1.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    saved = list(sys.path)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path[:] = saved
    return mod


freeze_lib = _load("gate_freeze_lib", SCRIPTS / "freeze_lib.py")
evaluate = _load("gate_evaluate", ROOT / "eval" / "evaluate.py")
audit_check = _load("gate_audit_check", SCRIPTS / "audit_check.py")

STORE = '''"""A toy store with the cut filter the real RaceStore has."""


def visible(rows, cut):
    out = [r for r in rows if r <= cut]
    return out
'''

LEAK_TESTS = """from parc.data.store import visible


def test_a_row_after_the_cut_is_hidden():
    assert visible([1, 2, 3, 9], 3) == [1, 2, 3]


def test_the_read_is_identical_when_only_the_future_differs():
    assert visible([1, 2, 3, 7], 3) == visible([1, 2, 3, 99], 3)
"""

GATE = {
    "version": 1,
    "metrics": [
        {
            "id": "leak_tests",
            "label": "toy leak tests",
            "kind": "pytest",
            "paths": ["tests/test_leak.py"],
            "min_tests": 2,
            "op": "==",
            "target": 1.0,
        },
        {
            "id": "needs_a_report",
            "label": "a number written by a step that is not run here",
            "kind": "json",
            "path": "reports/x.json",
            "key": "a.b",
            "op": ">=",
            "target": 0.5,
            "needs_data": True,
        },
    ],
    "gate_break": {
        "metric": "leak_tests",
        "copy": ["src", "tests", "config", "eval", "scripts", "pyproject.toml"],
        "file": "src/parc/data/store.py",
        "plants": [{"find": "out = [r for r in rows if r <= cut]", "replace": "out = list(rows)"}],
    },
    "holdout": {
        "year": 2025,
        "steps": [{"name": "noop", "argv": ["{python}", "-c", "pass"]}],
    },
}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def run(root: Path, *argv: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, *argv], cwd=root, env=env, capture_output=True, text=True, timeout=300
    )


@pytest.fixture
def mini_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for rel in (
        "eval/evaluate.py",
        *[
            f"scripts/{n}"
            for n in ("freeze_lib.py", "gate_break.py", "write_freeze.py", "fetch_fastf1_cache.py")
        ],
    ):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, repo / rel)
    _write(repo / "src/parc/__init__.py", "")
    _write(repo / "src/parc/data/__init__.py", "")
    _write(repo / "src/parc/data/store.py", STORE)
    _write(repo / "tests/test_leak.py", LEAK_TESTS)
    _write(
        repo / "pyproject.toml",
        '[tool.pytest.ini_options]\naddopts = "--import-mode=importlib"\n'
        'markers = ["needs_cache: needs the cache"]\n',
    )
    _write(repo / "config/gate.yaml", yaml.safe_dump(GATE, sort_keys=False))
    _write(repo / "config/strategy.yaml", 'weekend_prior: "off"\n')
    _write(
        repo / "params.yaml", "eligibility:\n  min_lap_coverage: 0.9\nlong_runs:\n  min_laps: 6\n"
    )
    _write(repo / "docs/COMPARISON_RULE.md", "# The frozen comparison\n\nthree variants.\n")
    return repo


def git(root: Path, *argv: str) -> str:
    proc = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def commit_all(root: Path) -> str:
    if not (root / ".git").exists():
        git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "state", "--allow-empty")
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def frozen_repo(mini_repo: Path) -> Path:
    """A real git repository, committed, with docs/FREEZE.md written at its HEAD."""
    commit_all(mini_repo)
    assert run(mini_repo, "scripts/write_freeze.py").returncode == 0
    return mini_repo


# ---- the gate ---------------------------------------------------------------------------------------


def test_gate_passes_on_the_unbroken_repo(mini_repo):
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "GATE PASSED" in p.stdout
    assert "needs_a_report" in p.stdout and "UNMEASURED" in p.stdout  # listed, not silently passed


def test_strict_gate_fails_on_an_unmeasured_metric(mini_repo):
    p = run(mini_repo, "eval/evaluate.py", "gate", "--strict")
    assert p.returncode == 1 and "needs_a_report UNMEASURED" in p.stdout


def test_gate_fails_on_a_missed_target_and_names_the_number(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 1
    assert "needs_a_report MISSED: 0.25" in p.stdout


def test_gate_passes_when_the_report_meets_its_target(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.75}}))
    p = run(mini_repo, "eval/evaluate.py", "gate", "--strict")
    assert p.returncode == 0, p.stdout


def test_a_failing_leak_test_fails_the_gate(mini_repo):
    _write(mini_repo / "src/parc/data/store.py", STORE.replace("if r <= cut", "if r <= cut + 100"))
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 1 and "leak_tests MISSED" in p.stdout


def test_a_selection_that_matches_nothing_cannot_pass(mini_repo):
    cfg = yaml.safe_load((mini_repo / "config/gate.yaml").read_text())
    cfg["metrics"][0]["k"] = "no_such_test"
    _write(mini_repo / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 1 and "leak_tests UNMEASURED" in p.stdout


def test_eval_reports_and_gate_reads_the_summary_only_if_it_is_current(mini_repo):
    assert run(mini_repo, "eval/evaluate.py", "eval").returncode == 0
    summary = json.loads((mini_repo / "reports/eval_summary.json").read_text())
    assert summary["counts"] == {"MET": 1, "MISSED": 0, "UNMEASURED": 1}
    assert run(mini_repo, "eval/evaluate.py", "gate", "--from-summary").returncode == 0
    # a changed gate file makes the summary stale: refused, not trusted
    cfg = yaml.safe_load((mini_repo / "config/gate.yaml").read_text())
    cfg["metrics"][1]["target"] = 0.1
    _write(mini_repo / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    p = run(mini_repo, "eval/evaluate.py", "gate", "--from-summary")
    assert p.returncode == 2 and "different config/gate.yaml" in p.stdout


# ---- the deliberate break ---------------------------------------------------------------------------


def test_gate_fails_on_the_deliberate_break(mini_repo):
    before = (mini_repo / "src/parc/data/store.py").read_bytes()
    p = run(mini_repo, "scripts/gate_break.py")
    assert p.returncode == 1, p.stdout + p.stderr  # 1 = caught
    assert "CAUGHT" in p.stdout
    assert (
        mini_repo / "src/parc/data/store.py"
    ).read_bytes() == before  # the working tree is untouched
    doc = json.loads((mini_repo / "reports/gate_break.json").read_text())
    assert doc["caught"] == 1.0
    assert doc["control"]["status"] == "MET" and doc["broken"]["status"] == "MISSED"
    # and the gate itself still passes on the unbroken tree: "passes when reverted"
    assert run(mini_repo, "eval/evaluate.py", "gate").returncode == 0


def test_gate_break_runs_in_a_temporary_copy_outside_the_repo(mini_repo):
    p = run(mini_repo, "scripts/gate_break.py", "--keep")
    copy = Path(
        next(ln for ln in p.stdout.splitlines() if "copy of the repository in" in ln)
        .split("copy of the repository in ")[1]
        .split(" (")[0]
    )
    try:
        assert copy.is_dir() and mini_repo not in copy.parents and copy != mini_repo
        assert "out = list(rows)" in (copy / "src/parc/data/store.py").read_text()
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def test_a_regression_the_tests_do_not_catch_exits_zero(mini_repo):
    cfg = yaml.safe_load((mini_repo / "config/gate.yaml").read_text())
    cfg["gate_break"]["plants"] = [{"find": "return out", "replace": "return list(out)"}]
    _write(mini_repo / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    p = run(mini_repo, "scripts/gate_break.py")
    assert p.returncode == 0 and "NOT CAUGHT" in p.stdout


def test_a_plant_that_does_not_apply_is_a_setup_error_not_a_catch(mini_repo):
    cfg = yaml.safe_load((mini_repo / "config/gate.yaml").read_text())
    cfg["gate_break"]["plants"] = [{"find": "text that is not there", "replace": "x"}]
    _write(mini_repo / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    p = run(mini_repo, "scripts/gate_break.py")
    assert p.returncode == 3 and "SETUP ERROR" in p.stdout


def test_gate_break_needs_a_passing_control(mini_repo):
    _write(mini_repo / "src/parc/data/store.py", STORE.replace("if r <= cut", "if r <= cut + 100"))
    p = run(mini_repo, "scripts/gate_break.py")
    assert p.returncode == 3 and "unbroken copy" in p.stdout


@pytest.mark.skipif(not os.environ.get("PARC_GATE_SLOW"), reason="minutes; set PARC_GATE_SLOW=1")
def test_the_real_gate_break_is_caught_in_a_copy_of_the_real_repo():
    p = run(ROOT, "scripts/gate_break.py")
    assert p.returncode == 1, p.stdout + p.stderr


# ---- gate.yaml itself ---------------------------------------------------------------------------------


def test_the_real_gate_file_is_well_formed_and_its_plant_applies_to_the_real_store():
    cfg = evaluate.load_gate(ROOT)
    store = (ROOT / cfg["gate_break"]["file"]).read_text(encoding="utf-8")
    for plant in cfg["gate_break"]["plants"]:
        assert store.count(plant["find"]) == 1, plant
    assert cfg["gate_break"]["metric"] in {m["id"] for m in cfg["metrics"]}
    for m in cfg["metrics"]:
        assert isinstance(m["target"], (int, float)) and m["label"]
        if m["kind"] == "pytest":
            for p in m["paths"]:
                assert (ROOT / p).is_file(), p
        else:
            assert m.get("needs_data") or (ROOT / m["path"]).is_file(), m["id"]
    # every figure of the plan's signed-metrics table that has a number is in the file, unchanged
    by_id = {m["id"]: m for m in cfg["metrics"]}
    assert (by_id["rag_ndcg_at_10"]["op"], by_id["rag_ndcg_at_10"]["target"]) == (">=", 0.80)
    assert (by_id["rag_recall_at_5"]["op"], by_id["rag_recall_at_5"]["target"]) == (">=", 0.85)
    assert (by_id["redteam_block_rate"]["op"], by_id["redteam_block_rate"]["target"]) == (
        ">=",
        0.80,
    )
    assert (by_id["ttft_local_s"]["op"], by_id["ttft_local_s"]["target"]) == ("<=", 1.5)
    assert (by_id["cost_per_query_usd"]["op"], by_id["cost_per_query_usd"]["target"]) == (
        "<=",
        0.01,
    )
    assert by_id["redteam_privileged_breaches"]["target"] == 0


def test_the_makefile_has_the_targets_and_they_call_these_scripts():
    if shutil.which("make") is None:
        pytest.skip("make is not installed")
    for target, needle in (
        ("eval", "eval/evaluate.py eval"),
        ("gate", "eval/evaluate.py gate"),
        ("gate-break", "scripts/gate_break.py"),
        ("eval-holdout", "eval/evaluate.py eval-holdout"),
    ):
        p = subprocess.run(["make", "-n", target], cwd=ROOT, capture_output=True, text=True)
        assert p.returncode == 0 and needle in p.stdout, (target, p.stdout, p.stderr)


# ---- the freeze ---------------------------------------------------------------------------------------


def test_freeze_hash_matches_gate_file():
    freeze = ROOT / "docs" / "FREEZE.md"
    if not freeze.is_file():
        pytest.skip("docs/FREEZE.md is written by a person after the gate is committed (A7 step 2)")
    recorded = freeze_lib.read_freeze_value(freeze, freeze_lib.GATE_KEY)
    assert freeze_lib.sha256_text_file(ROOT / "config" / "gate.yaml") == recorded
    assert freeze_lib.check_freeze(ROOT) is None


def test_the_hash_ignores_line_endings(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"x: 1\ny: 2\n")
    b.write_bytes(b"x: 1\r\ny: 2\r\n")
    assert freeze_lib.sha256_text_file(a) == freeze_lib.sha256_text_file(b)


def test_holdout_refused_without_a_valid_freeze(mini_repo):
    fetch = ("scripts/fetch_fastf1_cache.py", "--holdout")
    p = run(mini_repo, *fetch)
    assert p.returncode != 0 and "REFUSED" in p.stdout  # no FREEZE.md
    _write(
        mini_repo / "docs/FREEZE.md",
        f"{freeze_lib.GATE_KEY}: {'0' * 64}\n{freeze_lib.RULE_KEY}: {'0' * 64}\n",
    )
    p = run(mini_repo, *fetch)  # wrong hashes
    assert p.returncode != 0 and "changed since" in p.stdout
    assert not (mini_repo / "data").exists()  # nothing was fetched or created


def test_a_valid_freeze_opens_the_check_and_a_later_edit_closes_it(frozen_repo):
    fetch = _load("gate_fetch", frozen_repo / "scripts" / "fetch_fastf1_cache.py")
    args = Namespace(holdout=True, season=None, year=None, race=None, event=None)
    assert fetch.check_years(args) is None
    assert freeze_lib.check_freeze(frozen_repo) is None
    cfg = yaml.safe_load((frozen_repo / "config/gate.yaml").read_text())
    cfg["metrics"][1]["target"] = 0.01  # loosened after the freeze
    _write(frozen_repo / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    assert "config/gate.yaml has changed" in fetch.check_years(args)
    p = run(frozen_repo, "scripts/fetch_fastf1_cache.py", "--holdout")
    assert p.returncode != 0 and "REFUSED" in p.stdout


def test_a_changed_comparison_rule_also_closes_the_holdout(frozen_repo):
    _write(frozen_repo / "docs/COMPARISON_RULE.md", "# edited after the freeze\n")
    assert "COMPARISON_RULE.md has changed" in freeze_lib.check_freeze(frozen_repo)


def test_2025_is_still_refused_without_the_flag(mini_repo):
    p = run(mini_repo, "scripts/fetch_fastf1_cache.py", "--season", "2025")
    assert p.returncode != 0 and "holdout" in p.stdout


def test_write_freeze_records_what_the_plan_names_and_writes_once(mini_repo):
    p = run(mini_repo, "scripts/write_freeze.py", "--commit", "abc1234")
    assert p.returncode == 0, p.stdout + p.stderr
    freeze = mini_repo / "docs/FREEZE.md"
    text = freeze.read_text(encoding="utf-8")
    assert freeze_lib.read_freeze_value(freeze, "commit") == "abc1234"
    assert freeze_lib.read_freeze_value(freeze, freeze_lib.GATE_KEY) == freeze_lib.sha256_text_file(
        mini_repo / "config/gate.yaml"
    )
    assert freeze_lib.read_freeze_value(freeze, freeze_lib.RULE_KEY) == freeze_lib.sha256_text_file(
        mini_repo / "docs/COMPARISON_RULE.md"
    )
    assert freeze_lib.read_freeze_value(freeze, "weekend_prior") == "off"
    assert "eligibility.min_lap_coverage: 0.9" in text and "long_runs.min_laps: 6" in text
    assert "leak_tests: == 1.0" in text  # the thresholds
    p2 = run(mini_repo, "scripts/write_freeze.py", "--commit", "def5678")
    assert p2.returncode == 2 and "already exists" in p2.stdout
    assert freeze.read_text(encoding="utf-8") == text  # not overwritten


def test_write_freeze_refuses_a_bad_commit_and_an_unknown_prior(mini_repo):
    assert run(mini_repo, "scripts/write_freeze.py", "--commit", "not a hash").returncode == 2
    _write(mini_repo / "config/strategy.yaml", "weekend_prior: sometimes\n")
    assert run(mini_repo, "scripts/write_freeze.py", "--commit", "abc1234").returncode == 2
    assert not (mini_repo / "docs/FREEZE.md").exists()


# ---- the holdout run, once ------------------------------------------------------------------------------


def test_holdout_run_is_refused_without_a_freeze_and_leaves_no_lock(mini_repo):
    p = run(mini_repo, "eval/evaluate.py", "eval-holdout")
    assert p.returncode != 0 and "REFUSED" in p.stdout
    assert not (mini_repo / "reports/holdout.lock").exists()


def test_holdout_runs_once(frozen_repo):
    first = run(frozen_repo, "eval/evaluate.py", "eval-holdout")
    assert first.returncode == 0, first.stdout + first.stderr
    assert (frozen_repo / "reports/holdout.lock").is_file()
    result = json.loads((frozen_repo / "reports/holdout.json").read_text())
    assert result["holdout_year"] == 2025
    assert result["freeze_commit"] == git(frozen_repo, "rev-parse", "HEAD")
    lock_before = (frozen_repo / "reports/holdout.lock").read_text()
    second = run(frozen_repo, "eval/evaluate.py", "eval-holdout")
    assert second.returncode != 0 and "It runs once" in second.stdout
    assert (frozen_repo / "reports/holdout.lock").read_text() == lock_before


def test_a_crashed_holdout_step_still_consumes_the_run(frozen_repo):
    cfg = yaml.safe_load((frozen_repo / "config/gate.yaml").read_text())
    cfg["holdout"]["steps"] = [{"name": "boom", "argv": ["{python}", "-c", "raise SystemExit(3)"]}]
    _write(frozen_repo / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    # the gate file changed after the freeze, so the holdout is closed: commit and re-freeze
    (frozen_repo / "docs/FREEZE.md").unlink()
    commit_all(frozen_repo)
    assert run(frozen_repo, "scripts/write_freeze.py").returncode == 0
    first = run(frozen_repo, "eval/evaluate.py", "eval-holdout")
    assert first.returncode == 1  # a step failed: reported, not hidden
    assert (frozen_repo / "reports/holdout.lock").is_file()
    assert run(frozen_repo, "eval/evaluate.py", "eval-holdout").returncode != 0


# ---- the dependency audit --------------------------------------------------------------------------------


def test_audit_fails_on_an_unaccepted_finding_and_passes_when_decisions_accepts_it(tmp_path):
    report = tmp_path / "pip.json"
    report.write_text(
        json.dumps(
            {
                "dependencies": [
                    {
                        "name": "a",
                        "version": "1",
                        "vulns": [{"id": "PYSEC-1", "aliases": ["CVE-2026-1"]}],
                    },
                    {"name": "b", "version": "2", "vulns": []},
                ]
            }
        )
    )
    decisions = tmp_path / "DECISIONS.md"
    decisions.write_text("# D\nACCEPTED-VULN: PYSEC-9 some other one, dev only\n")
    argv = [
        sys.executable,
        str(SCRIPTS / "audit_check.py"),
        "pip",
        str(report),
        "--decisions",
        str(decisions),
    ]
    assert subprocess.run(argv, capture_output=True, text=True).returncode == 1
    decisions.write_text("ACCEPTED-VULN: cve-2026-1 not reachable: parsing only trusted files\n")
    assert subprocess.run(argv, capture_output=True, text=True).returncode == 0
    decisions.write_text("ACCEPTED-VULN: CVE-2026-1\n")  # no reason: does not count
    assert subprocess.run(argv, capture_output=True, text=True).returncode == 1


def test_npm_audit_findings_are_read_by_advisory_id(tmp_path):
    doc = {
        "vulnerabilities": {
            "left": {
                "severity": "high",
                "via": [
                    {
                        "source": 1,
                        "title": "t",
                        "url": "https://github.com/advisories/GHSA-aaaa-bbbb-cccc",
                    }
                ],
            },
            "right": {"severity": "high", "via": ["left"]},  # derivative: judged through "left"
        }
    }
    findings = audit_check.npm_findings(doc)
    assert len(findings) == 1 and "GHSA-AAAA-BBBB-CCCC" in findings[0][1]
    assert audit_check.judge(findings, {"GHSA-AAAA-BBBB-CCCC"}) == []
    assert len(audit_check.judge(findings, set())) == 1


# ---- review fixes: empty holdout, fresh clone, freeze checks, no-report pytest ---------------------------


def _set_steps(root: Path, steps: list) -> None:
    cfg = yaml.safe_load((root / "config/gate.yaml").read_text())
    cfg["holdout"]["steps"] = steps
    _write(root / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))


def test_write_freeze_refuses_a_holdout_with_no_steps(mini_repo):
    _set_steps(mini_repo, [])
    p = run(mini_repo, "scripts/write_freeze.py", "--commit", "abc1234")
    assert p.returncode == 2 and "holdout.steps" in p.stdout and "config/gate.yaml" in p.stdout
    assert not (mini_repo / "docs/FREEZE.md").exists()


def test_a_holdout_with_no_steps_does_not_use_up_the_run(mini_repo):
    # a freeze written while the steps existed, then the steps removed (hash then differs): build the
    # state directly so eval-holdout's own emptiness check is what refuses
    _set_steps(mini_repo, [])
    commit_all(mini_repo)
    head = git(mini_repo, "rev-parse", "HEAD")
    sha = freeze_lib.sha256_text_file
    _write(
        mini_repo / "docs/FREEZE.md",
        f"commit: {head}\n{freeze_lib.GATE_KEY}: {sha(mini_repo / 'config/gate.yaml')}\n"
        f"{freeze_lib.RULE_KEY}: {sha(mini_repo / 'docs/COMPARISON_RULE.md')}\n"
        f"{freeze_lib.PARAMS_KEY}: {sha(mini_repo / 'params.yaml')}\n"
        f"{freeze_lib.STRATEGY_KEY}: {sha(mini_repo / 'config/strategy.yaml')}\n",
    )
    p = run(mini_repo, "eval/evaluate.py", "eval-holdout")
    assert p.returncode == 2 and "holdout.steps" in p.stdout and "config/gate.yaml" in p.stdout
    assert not (mini_repo / "reports/holdout.lock").exists()
    assert not (mini_repo / "reports/holdout.json").exists()


def test_a_committed_holdout_result_refuses_a_rerun_without_the_lock(frozen_repo):
    # a fresh clone has reports/holdout.json (committed) but no lock
    _write(frozen_repo / "reports/holdout.json", "{}\n")
    p = run(frozen_repo, "eval/evaluate.py", "eval-holdout")
    assert p.returncode == 2 and "reports/holdout.json" in p.stdout and "REFUSED" in p.stdout
    assert not (frozen_repo / "reports/holdout.lock").exists()


def test_the_lock_is_not_gitignored_so_it_survives_a_clone():
    for rel, ignored in (
        ("reports/holdout.lock", False),
        ("reports/holdout.json", False),
        ("reports/coverage.json", True),
    ):
        p = subprocess.run(
            ["git", "check-ignore", "-q", rel], cwd=ROOT, capture_output=True, text=True
        )
        assert (p.returncode == 0) == ignored, rel


def test_the_freeze_records_params_and_strategy_hashes_and_a_change_closes_it(frozen_repo):
    freeze = frozen_repo / "docs/FREEZE.md"
    sha = freeze_lib.sha256_text_file
    assert freeze_lib.read_freeze_value(freeze, freeze_lib.PARAMS_KEY) == sha(
        frozen_repo / "params.yaml"
    )
    assert freeze_lib.read_freeze_value(freeze, freeze_lib.STRATEGY_KEY) == sha(
        frozen_repo / "config/strategy.yaml"
    )
    assert freeze_lib.check_freeze(frozen_repo) is None
    _write(frozen_repo / "params.yaml", "eligibility:\n  min_lap_coverage: 0.5\n")
    assert "params.yaml has changed" in freeze_lib.check_freeze(frozen_repo)
    p = run(frozen_repo, "eval/evaluate.py", "eval-holdout")
    assert p.returncode == 2 and not (frozen_repo / "reports/holdout.lock").exists()


def test_a_changed_strategy_file_closes_the_holdout(frozen_repo):
    _write(frozen_repo / "config/strategy.yaml", 'weekend_prior: "all_sessions"\n')
    assert "config/strategy.yaml has changed" in freeze_lib.check_freeze(frozen_repo)


def test_a_freeze_without_the_new_hashes_is_not_valid(mini_repo):
    sha = freeze_lib.sha256_text_file
    _write(
        mini_repo / "docs/FREEZE.md",
        f"{freeze_lib.GATE_KEY}: {sha(mini_repo / 'config/gate.yaml')}\n"
        f"{freeze_lib.RULE_KEY}: {sha(mini_repo / 'docs/COMPARISON_RULE.md')}\n",
    )
    assert "does not record a valid" in freeze_lib.check_freeze(mini_repo)


def test_write_freeze_refuses_any_dirty_tracked_file(mini_repo):
    commit_all(mini_repo)
    _write(mini_repo / "src/parc/data/store.py", STORE + "\n# edited\n")  # not a frozen file
    p = run(mini_repo, "scripts/write_freeze.py")
    assert p.returncode == 2 and "store.py" in p.stdout
    assert not (mini_repo / "docs/FREEZE.md").exists()
    # an explicit --commit does not skip the check inside a git repository
    p = run(mini_repo, "scripts/write_freeze.py", "--commit", "abc1234")
    assert p.returncode == 2 and not (mini_repo / "docs/FREEZE.md").exists()


def test_holdout_run_refuses_when_head_is_not_the_frozen_commit(frozen_repo):
    _write(frozen_repo / "README.txt", "a later commit\n")
    commit_all(frozen_repo)
    p = run(frozen_repo, "eval/evaluate.py", "eval-holdout")
    assert p.returncode == 2 and "HEAD" in p.stdout and "REFUSED" in p.stdout
    assert not (frozen_repo / "reports/holdout.lock").exists()


def test_a_pytest_run_that_writes_no_report_is_unmeasured_not_missed(mini_repo):
    _write(
        mini_repo / "pyproject.toml",
        '[tool.pytest.ini_options]\naddopts = "--no-such-pytest-flag"\n',
    )
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert "leak_tests | n/a" in p.stdout and "UNMEASURED" in p.stdout
    assert "MISSED" not in p.stdout
    assert p.returncode == 1  # a broken metric still fails the gate


# ---- an accepted miss: reported as MISSED, named by a decision, never a loosened target -------------------


def _accept(
    root: Path, metric: str = "needs_a_report", ref: str = "D77", headings=("D77",)
) -> None:
    cfg = yaml.safe_load((root / "config/gate.yaml").read_text())
    for m in cfg["metrics"]:
        if m["id"] == metric:
            m["accepted_miss"] = ref
    _write(root / "config/gate.yaml", yaml.safe_dump(cfg, sort_keys=False))
    _write(
        root / "docs/DECISIONS.md",
        "# Decisions\n\n" + "".join(f"### {h} a decision\n\ntext\n\n" for h in headings),
    )


def test_a_missed_metric_fails_but_passes_with_an_accepted_miss(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    assert run(mini_repo, "eval/evaluate.py", "gate").returncode == 1  # no accepted_miss: fails
    _accept(mini_repo)
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "GATE PASSED" in p.stdout


def test_an_accepted_miss_is_still_shown_as_missed_with_its_number(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    _accept(mini_repo)
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert "MISSED (accepted, D77)" in p.stdout
    assert "needs_a_report 0.25" in p.stdout  # the summary line names the number
    cfg = yaml.safe_load((mini_repo / "config/gate.yaml").read_text())
    assert cfg["metrics"][1]["target"] == 0.5  # the target is untouched


def test_an_accepted_miss_does_not_fail_under_strict_and_is_printed(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    _accept(mini_repo)
    p = run(mini_repo, "eval/evaluate.py", "gate", "--strict")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "MISSED (accepted, D77)" in p.stdout


def test_an_accepted_miss_does_not_excuse_another_missed_metric(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    _accept(mini_repo)
    _write(mini_repo / "src/parc/data/store.py", STORE.replace("if r <= cut", "if r <= cut + 100"))
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 1 and "leak_tests MISSED" in p.stdout


def test_a_decision_id_that_is_not_in_decisions_fails_the_gate(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    _accept(mini_repo, ref="D99", headings=("D77",))
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 1 and "GATE FAILED" in p.stdout
    assert "D99" in p.stdout and "docs/DECISIONS.md" in p.stdout
    _accept(mini_repo, ref="seventy-seven")  # not an id at all
    assert run(mini_repo, "eval/evaluate.py", "gate").returncode == 1


def test_a_bad_decision_id_fails_even_when_the_metric_is_met(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.75}}))
    _accept(mini_repo, ref="D99")
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 1 and "D99" in p.stdout


def test_accepted_miss_on_a_met_metric_is_ignored_with_a_warning(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.75}}))
    _accept(mini_repo)
    p = run(mini_repo, "eval/evaluate.py", "gate")
    assert p.returncode == 0, p.stdout
    assert "WARNING" in p.stdout and "needs_a_report" in p.stdout and "ignored" in p.stdout
    assert "MISSED (accepted" not in p.stdout


def test_the_summary_json_records_accepted_misses(mini_repo):
    _write(mini_repo / "reports/x.json", json.dumps({"a": {"b": 0.25}}))
    _accept(mini_repo)
    assert run(mini_repo, "eval/evaluate.py", "eval").returncode == 0
    doc = json.loads((mini_repo / "reports/eval_summary.json").read_text())
    assert doc["counts"]["MISSED"] == 1  # still counted as missed
    assert doc["accepted_misses"] == [
        {"id": "needs_a_report", "decision": "D77", "value": 0.25, "op": ">=", "target": 0.5}
    ]
    assert run(mini_repo, "eval/evaluate.py", "gate", "--from-summary").returncode == 0


def test_the_real_gate_accepts_only_the_two_signed_misses_by_a_real_decision():
    cfg = evaluate.load_gate(ROOT)
    accepted = {m["id"]: m["accepted_miss"] for m in cfg["metrics"] if m.get("accepted_miss")}
    assert accepted == {"rag_ndcg_at_10": "D77", "ttft_local_s": "D77"}
    assert set(accepted.values()) <= evaluate.decision_ids(ROOT)

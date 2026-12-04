"""Measure the signed metrics and apply the gate (PLAN_TRACK_A.md A7, "CI gate"; D48, D55).

    python eval/evaluate.py eval                 # measure every metric of config/gate.yaml, print, write
                                                 # reports/eval_summary.json; exits 0 whatever the numbers
    python eval/evaluate.py gate                 # measure, then exit 1 if any measured metric misses its target
    python eval/evaluate.py gate --from-summary  # use reports/eval_summary.json from `eval` (refused if stale)
    python eval/evaluate.py gate --strict        # also exit 1 for a metric that could not be measured
    python eval/evaluate.py eval-holdout         # once, after docs/FREEZE.md, at the frozen commit, with
                                                 # holdout.steps set; writes reports/holdout.lock (tracked)

The metrics, targets and operators are in `config/gate.yaml` and nowhere else. This script computes
nothing the gate file does not name, and it never edits a threshold: a missed target is printed as
MISSED, with the number that missed it (CLAUDE.md, "Honesty in results").

Each metric has a kind:

- `pytest`: the pass rate of the named tests (passed / (passed + failed + errors)); skipped tests
  do not count. A metric that ran fewer than `min_tests` tests is UNMEASURED, so a selection that
  matches nothing can never pass.
- `json`: a number at a dotted key of a JSON file the pipeline wrote; `present: true` makes it 1.0
  when the key exists and 0.0 when it does not.
- `md_table`: a number from a Markdown table row (the RAG measurement in eval/rag_errors.md).

A metric with `needs_data: true` reads something that exists only on a machine with the FastF1 cache
or the models (reports/ is gitignored). Without it the metric is UNMEASURED, listed by name, and the
default gate does not fail on it; `--strict` does, and `--strict` is what the freeze run uses. A
metric without `needs_data` that cannot be measured fails the gate.

Statuses: MET, MISSED, UNMEASURED. The gate's exit code is 1 on any MISSED, 0 otherwise (and 1 on
UNMEASURED with --strict or a metric not marked needs_data).

A metric may carry `accepted_miss: D<n>`: a person has accepted that this target is missed, in the
named `### D<n>` entry of docs/DECISIONS.md. The target is not changed. Such a metric is still
measured and still printed as MISSED ("MISSED (accepted, D<n>)"), listed in the summary and recorded
in the summary JSON, but it does not fail the gate, with or without --strict. The id must match a
heading in docs/DECISIONS.md or the gate fails; on a metric that is not MISSED the field is ignored
with a warning.
"""

from __future__ import annotations

import argparse
import json
import operator
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import freeze_lib  # noqa: E402

OPS = {">=": operator.ge, "<=": operator.le, "==": operator.eq}
MET, MISSED, UNMEASURED = "MET", "MISSED", "UNMEASURED"
SUMMARY_REL = "reports/eval_summary.json"
HOLDOUT_REL = "reports/holdout.json"
DECISIONS_REL = "docs/DECISIONS.md"
DECISION_ID = re.compile(r"^D\d+$")


# ---- the gate file ---------------------------------------------------------------------------------


def load_gate(root: Path) -> dict:
    path = Path(root) / freeze_lib.GATE_REL
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    ids = [m["id"] for m in cfg["metrics"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate metric ids")
    for m in cfg["metrics"]:
        if m["op"] not in OPS:
            raise ValueError(f"{path}: metric {m['id']!r} has unknown operator {m['op']!r}")
        if m["kind"] not in ("pytest", "json", "md_table"):
            raise ValueError(f"{path}: metric {m['id']!r} has unknown kind {m['kind']!r}")
    return cfg


# ---- measuring one metric --------------------------------------------------------------------------


def _result(m: dict, value: float | None, detail: str) -> dict:
    if value is None:
        status = UNMEASURED
    else:
        status = MET if OPS[m["op"]](value, m["target"]) else MISSED
    return {
        "id": m["id"],
        "label": m["label"],
        "kind": m["kind"],
        "op": m["op"],
        "target": m["target"],
        "value": value,
        "status": status,
        "needs_data": bool(m.get("needs_data", False)),
        "accepted_miss": m.get("accepted_miss"),
        "detail": detail,
    }


def run_env(root: Path) -> dict:
    """The environment of a measurement: the tree under test comes first on the import path, so a
    copy of the repository under test never imports the working tree through an editable install."""
    env = dict(os.environ)
    src = str(Path(root) / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def measure_pytest(m: dict, root: Path, python: str | None = None) -> dict:
    python = python or sys.executable
    marker = m.get("marker")
    with tempfile.TemporaryDirectory() as tmp:
        junit = Path(tmp) / "junit.xml"
        cmd = [python, "-m", "pytest", *m["paths"], "-q", "-p", "no:cacheprovider"]
        cmd += ["-m", marker if marker else "not needs_cache"]
        if m.get("k"):
            cmd += ["-k", m["k"]]
        cmd += [f"--junitxml={junit}"]
        proc = subprocess.run(
            cmd,
            cwd=root,
            env=run_env(root),
            capture_output=True,
            text=True,
            timeout=m.get("timeout_s", 1800),
        )
        if not junit.is_file():
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-5:]
            # pytest crashed or was misconfigured: nothing was measured. UNMEASURED, never a number, so a
            # crash can never read as a MISSED target (and gate-break can never read it as "caught").
            return _result(
                m, None, f"pytest wrote no report (exit {proc.returncode}): {' | '.join(tail)}"
            )
        suite = ET.parse(junit).getroot()
        suites = [suite] if suite.tag == "testsuite" else list(suite)
        n = lambda a: sum(int(s.get(a, 0)) for s in suites)  # noqa: E731
        tests, failures, errors, skipped = n("tests"), n("failures"), n("errors"), n("skipped")
    ran = tests - skipped
    passed = ran - failures - errors
    detail = f"{passed} passed, {failures} failed, {errors} errors, {skipped} skipped"
    if ran < int(m.get("min_tests", 1)):
        return _result(
            m, None, f"{detail}; fewer than the {m.get('min_tests', 1)} tests this metric needs ran"
        )
    return _result(m, passed / ran, detail)


def _dig(data, dotted: str):
    for part in dotted.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def measure_json(m: dict, root: Path) -> dict:
    path = Path(root) / m["path"]
    if not path.is_file():
        return _result(m, None, f"{m['path']} does not exist (run the step that writes it)")
    value = _dig(json.loads(path.read_text(encoding="utf-8")), m["key"])
    if m.get("present"):
        return _result(m, 1.0 if value is not None else 0.0, f"{m['key']} in {m['path']}")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return _result(m, None, f"{m['key']} in {m['path']} is not a number ({value!r})")
    return _result(m, float(value), f"{m['key']} in {m['path']}")


def measure_md_table(m: dict, root: Path) -> dict:
    path = Path(root) / m["path"]
    if not path.is_file():
        return _result(m, None, f"{m['path']} does not exist")
    header: list[str] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and header is None and m["column"] in cells:
            header = cells
            continue
        if header and line.lstrip().startswith("|") and cells and cells[0] == m["row"]:
            try:
                return _result(
                    m,
                    float(cells[header.index(m["column"])]),
                    f"{m['row']}, {m['column']} in {m['path']}",
                )
            except ValueError:
                break
    return _result(m, None, f"row {m['row']!r}, column {m['column']!r} not found in {m['path']}")


def measure_metric(m: dict, root: Path, python: str | None = None) -> dict:
    kind = m["kind"]
    if kind == "pytest":
        return measure_pytest(m, root, python)
    if kind == "json":
        return measure_json(m, root)
    return measure_md_table(m, root)


def measure_all(root: Path, cfg: dict, only: set[str] | None = None, log=print) -> list[dict]:
    out = []
    for m in cfg["metrics"]:
        if only is not None and m["id"] not in only:
            continue
        log(f"  measuring {m['id']} ...")
        out.append(measure_metric(m, root))
    return out


# ---- reporting and the verdict --------------------------------------------------------------------


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.4g}"


def is_accepted_miss(r: dict) -> bool:
    return r["status"] == MISSED and bool(r.get("accepted_miss"))


def _status_text(r: dict) -> str:
    # The status stays MISSED; the decision that accepted it is written beside it, never instead of it.
    return f"{MISSED} (accepted, {r['accepted_miss']})" if is_accepted_miss(r) else r["status"]


def format_table(results: list[dict]) -> str:
    rows = ["metric | value | target | status | detail", "---|---|---|---|---"]
    for r in results:
        rows.append(
            f"{r['id']} | {_fmt(r['value'])} | {r['op']} {r['target']} | {_status_text(r)} | {r['detail']}"
        )
    return "\n".join(rows)


def accepted_misses(results: list[dict]) -> list[dict]:
    return [r for r in results if is_accepted_miss(r)]


def decision_ids(root: Path) -> set[str]:
    path = Path(root) / DECISIONS_REL
    if not path.is_file():
        return set()
    text = path.read_text(encoding="utf-8")
    return set(re.findall(r"^### (D\d+)\b", text, flags=re.MULTILINE))


def check_accepted(cfg: dict, root: Path, results: list[dict]) -> tuple[list[str], list[str]]:
    """(errors, warnings) for the `accepted_miss` fields of the gate file. An id that is not a
    `### D<n>` heading of docs/DECISIONS.md is an error; the field on a metric that is not MISSED is
    ignored, with a warning."""
    errors, warnings = [], []
    known = decision_ids(root)
    by_id = {r["id"]: r for r in results}
    for m in cfg["metrics"]:
        ref = m.get("accepted_miss")
        if ref is None:
            continue
        if not isinstance(ref, str) or not DECISION_ID.match(ref):
            errors.append(
                f"{m['id']}: accepted_miss {ref!r} is not a decision id such as D77 "
                f"(config/gate.yaml)"
            )
        elif ref not in known:
            errors.append(
                f"{m['id']}: accepted_miss {ref} has no '### {ref}' heading in {DECISIONS_REL}; "
                f"write the decision first"
            )
        r = by_id.get(m["id"])
        if r is not None and r["status"] != MISSED:
            warnings.append(
                f"{m['id']}: accepted_miss {ref} is ignored, the metric is {r['status']}, not MISSED"
            )
    return errors, warnings


def verdict(results: list[dict], strict: bool = False) -> tuple[bool, list[str]]:
    """(passed, reasons). MISSED always fails. UNMEASURED fails under --strict, and always fails a
    metric that is not marked needs_data (a test selection that matched nothing is a broken gate)."""
    reasons = []
    for r in results:
        if is_accepted_miss(r):
            continue  # reported (table, summary, JSON) but accepted by a named decision; never loosened
        if r["status"] == MISSED:
            reasons.append(
                f"{r['id']} MISSED: {_fmt(r['value'])} (target {r['op']} {r['target']}); {r['detail']}"
            )
        elif r["status"] == UNMEASURED and (strict or not r["needs_data"]):
            reasons.append(f"{r['id']} UNMEASURED: {r['detail']}")
    return (not reasons), reasons


def summary_doc(root: Path, results: list[dict]) -> dict:
    return {
        "written_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "gate_yaml_sha256": freeze_lib.sha256_text_file(Path(root) / freeze_lib.GATE_REL),
        "counts": {s: sum(r["status"] == s for r in results) for s in (MET, MISSED, UNMEASURED)},
        "accepted_misses": [
            {
                "id": r["id"],
                "decision": r["accepted_miss"],
                "value": r["value"],
                "op": r["op"],
                "target": r["target"],
            }
            for r in accepted_misses(results)
        ],
        "metrics": results,
    }


def write_json(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _print_accepted(results: list[dict]) -> None:
    for r in accepted_misses(results):
        print(
            f"MISSED (accepted, {r['accepted_miss']}): {r['id']} {_fmt(r['value'])} "
            f"(target {r['op']} {r['target']}); {r['detail']}"
        )


def cmd_eval(root: Path, args) -> int:
    cfg = load_gate(root)
    results = measure_all(root, cfg, set(args.only) if args.only else None)
    print(format_table(results))
    doc = summary_doc(root, results)
    write_json(Path(root) / SUMMARY_REL, doc)
    print(
        f"\n{doc['counts']['MET']} met, {doc['counts']['MISSED']} missed, "
        f"{doc['counts']['UNMEASURED']} unmeasured; written {SUMMARY_REL}"
    )
    _print_accepted(results)
    return 0


def cmd_gate(root: Path, args) -> int:
    cfg = load_gate(root)
    if args.from_summary:
        path = Path(root) / SUMMARY_REL
        if not path.is_file():
            print(f"GATE REFUSED: {SUMMARY_REL} does not exist; run `make eval` first.")
            return 2
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("gate_yaml_sha256") != freeze_lib.sha256_text_file(
            Path(root) / freeze_lib.GATE_REL
        ):
            print(
                f"GATE REFUSED: {SUMMARY_REL} was written for a different config/gate.yaml; run `make eval` again."
            )
            return 2
        results = doc["metrics"]
        have = {r["id"] for r in results}
        if have != {m["id"] for m in cfg["metrics"]}:
            print(
                f"GATE REFUSED: {SUMMARY_REL} does not hold exactly the metrics of config/gate.yaml."
            )
            return 2
    else:
        results = measure_all(root, cfg)
    # The decision ids come from the gate file as it is now, so a summary and a live run agree.
    by_cfg = {m["id"]: m.get("accepted_miss") for m in cfg["metrics"]}
    for r in results:
        r["accepted_miss"] = by_cfg.get(r["id"])
    print(format_table(results))
    errors, warnings = check_accepted(cfg, root, results)
    for w in warnings:
        print(f"WARNING: {w}")
    _print_accepted(results)
    ok, reasons = verdict(results, strict=args.strict)
    if errors:
        ok = False
        reasons = errors + reasons
    unmeasured = [r["id"] for r in results if r["status"] == UNMEASURED]
    if unmeasured and not args.strict:
        print(
            f"\nNOTE: {len(unmeasured)} metric(s) not measured here (need data or reports): {', '.join(unmeasured)}. "
            "`--strict` fails on them."
        )
    if ok:
        print("\nGATE PASSED")
        return 0
    print("\nGATE FAILED")
    for why in reasons:
        print(f"  - {why}")
    return 1


# ---- the holdout run (once) --------------------------------------------------------------------------


def cmd_eval_holdout(root: Path, args) -> int:
    root = Path(root)
    refusal = freeze_lib.check_freeze(root)
    if refusal:
        print(refusal)
        return 2
    lock = root / freeze_lib.LOCK_REL
    result = root / HOLDOUT_REL
    if lock.exists():
        print(
            f"REFUSED: the holdout has been run ({freeze_lib.LOCK_REL} exists: {lock.read_text(encoding='utf-8').strip()[:200]}). "
            f"It runs once; the result is in {HOLDOUT_REL}."
        )
        return 2
    if result.exists():
        # A fresh clone has the committed result but may have lost the lock: the result alone closes it.
        print(
            f"REFUSED: the holdout has been run ({HOLDOUT_REL} exists). It runs once; "
            f"the result is in {HOLDOUT_REL}."
        )
        return 2
    head_refusal = freeze_lib.check_head(root)
    if head_refusal:
        print(head_refusal)
        return 2
    cfg = load_gate(root)
    if not ((cfg.get("holdout") or {}).get("steps") or []):
        print(
            "REFUSED: holdout.steps in config/gate.yaml is empty, so this run would score no 2025 race "
            "and still use up the one run. A person adds the steps before the freeze; none are added here."
        )
        return 2
    # The lock is written before anything runs, with exclusive creation: a crash, a second terminal or
    # a changed mind cannot give a second look at the holdout. A person who must rerun deletes it, and
    # says so in docs/DECISIONS.md.
    lock.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    try:
        with open(lock, "x", encoding="utf-8") as fh:
            fh.write(
                f"started {stamp}; gate_yaml_sha256 {freeze_lib.sha256_text_file(root / freeze_lib.GATE_REL)}\n"
            )
    except FileExistsError:
        print(f"REFUSED: {freeze_lib.LOCK_REL} was created by another run just now.")
        return 2
    steps = []
    failed = False
    for step in (cfg.get("holdout") or {}).get("steps") or []:
        argv = [sys.executable if a == "{python}" else a for a in step["argv"]]
        print(f"  holdout step {step['name']}: {' '.join(argv)}")
        proc = subprocess.run(argv, cwd=root, env=run_env(root), capture_output=True, text=True)
        steps.append(
            {
                "name": step["name"],
                "returncode": proc.returncode,
                "tail": (proc.stdout + proc.stderr)[-2000:],
            }
        )
        if proc.returncode != 0:
            failed = True
    results = measure_all(root, cfg)
    print(format_table(results))
    doc = summary_doc(root, results)
    doc["holdout_year"] = (cfg.get("holdout") or {}).get("year", 2025)
    doc["steps"] = steps
    doc["freeze_commit"] = freeze_lib.read_freeze_value(root / freeze_lib.FREEZE_REL, "commit")
    write_json(root / HOLDOUT_REL, doc)
    with open(lock, "a", encoding="utf-8") as fh:
        fh.write(
            f"finished {datetime.now(UTC).isoformat(timespec='seconds')}; "
            f"{'a step failed' if failed else 'complete'}; result {HOLDOUT_REL}\n"
        )
    print(f"\nHoldout run recorded in {HOLDOUT_REL}: {doc['counts']}. It cannot be run again.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("command", choices=["eval", "gate", "eval-holdout"])
    ap.add_argument(
        "--root", type=Path, default=ROOT, help="the repository to measure (default: this one)"
    )
    ap.add_argument("--strict", action="store_true", help="gate: an unmeasured metric fails")
    ap.add_argument(
        "--from-summary", action="store_true", help="gate: read reports/eval_summary.json"
    )
    ap.add_argument("--only", nargs="*", help="eval: measure only these metric ids")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    return {"eval": cmd_eval, "gate": cmd_gate, "eval-holdout": cmd_eval_holdout}[args.command](
        root, args
    )


if __name__ == "__main__":
    sys.exit(main())

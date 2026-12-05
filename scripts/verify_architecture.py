"""Document, ownership and import checks for Parc Fermé (Track B's `make architecture`).

Standard library only. Each check is one line of output; any failure exits non-zero.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Both tracks may evolve their own build prompt; the checker validates the interface, not an obsolete byte hash.
TRACK_B_PACKAGES = {"lab", "learn", "runs", "runs_api", "world", "bridge"}
OLD_UNIVERSAL_CAVEAT = "ignores tyre temperature, damage and driver error"


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def decision_ids() -> set[int]:
    return {int(m) for m in re.findall(r"^### D(\d+)\b", read("docs/DECISIONS.md"), re.M)}


def plan_checks(plan: str) -> list[tuple[str, bool]]:
    headings = re.findall(r"^### (W\d)\b", plan, re.M)
    return [
        ("PLAN.md has phases W0 to W9, in order", headings == [f"W{i}" for i in range(10)]),
        ("PLAN.md sequences no Track A task", not re.search(r"^#+ .*\bA[1-7]\b", plan, re.M)),
        ("PLAN.md does not sequence the archived telemetry sub-tasks", not re.search(r"Tasks? 6[abcd]", plan)),
        (
            "PLAN.md W9 reads the publication and implements StrategyBackend",
            all(x in plan for x in ("TelemetryPublicationAdapter", "ParcStrategyBackend", "StrategyBackend")),
        ),
        ("PLAN.md has no universal simulator caveat", OLD_UNIVERSAL_CAVEAT not in plan),
        ("PLAN.md points to the World overview", "docs/WORLD_OVERVIEW.md" in plan),
    ]


def design_checks() -> list[tuple[str, bool]]:
    hld, lld = read("docs/HLD.md"), read("docs/LLD.md")
    trace = read("docs/TRACEABILITY.md")
    return [
        (
            "HLD names one platform and its fidelities",
            all(x in hld for x in ("one logical simulation platform", "World full physics", "Lab race surrogate")),
        ),
        (
            "LLD defines the run contract and both interfaces",
            all(x in lld for x in ("SimulationRequest", "SimulationRun", "StrategyBackend", "TelemetryPublicationAdapter")),
        ),
        ("HLD and LLD link the World overview", "WORLD_OVERVIEW.md" in hld and "WORLD_OVERVIEW.md" in lld),
        ("WORLD_MODEL.md stays gated until the source audit", "INCOMPLETE" in read("docs/WORLD_MODEL.md")),
        (
            "TRACEABILITY maps the archived tasks",
            all(x in trace for x in ("Tasks 1–4", "Task 6:", "Task 21", "Task 23", "archive/PLAN-2026-11-25.md")),
        ),
    ]


def ownership_checks() -> list[tuple[str, bool]]:
    own = read("docs/OWNERSHIP.md")
    pkg_root = ROOT / "src" / "parc"
    packages = sorted(p.name for p in pkg_root.iterdir() if p.is_dir() and not p.name.startswith(("_", ".")))
    unclaimed = [p for p in packages if f"`{p}`" not in own]
    return [
        ("every package under src/parc/ is claimed in OWNERSHIP.md", not unclaimed),
        ("OWNERSHIP.md names both interfaces", "StrategyBackend" in own and "publication" in own),
    ] + ([("unclaimed: " + ", ".join(unclaimed), False)] if unclaimed else [])


def import_checks() -> list[tuple[str, bool]]:
    bad: list[str] = []
    for path in sorted((ROOT / "src" / "parc").rglob("*.py")):
        rel = path.relative_to(ROOT / "src")
        pkg = rel.parts[1] if len(rel.parts) > 2 else ""
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                parts = name.split(".")
                if parts[0] == "world":
                    bad.append(f"{rel} imports world/")
                if parts[0] != "parc" or len(parts) < 2:
                    continue
                target = parts[1]
                if pkg in TRACK_B_PACKAGES and target not in TRACK_B_PACKAGES | {"core"}:
                    allowed = pkg == "bridge" and name == "parc.strategy.protocol"
                    if not allowed:
                        bad.append(f"{rel} imports {name}")
                if pkg not in TRACK_B_PACKAGES | {""} and target in TRACK_B_PACKAGES:
                    bad.append(f"{rel} imports {name}")
                if pkg == "core" and target != "core":
                    bad.append(f"{rel} imports {name}")
    lab = ROOT / "src" / "parc" / "lab"
    lab_internal_bad = [b for b in bad if b.startswith("parc/lab")]
    return [
        ("imports follow ownership (CLAUDE.md invariant 9)", not bad),
        ("parc.lab imports only parc.lab and parc.core", lab.is_dir() and not lab_internal_bad),
    ] + [(f"  {b}", False) for b in bad]


def file_checks() -> list[tuple[str, bool]]:
    prompt = ROOT / "BUILD_PROMPT_TRACK_A.md"
    archive_readme = read("docs/archive/README.md")
    archived = sorted(p.name for p in (ROOT / "docs" / "archive").glob("*.md") if p.name != "README.md")
    return [
        (
            "BUILD_PROMPT_TRACK_A.md retains its Track A boundary",
            prompt.is_file()
            and all(
                marker in prompt.read_text(encoding="utf-8")
                for marker in ("PLAN_TRACK_A.md", "StrategyBackend", "Track A only")
            ),
        ),
        ("every archived file is listed in docs/archive/README.md", all(f"`{n}`" in archive_readme for n in archived)),
        ("the 2026 rules bundle is in config/rules/2026/", any((ROOT / "config/rules/2026").glob("*.yaml"))),
        ("world/ is the integration slot or the fork", (ROOT / "world" / "README.md").is_file()),
    ]


def decision_checks() -> list[tuple[str, bool]]:
    ids = decision_ids()
    missing = sorted(set(range(1, 41)) - ids)
    return [("DECISIONS.md has D01 to D40", not missing)] + (
        [("missing: " + ", ".join(f"D{i:02d}" for i in missing), False)] if missing else []
    )


LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def link_checks() -> list[tuple[str, bool]]:
    broken: list[str] = []
    docs = [ROOT / n for n in ("CLAUDE.md", "PLAN.md", "BUILD_PROMPT.md", "README.md") if (ROOT / n).is_file()]
    docs += sorted((ROOT / "docs").glob("*.md")) + sorted((ROOT / "docs" / "archive").glob("README.md"))
    docs += [ROOT / "world" / "README.md"]
    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            path = target.split("#", 1)[0]
            if path and not (doc.parent / path).exists():
                broken.append(f"{doc.relative_to(ROOT)} -> {target}")
    return [("relative links in current documents resolve", not broken)] + [(f"  {b}", False) for b in broken]


def frozen_model_check() -> list[tuple[str, bool]]:
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        head = subprocess.run(
            ["git", "show", "HEAD:docs/MATHEMATICAL_MODEL.md"],
            cwd=ROOT, env=env, capture_output=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        print("SKIP  MATHEMATICAL_MODEL.md frozen check (git or HEAD unavailable)")
        return []
    same = head == (ROOT / "docs" / "MATHEMATICAL_MODEL.md").read_bytes()
    return [("MATHEMATICAL_MODEL.md unchanged since the last commit (frozen)", same)]


def main() -> int:
    checks = (
        decision_checks()
        + plan_checks(read("PLAN.md"))
        + design_checks()
        + ownership_checks()
        + import_checks()
        + file_checks()
        + link_checks()
        + frozen_model_check()
    )
    failures = 0
    for name, ok in checks:
        if name.startswith("  ") or name.startswith(("missing:", "unclaimed:")):
            print(f"      {name.strip()}")
            continue
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        failures += not ok
    total = sum(1 for n, _ in checks if not n.startswith(("  ", "missing:", "unclaimed:")))
    print(f"\n{total - failures}/{total} architecture checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

"""Write docs/FREEZE.md, once (PLAN_TRACK_A.md A7 "Freeze and holdout"; D48). Run by a person.

    uv run --extra track-a python scripts/write_freeze.py            # reads the commit from git
    uv run --extra track-a python scripts/write_freeze.py --commit <hash>

Steps before it (the plan's step 1): the owner commits `config/gate.yaml` and the code. This script
refuses to run while ANY tracked file has uncommitted changes (the commit it records must contain the
files it hashes), while `holdout.steps` in `config/gate.yaml` is empty (a holdout that scores no 2025
race must not use up the one run), and it refuses to overwrite an existing `docs/FREEZE.md`: the file
is written once. A person who must redo a freeze deletes it deliberately
and records why in docs/DECISIONS.md.

It records the commit hash, the SHA-256 of the gate file, docs/COMPARISON_RULE.md, params.yaml and
config/strategy.yaml (line endings normalised), the weekend-prior setting of config/strategy.yaml, the eligibility and long-run
thresholds of params.yaml, and every gate threshold. Only after the file exists and its hashes match
does `scripts/fetch_fastf1_cache.py --holdout` open 2025.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import freeze_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class FreezeRefused(Exception):
    pass


def holdout_steps_refusal(gate: dict) -> str | None:
    if not ((gate.get("holdout") or {}).get("steps") or []):
        return (
            "holdout.steps in config/gate.yaml is empty, so the holdout would score no 2025 race and "
            "still use up the one run. A person adds the steps (and commits) before the freeze."
        )
    return None


def dirty_tracked_files(root: Path) -> str | None:
    """Uncommitted changes to tracked files; None when clean or when `root` is not a git checkout."""
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=root,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def git_commit(root: Path) -> str:
    def git(*a: str) -> str:
        try:
            proc = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise FreezeRefused("git is not available; pass --commit <hash>") from exc
        if proc.returncode != 0:
            raise FreezeRefused(
                f"git {' '.join(a)} failed: {proc.stderr.strip()}; pass --commit <hash>"
            )
        return proc.stdout.strip()

    return git("rev-parse", "HEAD")


def build_text(root: Path, commit: str) -> str:
    gate_path, rule_path = root / freeze_lib.GATE_REL, root / freeze_lib.RULE_REL
    for p in (gate_path, rule_path, root / freeze_lib.PARAMS_REL, root / freeze_lib.STRATEGY_REL):
        if not p.is_file():
            raise FreezeRefused(f"{p.relative_to(root)} does not exist")
    gate = yaml.safe_load(gate_path.read_text(encoding="utf-8"))
    empty = holdout_steps_refusal(gate)
    if empty:
        raise FreezeRefused(empty)
    strategy = yaml.safe_load((root / "config" / "strategy.yaml").read_text(encoding="utf-8"))
    params_path = root / "params.yaml"
    params = (
        yaml.safe_load(params_path.read_text(encoding="utf-8")) if params_path.is_file() else {}
    )
    weekend_prior = strategy.get("weekend_prior")
    if weekend_prior not in ("off", "best_session", "all_sessions"):
        raise FreezeRefused(
            f"config/strategy.yaml weekend_prior is {weekend_prior!r}, not one of the three variants"
        )
    lines = [
        "# FREEZE",
        "",
        "Written once by `scripts/write_freeze.py`, by a person, after the owner committed `config/gate.yaml`",
        "and the code (PLAN_TRACK_A.md A7, D48). Not edited afterwards. `scripts/fetch_fastf1_cache.py --holdout`",
        "and `make eval-holdout` refuse unless the hashes below match the files on disk; `make eval-holdout`",
        "also refuses unless git HEAD is the commit below.",
        "",
        "```",
        f"written_utc: {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"commit: {commit}",
        f"{freeze_lib.GATE_KEY}: {freeze_lib.sha256_text_file(gate_path)}",
        f"{freeze_lib.RULE_KEY}: {freeze_lib.sha256_text_file(rule_path)}",
        f"{freeze_lib.PARAMS_KEY}: {freeze_lib.sha256_text_file(params_path)}",
        f"{freeze_lib.STRATEGY_KEY}: {freeze_lib.sha256_text_file(root / freeze_lib.STRATEGY_REL)}",
        f"weekend_prior: {weekend_prior}",
        "```",
        "",
        "SHA-256 is taken over each file with line endings normalised to LF.",
        "",
        "## Eligibility and long-run thresholds (params.yaml, ASSUMED, chosen on 2022 to 2024)",
        "",
    ]
    for section in ("eligibility", "long_runs"):
        for k, v in (params.get(section) or {}).items():
            lines.append(f"- {section}.{k}: {v}")
    lines += ["", "## Gate thresholds (config/gate.yaml)", ""]
    for m in gate["metrics"]:
        lines.append(f"- {m['id']}: {m['op']} {m['target']}")
    lines.append("")
    return "\n".join(lines)


def write_freeze(root: Path, commit: str | None = None) -> Path:
    root = Path(root)
    out = root / freeze_lib.FREEZE_REL
    if out.exists():
        raise FreezeRefused(f"{freeze_lib.FREEZE_REL} already exists; the freeze is written once")
    dirty = dirty_tracked_files(root)
    if dirty:
        raise FreezeRefused(
            f"commit every change to a tracked file first, so the recorded commit contains it:\n{dirty}"
        )
    if commit is None:
        commit = git_commit(root)
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise FreezeRefused(f"{commit!r} is not a commit hash")
    text = build_text(root, commit)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "x", encoding="utf-8", newline="\n") as fh:  # "x": never overwrites
        fh.write(text)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument(
        "--commit", help="the commit hash to record (default: git's HEAD, after a clean-file check)"
    )
    args = ap.parse_args(argv)
    try:
        out = write_freeze(args.root.resolve(), args.commit)
    except (FreezeRefused, FileExistsError) as exc:
        print(f"REFUSED: {exc}")
        return 2
    print(f"wrote {out}; commit it. The 2025 holdout may be fetched once it is committed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

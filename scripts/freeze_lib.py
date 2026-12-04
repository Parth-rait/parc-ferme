"""The freeze check shared by the holdout fetch, the holdout run and the freeze writer (D48).

Standard library only: `scripts/fetch_fastf1_cache.py` runs under `uv run --with fastf1`, which need
not carry PyYAML.

`docs/FREEZE.md` is written once, by a person (`scripts/write_freeze.py`). It holds, as `key: value`
lines at the start of a line, the SHA-256 of `config/gate.yaml`, `docs/COMPARISON_RULE.md`,
`params.yaml` and `config/strategy.yaml`. The holdout stays closed unless every recorded hash matches
the files now on disk.

Hashes are taken over the file with line endings normalised to LF, so a Windows checkout with
`core.autocrlf=true` and a Linux checkout agree.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

GATE_REL = "config/gate.yaml"
RULE_REL = "docs/COMPARISON_RULE.md"
PARAMS_REL = "params.yaml"
STRATEGY_REL = "config/strategy.yaml"
FREEZE_REL = "docs/FREEZE.md"
LOCK_REL = "reports/holdout.lock"
RESULT_REL = "reports/holdout.json"

GATE_KEY = "gate_yaml_sha256"
RULE_KEY = "comparison_rule_sha256"
PARAMS_KEY = "params_yaml_sha256"
STRATEGY_KEY = "strategy_yaml_sha256"
HASHED = (
    (GATE_KEY, GATE_REL),
    (RULE_KEY, RULE_REL),
    (PARAMS_KEY, PARAMS_REL),
    (STRATEGY_KEY, STRATEGY_REL),
)
_SHA = re.compile(r"[0-9a-f]{64}")


def sha256_text_file(path: Path) -> str:
    """SHA-256 of the file's bytes with CRLF (and lone CR) turned into LF."""
    data = Path(path).read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(data).hexdigest()


def read_freeze_value(freeze: Path, key: str) -> str | None:
    """The value of a `key: value` line of FREEZE.md (backticks and a leading dash tolerated)."""
    if not Path(freeze).is_file():
        return None
    text = Path(freeze).read_text(encoding="utf-8")
    m = re.search(rf"^[ \t]*-?[ \t]*{re.escape(key)}:[ \t]*`?([^`\r\n]*?)`?[ \t]*$", text, re.M)
    return m.group(1) if m else None


def check_freeze(root: Path) -> str | None:
    """None when the freeze is valid; otherwise the reason it is not (a refusal message)."""
    root = Path(root)
    freeze = root / FREEZE_REL
    if not freeze.is_file():
        return f"REFUSED: the 2025 holdout stays unopened until {FREEZE_REL} exists."
    for key, rel in HASHED:
        recorded = read_freeze_value(freeze, key)
        if recorded is None or not _SHA.fullmatch(recorded):
            return f"REFUSED: {FREEZE_REL} does not record a valid {key}."
        path = root / rel
        if not path.is_file():
            return f"REFUSED: {rel} is missing, so its hash in {FREEZE_REL} cannot be checked."
        if sha256_text_file(path) != recorded:
            return (
                f"REFUSED: {rel} has changed since {FREEZE_REL} was written "
                f"(recorded {recorded[:12]}, now {sha256_text_file(path)[:12]}). "
                "The frozen files are not edited after the freeze."
            )
    return None


def git_head(root: Path) -> str | None:
    """The full hash of the repository's HEAD, or None when git or the repository is unavailable."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True
        )
    except FileNotFoundError:
        return None
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def check_head(root: Path) -> str | None:
    """None when git HEAD is the commit FREEZE.md records; otherwise a refusal message."""
    recorded = read_freeze_value(Path(root) / FREEZE_REL, "commit")
    head = git_head(Path(root))
    if recorded is None or not recorded:
        return f"REFUSED: {FREEZE_REL} does not record a commit."
    if head is None:
        return (
            "REFUSED: git HEAD cannot be read, so it cannot be checked against the frozen commit."
        )
    if not (head.startswith(recorded) or recorded.startswith(head)):
        return (
            f"REFUSED: git HEAD is {head[:12]}, not the commit {recorded[:12]} recorded in {FREEZE_REL}. "
            "Check out the frozen commit to run the holdout."
        )
    return None

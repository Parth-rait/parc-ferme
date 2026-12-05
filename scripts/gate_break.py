"""`make gate-break`: plant a known regression in a TEMPORARY COPY of the repository and require the
leak tests to catch it (PLAN_TRACK_A.md A7, D55).

    python scripts/gate_break.py [--root R] [--skip-control] [--full] [--keep]

What it does, in order:

1. Copies the paths named in `config/gate.yaml` (`gate_break.copy`) into a new directory under the
   system temp folder. The working tree is only ever read; nothing in it is edited.
2. Control: runs the gate's leak metric on the unbroken copy. It must be met; if it is not, the break
   proves nothing and the run stops with exit 3.
3. Plants the regression (`gate_break.plants`: removes the cut filter in `RaceStore`). Every `find`
   must occur exactly once, or the run stops with exit 3.
4. Checks that `parc` is imported from the copy, never from the working tree, then runs the leak
   metric again. It must be MISSED.
5. Writes `reports/gate_break.json` in the working tree (generated output, gitignored) and deletes
   the copy.

Exit codes (so `! make gate-break` in CI cannot be fooled by a broken setup):
    1  the leak tests failed on the broken copy and passed on the unbroken one: the gate works
    0  the broken copy passed the leak tests: the gate does NOT catch the regression
    3  the run could not be set up or checked (copy, control, plant, import path)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT / "scripts"))
import evaluate  # noqa: E402

IGNORE = shutil.ignore_patterns(
    "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache", "node_modules"
)


class SetupError(Exception):
    pass


def make_copy(root: Path, names: list[str]) -> Path:
    dest = Path(tempfile.mkdtemp(prefix="parc_gate_break_")).resolve()
    if dest == root or root in dest.parents:
        shutil.rmtree(dest, ignore_errors=True)
        raise SetupError(f"the temporary copy {dest} is inside the working tree; refusing")
    for name in names:
        src = root / name
        if not src.exists():
            continue
        if src.is_dir():
            shutil.copytree(src, dest / name, ignore=IGNORE)
        else:
            shutil.copy2(src, dest / name)
    return dest


def plant(copy: Path, rel_file: str, plants: list[dict]) -> None:
    path = copy / rel_file
    if not path.is_file():
        raise SetupError(f"{rel_file} is not in the copy")
    # bytes in and out keep the file's own line endings; the finds are single lines
    text = path.read_bytes().decode("utf-8")
    for p in plants:
        n = text.count(p["find"])
        if n != 1:
            raise SetupError(
                f"the text to break, {p['find']!r}, occurs {n} times in {rel_file}; it must occur once"
            )
        text = text.replace(p["find"], p["replace"])
    path.write_bytes(text.encode("utf-8"))


def check_import_location(copy: Path) -> None:
    """`parc` must resolve inside the copy: with an editable install the working tree would otherwise
    be what the tests read, and the 'break' would test nothing."""
    code = "import parc, pathlib; print(pathlib.Path(parc.__file__).resolve())"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=copy,
        env=evaluate.run_env(copy),
        capture_output=True,
        text=True,
    )
    where = Path(proc.stdout.strip() or "/nonexistent")
    if proc.returncode != 0 or copy not in where.parents:
        raise SetupError(
            f"parc is imported from {where}, not from the copy {copy}: {proc.stderr.strip()[-300:]}"
        )


def run(
    root: Path, skip_control: bool = False, keep: bool = False, full: bool = False, log=print
) -> int:
    cfg = evaluate.load_gate(root)
    gb = cfg["gate_break"]
    metric = next(m for m in cfg["metrics"] if m["id"] == gb["metric"])
    if not full and gb.get("subset"):
        metric = {**metric, **gb["subset"]}  # same selection expression, fewer files
    copy = None
    try:
        copy = make_copy(root, gb["copy"])
        log(f"gate-break: copy of the repository in {copy} (the working tree is not touched)")
        check_import_location(copy)
        control = None
        if not skip_control:
            control = evaluate.measure_metric(metric, copy)
            log(
                f"gate-break: control (unbroken copy): {control['status']} {control['value']} ({control['detail']})"
            )
            if control["status"] != evaluate.MET:
                raise SetupError(
                    "the leak tests do not pass on the unbroken copy, so a failure would prove nothing"
                )
        plant(copy, gb["file"], gb["plants"])
        broken = evaluate.measure_metric(metric, copy)
        log(f"gate-break: broken copy: {broken['status']} {broken['value']} ({broken['detail']})")
        if broken["status"] == evaluate.UNMEASURED:
            raise SetupError("the leak tests could not be measured on the broken copy")
        caught = broken["status"] == evaluate.MISSED
        doc = {
            "written_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "caught": 1.0 if caught else 0.0,
            "metric": metric["id"],
            "regression": {"file": gb["file"], "plants": gb["plants"]},
            "control": control,
            "broken": broken,
        }
        out = root / "reports" / "gate_break.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        if caught:
            log(
                "gate-break: CAUGHT. The leak tests fail on the planted regression (exit 1 is the success of this target)."
            )
            return 1
        log(
            "gate-break: NOT CAUGHT. The planted regression passed the leak tests: the gate has a hole."
        )
        return 0
    except SetupError as exc:
        log(f"gate-break: SETUP ERROR: {exc}")
        return 3
    except Exception as exc:  # noqa: BLE001  an unexpected crash must never look like a catch (exit 1)
        log(f"gate-break: SETUP ERROR: unexpected {type(exc).__name__}: {exc}")
        return 3
    finally:
        if copy is not None and not keep:
            shutil.rmtree(copy, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument(
        "--skip-control",
        action="store_true",
        help="do not run the leak tests on the unbroken copy first",
    )
    ap.add_argument(
        "--full",
        action="store_true",
        help="run the gate's whole leak_tests selection, not the quick subset",
    )
    ap.add_argument("--keep", action="store_true", help="keep the temporary copy (to look at it)")
    args = ap.parse_args(argv)
    return run(args.root.resolve(), args.skip_control, args.keep, args.full)


if __name__ == "__main__":
    sys.exit(main())

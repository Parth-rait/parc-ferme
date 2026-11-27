"""tests/conftest.py sits at the tests root, so Track B's `pytest tests/lab` imports it too, and the
lab extra has no pandas. It must import with pandas, pyarrow and parc.data unavailable."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
import importlib.util, sys

class Block:
    # find_spec returning None lets later finders run, so raise to make the import fail loudly.
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("pandas", "pyarrow", "synth", "fastf1") or name in (
            "parc.data", "parc.features"
        ) or name.startswith(("parc.data.", "parc.features.")):
            raise ImportError("blocked: " + name)
        return None

sys.meta_path.insert(0, Block())
sys.modules["pandas"] = None  # a plain `import pandas` fails too
spec = importlib.util.spec_from_file_location("conftest_under_test", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert "pandas" not in [k for k, v in sys.modules.items() if v is not None]
assert "synth" not in sys.modules
print("ok")
"""


def test_conftest_imports_without_pandas_or_parc_data():
    out = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(ROOT / "tests" / "conftest.py")],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_the_tests_folder_is_last_on_the_path_and_shadows_nothing():
    """`import synth` needs tests/ on sys.path; at the front it would let tests/core, data, lab,
    runs and world hide any module of those names, in every test of either track."""
    import importlib.machinery

    tests = Path(__file__).resolve().parent
    entries = [Path(p).resolve() for p in sys.path if p]
    assert tests in entries, "the conftest puts tests/ on sys.path for `import synth`"
    site = [i for i, p in enumerate(entries) if p.name == "site-packages"]
    assert site and entries.index(tests) > max(site), "tests/ is behind the installed libraries"
    others = [p for p in sys.path if p and Path(p).resolve() != tests]
    names = [p.stem for p in tests.iterdir() if p.suffix == ".py" or (p / "__init__.py").exists()]
    assert {"synth", "core", "data", "lab", "runs", "world"} <= set(names)
    for name in names:
        elsewhere = importlib.machinery.PathFinder.find_spec(name, others)
        resolved = importlib.machinery.PathFinder.find_spec(name, sys.path)
        if elsewhere is not None:  # a module of that name exists outside tests/: it must win
            assert resolved.origin == elsewhere.origin, f"tests/ shadows {name!r}"
    assert importlib.machinery.PathFinder.find_spec("synth", others) is None  # only tests/ has it

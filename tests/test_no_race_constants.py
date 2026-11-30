"""Generality check (PLAN_TRACK_A.md A1, `test_no_race_constant_in_code`).

Nothing in Track A's code may hard-code a fact about one race, circuit or driver. Those facts live
in config (`config/races`, `config/circuit_aliases.yaml`, `config/circuits.yaml`) and in the data.
The scan reads the source of Track A's packages with `ast`, so a docstring or a comment that names
Monza is fine and a literal or an identifier that does is not.

Scanned: Track A's packages under src/parc, those that exist. Never `lab`, `runs`, `world` or
`bridge`, which are Track B's.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "parc"

# Track A's packages and modules, as PLAN_TRACK_A.md names them. A missing one is skipped.
TRACK_A = ("core", "data", "features.py", "strategy", "rules", "mcp", "agent", "api", "publication")

# Exactly-three-capital-letter string literals that are not driver codes. Each is a FastF1 column,
# flag or compound name, not a driver. Anything else of that shape is reported as a possible driver
# code. A new entry needs a reason here.
NOT_DRIVER_CODES = {
    "RPM": "FastF1 car-data column name",
    "DRS": "FastF1 car-data column name",
    "RED": "red flag value in race control and track status handling",
    "WET": "wet tyre compound name",
    "VSC": "virtual safety car status token in race status handling",
}

EXTRA_NUMBERS = {"5793", "20.5"}  # Monza's length and the lap-time constant the plan names


@dataclass(frozen=True)
class Tokens:
    names: frozenset[str]  # case-insensitive, matched on word boundaries
    numbers: frozenset[str]  # matched exactly in numeric literals and on boundaries in strings


@dataclass(frozen=True)
class Hit:
    file: str
    line: int
    kind: str
    text: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line} [{self.kind}] {self.text}"


# ---- tokens from config ---------------------------------------------------------------------


def _num(value) -> str:
    f = float(value)
    return str(int(f)) if f == int(f) else str(f)


def tokens_from_config(root: Path = ROOT) -> Tokens:
    """Race ids, circuit keys, event names, venue names, circuit names, lengths, sector bounds and
    zone names from config, plus the numbers the plan names."""
    names: set[str] = set()
    numbers: set[str] = set(EXTRA_NUMBERS)
    for path in sorted((root / "config" / "races").glob("*.yaml")):
        for race in yaml.safe_load(path.read_text(encoding="utf-8")).get("races", []):
            for key in ("race_id", "circuit_key", "event_name"):
                if race.get(key):
                    names.add(str(race[key]))
    aliases = root / "config" / "circuit_aliases.yaml"
    if aliases.is_file():
        locations = (yaml.safe_load(aliases.read_text(encoding="utf-8")) or {}).get("locations", {})
        for location, key in locations.items():
            names.update({str(location), str(key)})
    circuits = root / "config" / "circuits.yaml"
    if circuits.is_file():
        data = yaml.safe_load(circuits.read_text(encoding="utf-8")) or {}
        for key, entry in (data.get("circuits") or {}).items():
            names.add(str(key))
            if entry.get("name"):
                names.add(str(entry["name"]))
            for layout in entry.get("layouts") or []:
                if layout.get("official_length_m") is not None:
                    numbers.add(_num(layout["official_length_m"]))
                for bound in layout.get("sector_bounds_m") or []:
                    numbers.add(_num(bound))
                for zone in layout.get("zones") or []:
                    if isinstance(zone, dict) and zone.get("name"):
                        names.add(str(zone["name"]))
    return Tokens(frozenset(names), frozenset(numbers))


def race_distances(root: Path = ROOT) -> set[int]:
    """Race distances (laps) of the races built on disk, from data/clean/*/manifest.json."""
    out: set[int] = set()
    for manifest in (root / "data" / "clean").glob("*/manifest.json"):
        total = json.loads(manifest.read_text(encoding="utf-8")).get("total_laps")
        if isinstance(total, int) and not isinstance(total, bool):
            out.add(total)
    return out


# ---- the scanner ----------------------------------------------------------------------------


def _name_regex(names) -> re.Pattern | None:
    # Underscore counts as a boundary here, so `monza` matches in `2024_monza` and in `monza_cfg`.
    parts = sorted((re.escape(n) for n in names), key=len, reverse=True)
    if not parts:
        return None
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(parts) + r")(?![A-Za-z0-9])", re.I)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def _identifiers(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        return [node.attr]
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [node.name]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, ast.keyword) and node.arg:
        return [node.arg]
    return []


def scan_source(
    text: str, filename: str, tokens: Tokens, distances: set[int] | frozenset[int] = frozenset()
) -> list[Hit]:
    """Race, circuit, driver and distance constants in one module's code. Docstrings and comments
    are not code and are not read."""
    tree = ast.parse(text, filename=filename)
    docs = _docstring_nodes(tree)
    name_re = _name_regex(tokens.names)
    num_re = _name_regex(tokens.numbers)
    hits: list[Hit] = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        for ident in _identifiers(node):
            if name_re and name_re.search(ident):
                hits.append(Hit(filename, line, "name in identifier", ident))
        if not isinstance(node, ast.Constant) or id(node) in docs:
            continue
        v = node.value
        if isinstance(v, str):
            if name_re and name_re.search(v):
                hits.append(Hit(filename, line, "race/circuit name", repr(v)))
            elif num_re and num_re.search(v):
                hits.append(Hit(filename, line, "circuit number in string", repr(v)))
            if re.fullmatch(r"[A-Z]{3}", v) and v not in NOT_DRIVER_CODES:
                hits.append(Hit(filename, line, "possible driver code", repr(v)))
        elif isinstance(v, bool):
            continue
        elif isinstance(v, int | float):
            if _num(v) in tokens.numbers:
                hits.append(Hit(filename, line, "circuit length or constant", repr(v)))
            elif isinstance(v, int) and v in distances:
                hits.append(Hit(filename, line, "race distance (laps)", repr(v)))
    return hits


def track_a_files(src: Path = SRC) -> list[Path]:
    files: list[Path] = []
    for name in TRACK_A:
        p = src / name
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files.extend(sorted(p.rglob("*.py")))
    return files


def grep_src(
    tokens: Tokens, distances: set[int] | frozenset[int] = frozenset(), src: Path = SRC
) -> list[Hit]:
    hits: list[Hit] = []
    for f in track_a_files(src):
        name = f.relative_to(src.parent.parent).as_posix()
        hits.extend(scan_source(f.read_text(encoding="utf-8"), name, tokens, distances))
    return hits


# ---- tests ----------------------------------------------------------------------------------


def test_the_scan_covers_track_a_and_never_track_b():
    files = {p.relative_to(SRC).parts[0] for p in track_a_files()}
    assert {"core", "data", "features.py"} <= files
    assert files.isdisjoint({"lab", "runs", "world", "bridge"})


def test_tokens_come_from_the_config():
    t = tokens_from_config()
    assert {"2024_monza", "monza", "Monza", "Bahrain Grand Prix"} <= t.names
    assert {"5793", "20.5", "5412"} <= t.numbers
    assert len(t.names) > 100


def test_no_race_constant_in_code():
    """No race id, circuit, venue, event name, circuit length or driver code in Track A's code."""
    hits = grep_src(tokens_from_config())
    assert hits == [], "race constants in src/:\n" + "\n".join(map(str, hits))


def test_no_race_distance_in_code():
    """No integer literal equal to a race distance of the races built on disk."""
    distances = race_distances()
    if not distances:
        pytest.skip("no clean races in data/clean: race distances are unknown here")
    hits = grep_src(Tokens(frozenset(), frozenset()), distances)
    assert hits == [], "race distances (laps) as literals in src/:\n" + "\n".join(map(str, hits))


# ---- self-test: the scanner sees what it is meant to see ---------------------------------------


PLANTED = '''"""Monza 5793 VER 53 in a docstring is not code."""
# Monza 5793 VER 53: a comment is not code either.


def fine(x: int = 7) -> str:
    """Also Monza, VER, 53."""
    return "RPM"


def bad_circuit():
    return "monza"


def bad_id():
    return "2024_monza"


def bad_event():
    return "Bahrain Grand Prix"


def bad_length():
    return 5793.0


def bad_lap_time():
    return 20.5


def bad_driver():
    return "VER"


def bad_laps():
    return 53


def bad_identifier():
    monza_cfg = 1
    return monza_cfg
'''


def test_the_scanner_catches_a_planted_constant(tmp_path):
    mod = tmp_path / "planted.py"
    mod.write_text(PLANTED, encoding="utf-8")
    hits = scan_source(mod.read_text(encoding="utf-8"), "planted.py", tokens_from_config(), {53})
    found = {(h.kind, h.text) for h in hits}
    assert ("race/circuit name", "'monza'") in found
    assert ("race/circuit name", "'2024_monza'") in found
    assert ("race/circuit name", "'Bahrain Grand Prix'") in found
    assert ("circuit length or constant", "5793.0") in found
    assert ("circuit length or constant", "20.5") in found
    assert ("possible driver code", "'VER'") in found
    assert ("race distance (laps)", "53") in found
    assert any(h.kind == "name in identifier" and h.text == "monza_cfg" for h in hits)
    # the docstrings, the comment, the allow-listed "RPM" and the harmless 7 are not hits
    assert all(h.line > 10 for h in hits)
    assert len(hits) == 9  # bad_identifier is hit twice: the assignment and the use


def test_a_clean_module_has_no_hits():
    clean = "def f(laps):\n    '''Monza, 5793, VER and 53 in prose.'''\n    return len(laps) + 7\n"
    assert scan_source(clean, "clean.py", tokens_from_config(), {53}) == []


def test_the_scan_reaches_a_package_added_later(tmp_path):
    src = tmp_path / "src" / "parc"
    (src / "strategy").mkdir(parents=True)
    (src / "strategy" / "plan.py").write_text('CIRCUIT = "spa"\n', encoding="utf-8")
    (src / "lab").mkdir()
    (src / "lab" / "x.py").write_text('CIRCUIT = "spa"\n', encoding="utf-8")  # Track B: ignored
    hits = grep_src(tokens_from_config(), src=src)
    assert [h.file for h in hits] == ["src/parc/strategy/plan.py"]

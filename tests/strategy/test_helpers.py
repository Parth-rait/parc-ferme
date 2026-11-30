"""The strategy test helpers work on their own, before any strategy code exists."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from parc.core import Figure

from .helpers import calls_outside, figures_in, importers_of, load_expectation


def fig(v: float) -> Figure:
    return Figure(value=v, unit="pts", evidence="MODELLED", source="t", caveat="c", mode="ex_ante")


class Inner(BaseModel):
    a: Figure
    b: list[Figure]


class Outer(BaseModel):
    inner: Inner
    by_pos: dict[int, Figure]
    pair: tuple[Figure, Figure]
    flag: bool = True
    note: str | None = None
    maybe: Figure | None = None


def test_figures_in_walks_models_dicts_lists_and_tuples():
    o = Outer(
        inner=Inner(a=fig(1), b=[fig(2), fig(3)]),
        by_pos={1: fig(4), 2: fig(5)},
        pair=(fig(6), fig(7)),
    )
    assert sorted(f.value for f in figures_in(o)) == [1, 2, 3, 4, 5, 6, 7]
    assert figures_in(None) == [] and figures_in(3.5) == [] and figures_in("x") == []


PKG = {
    "parc/__init__.py": "",
    "parc/strategy/__init__.py": "",
    "parc/strategy/expost.py": "def actual_strategy(x):\n    return x\n\nactual_strategy(1)\n",
    "parc/strategy/baseline.py": "from . import expost\n",
    "parc/strategy/points.py": "from parc.strategy.expost import actual_strategy\n",
    "parc/agent.py": "import parc.strategy.expost as e\n\ndef f():\n    return e.actual_strategy(1)\n",
    "parc/other.py": "from parc.strategy import points\nfrom .strategy.baseline import x\n",
    "parc/strategy/sub.py": "from .expost import actual_strategy as a\n",
}


@pytest.fixture
def planted(tmp_path):
    for rel, text in PKG.items():
        path = tmp_path / "src" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path / "src" / "parc"


def test_importers_of_sees_every_import_form(planted):
    got = importers_of("parc.strategy.expost", src=planted)
    assert got == {
        "parc.strategy.baseline",
        "parc.strategy.points",
        "parc.agent",
        "parc.strategy.sub",
    }
    assert importers_of("parc.strategy.baseline", src=planted) == {"parc.other"}


def test_calls_outside_ignores_definitions_and_the_allowed_file(planted):
    hits = calls_outside("actual_strategy", "expost.py", src=planted)
    assert len(hits) == 1 and hits[0].endswith("agent.py:4")
    assert calls_outside("actual_strategy", "agent.py", src=planted)  # expost.py itself calls it


def test_load_expectation_skips_an_unfilled_case(tmp_path):
    path = tmp_path / "e.yaml"
    path.write_text("cases:\n  x: {direction: null}\n", encoding="utf-8")
    with pytest.raises(pytest.skip.Exception, match="not written yet"):
        load_expectation("x", path)
    with pytest.raises(KeyError):
        load_expectation("missing", path)


def test_expectation_checks_direction_only(tmp_path):
    from types import SimpleNamespace

    path = tmp_path / "e.yaml"
    path.write_text(
        "cases:\n  a: {direction: alt_better}\n  b: {direction: too_close}\n  c: {direction: up}\n",
        encoding="utf-8",
    )

    def res(delta, distinguishable):
        return SimpleNamespace(
            status="ok", distinguishable=distinguishable, delta_pts=SimpleNamespace(value=delta)
        )

    a, b = load_expectation("a", path), load_expectation("b", path)
    assert a.check(res(0.4, True)) and not a.check(res(-0.4, True)) and not a.check(res(0.4, False))
    assert b.check(res(0.4, False)) and not b.check(res(0.4, True))
    with pytest.raises(ValueError, match="not one of"):
        load_expectation("c", path)

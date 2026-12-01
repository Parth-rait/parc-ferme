"""Tests of `parc.strategy.expost`, the one reader of real strategies and real safety-car windows
(CLAUDE.md invariant 4, D49).

The fixture race comes from tests/synth.py, which never imports parc.data.clean or the module
checked here. Expected strategies are derived from the generator's inputs (the in-laps passed as
`stops`, the stint plan written out below, the retirement lap), not from the clean tables.
`actual_action_at` is shown on the dashboard before the flag, so it is checked against a copy of
the race with every row after the view cut scrambled (synth.scramble_after).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd
import pytest

import synth
from parc.core import Cut
from parc.data.store import RaceStore
from parc.strategy.expost import (
    UNKNOWN_COMPOUND,
    ActionNotKnown,
    ExPostInputs,
    UnknownDriver,
    actual_action_at,
    actual_rival_strategies,
    actual_sc_windows,
    actual_strategy,
    ex_post_inputs,
    realised_final_positions,
)
from parc.strategy.protocol import Action, FutureOrPastLap

SRC = Path(__file__).resolve().parents[2] / "src" / "parc"

N_LAPS = 16
RETIRED = "D06"
RETIRED_AFTER = 8  # the retired car's last completed lap
STOPS = {
    "D01": [15],  # a stop in the last lap window (its out-lap is the final lap)
    "D02": [5],
    "D03": [7, 15],  # two stops, the second in the last lap window
    "D04": [],  # no stop
    "D05": [4, 9],
    RETIRED: [5, 10],  # the stop planned at lap 10 never happens: the car retires after lap 8
}
SC_LAPS = (8, 9)
VSC_LAPS = (12,)
# The stint plan of tests/synth.py (`_stint_compound`), written out: even car index (D01, D03,
# D05) runs MEDIUM, HARD, MEDIUM; odd (D02, D04, D06) runs SOFT, HARD, MEDIUM.
PLAN = {0: ("MEDIUM", "HARD", "MEDIUM"), 1: ("SOFT", "HARD", "MEDIUM")}


def _index(driver: str) -> int:
    return int(driver[1:]) - 1


def _compound_for_stint(driver: str, stint: int) -> str:
    return PLAN[_index(driver) % 2][min(stint - 1, 2)]


def _stops_made(driver: str) -> list[int]:
    """In-laps from the generator's input: a car stops only on a lap it completes and leaves."""
    last = RETIRED_AFTER if driver == RETIRED else N_LAPS
    return [lap for lap in STOPS[driver] if lap < last]


@pytest.fixture(scope="module")
def race(tmp_path_factory):
    root = tmp_path_factory.mktemp("expost") / "2024_fixture"
    return synth.synthetic_race(
        root,
        laps_scheduled=N_LAPS,
        n_teams=3,
        drivers_per_team=2,
        telemetry=False,
        stops=STOPS,
        retirements={RETIRED: RETIRED_AFTER},
        sc_laps=SC_LAPS,
        vsc_laps=VSC_LAPS,
    )


@pytest.fixture(scope="module")
def store(race):
    return RaceStore(race.root)


def _leader_finish_s(race) -> float:
    return race.leader_lap_end_s(race.total_laps)


def _expected_strategy(race, driver: str) -> Action:
    """From the generator's inputs. The compound after stop i is stint i + 2 of the plan. At the
    final cut (the leader's finish, D59) a rival's final lap is not shown, so a stop whose out-lap
    ends after the leader's finish has an unknown compound."""
    laps = _stops_made(driver)
    finish = _leader_finish_s(race)
    compounds = []
    for i, lap in enumerate(laps):
        out = race.laps[(race.laps.driver == driver) & (race.laps.lap == lap + 1)]
        shown = float(out.lap_end_s.iloc[0]) <= finish
        compounds.append(_compound_for_stint(driver, i + 2) if shown else UNKNOWN_COMPOUND)
    return Action(pit_laps=laps, compounds=compounds)


# ---- the stint plan written above is the generator's ----------------------------------------


def test_the_written_plan_is_the_generators(race):
    for d in race.drivers:
        rows = race.laps[race.laps.driver == d]
        for _, r in rows.iterrows():
            assert r.compound == _compound_for_stint(d, int(r.stint)), (d, int(r.lap))


# ---- actual_strategy ------------------------------------------------------------------------


def test_actual_strategy_equals_the_generators_stops(race, store):
    for d in race.drivers:
        assert actual_strategy(store, d) == _expected_strategy(race, d), d


def test_the_fixture_covers_the_hard_cases(race):
    """Guards the fixture itself: at least one last-lap-window stop with a hidden out-lap, one
    shown, a two-stop car, a car with no stop and a retired car with a planned stop it never made."""
    hidden = [d for d in race.drivers if UNKNOWN_COMPOUND in _expected_strategy(race, d).compounds]
    assert hidden, "no stop in the last lap window has its out-lap hidden at the final cut"
    assert len(_stops_made("D03")) == 2 and _stops_made("D04") == []
    assert _stops_made(RETIRED) == [5] and STOPS[RETIRED] == [5, 10]


def test_retired_driver_keeps_the_stops_made_before_retiring(store):
    assert actual_strategy(store, RETIRED) == Action(pit_laps=[5], compounds=["HARD"])


def test_a_car_that_retires_in_the_pits_made_no_tyre_stop(race, tmp_path):
    """A pit entry on the car's last lap, with no lap after it in results, is not a tyre stop in
    hindsight (at that lap's end it looked like one; that is the view cut's business)."""

    def into_the_pits(laps: pd.DataFrame) -> pd.DataFrame:
        m = (laps.driver == RETIRED) & (laps.lap == RETIRED_AFTER)
        return laps.assign(pit_in=laps.pit_in | m)

    s = RaceStore(_copy_with_laps(race, tmp_path / "pits", into_the_pits))
    assert actual_strategy(s, RETIRED) == Action(pit_laps=[5], compounds=["HARD"])
    with pytest.raises(ActionNotKnown, match=RETIRED):
        actual_action_at(s, RETIRED, decision_lap=RETIRED_AFTER, view_lap=N_LAPS - 1)


def test_rival_strategies_are_each_drivers_strategy(race, store):
    rivals = [d for d in race.drivers if d != "D02"]
    got = actual_rival_strategies(store, rivals)
    assert list(got) == rivals
    assert got == {d: actual_strategy(store, d) for d in rivals}


def test_unknown_driver_is_named(store):
    with pytest.raises(UnknownDriver, match="ZZZ"):
        actual_strategy(store, "ZZZ")
    with pytest.raises(UnknownDriver, match="ZZZ"):
        actual_rival_strategies(store, ["D01", "ZZZ"])
    with pytest.raises(UnknownDriver, match="ZZZ"):
        actual_action_at(store, "ZZZ", decision_lap=3, view_lap=10)
    assert issubclass(UnknownDriver, ValueError)


def test_lapped_car_keeps_its_own_lap_numbers(race, tmp_path):
    """A car a lap down: its rows stop one lap short and end later. Its in-laps are its own laps."""
    root = _copy_with_laps(race, tmp_path / "lapped", _lap_down("D05"))
    s = RaceStore(root)
    assert actual_strategy(s, "D05") == Action(pit_laps=[4, 9], compounds=["HARD", "MEDIUM"])


def test_repaired_stint_numbers_do_not_change_the_stops(race, tmp_path):
    """FastF1 repairs stint counters; stops are pit entries, and the compound is the out-lap's."""

    def renumber(laps: pd.DataFrame) -> pd.DataFrame:
        m = laps.driver == "D03"
        return laps.assign(stint=laps.stint.where(~m, 1))  # counter lost: one stint all race

    root = _copy_with_laps(race, tmp_path / "repaired", renumber)
    s = RaceStore(root)
    assert actual_strategy(s, "D03") == _expected_strategy(race, "D03")


def test_missing_out_lap_compound_comes_from_the_rest_of_the_stint(race, tmp_path):
    def blank(laps: pd.DataFrame) -> pd.DataFrame:
        m = (laps.driver == "D05") & (laps.lap == 5)  # out-lap of the lap-4 stop
        out = laps.copy()
        out.loc[m, "compound"] = None
        return out

    s = RaceStore(_copy_with_laps(race, tmp_path / "blank", blank))
    assert actual_strategy(s, "D05") == Action(pit_laps=[4, 9], compounds=["HARD", "MEDIUM"])


# ---- actual_sc_windows ----------------------------------------------------------------------


def test_sc_windows_are_the_generators(store):
    assert actual_sc_windows(store) == [(8, 9, "SC"), (12, 12, "VSC")]


def test_no_neutralisation_gives_no_window(tmp_path):
    r = synth.synthetic_race(
        tmp_path / "2024_fixture", laps_scheduled=12, n_teams=2, telemetry=False, sc_laps=()
    )
    assert actual_sc_windows(RaceStore(r.root)) == []


# ---- realised_final_positions ---------------------------------------------------------------


def test_final_positions_follow_laps_then_finish_time(race, store):
    last = race.laps.sort_values("lap").groupby("driver").tail(1)
    order = last.sort_values(["lap", "lap_end_s"], ascending=[False, True]).driver.tolist()
    assert realised_final_positions(store) == {d: i for i, d in enumerate(order, start=1)}


# ---- actual_action_at -----------------------------------------------------------------------


def test_action_at_returns_the_stop_at_the_decision_lap(store):
    assert actual_action_at(store, "D02", decision_lap=5, view_lap=10) == Action(
        pit_laps=[5], compounds=["HARD"]
    )
    assert actual_action_at(store, "D05", decision_lap=9, view_lap=12) == Action(
        pit_laps=[9], compounds=["MEDIUM"]
    )


def test_action_at_a_lap_without_a_stop_is_empty(store):
    assert actual_action_at(store, "D02", decision_lap=6, view_lap=10) == Action(
        pit_laps=[], compounds=[]
    )
    assert actual_action_at(store, "D04", decision_lap=4, view_lap=10) == Action(
        pit_laps=[], compounds=[]
    )


def test_action_at_never_returns_a_later_stop(store):
    """D05 stops at 4 and 9; judged at lap 4 with the scrubber at 12, only lap 4 is returned."""
    assert actual_action_at(store, "D05", decision_lap=4, view_lap=12) == Action(
        pit_laps=[4], compounds=["HARD"]
    )


def test_decision_after_the_view_lap_is_refused(store):
    with pytest.raises(FutureOrPastLap):
        actual_action_at(store, "D02", decision_lap=6, view_lap=5)
    with pytest.raises(FutureOrPastLap):
        actual_action_at(store, "D02", decision_lap=0, view_lap=5)


def test_action_at_is_identical_when_the_future_is_scrambled(race, store, tmp_path):
    """Every driver, every decision lap up to each view lap before the flag: the answer (or the
    refusal) is the same when every row after the view cut is scrambled."""
    for view_lap in (5, 9, 12, N_LAPS - 1):
        scrambled = RaceStore(
            synth.scramble_after(race.root, view_lap, tmp_path / f"s{view_lap}", seed=view_lap)
        )
        for d in race.drivers:
            for decision_lap in range(1, view_lap + 1):
                assert _outcome(store, d, decision_lap, view_lap) == _outcome(
                    scrambled, d, decision_lap, view_lap
                ), (d, decision_lap, view_lap)


def test_the_scramble_changes_what_a_later_view_would_see(race, store, tmp_path):
    """The leak test above has teeth: the scrambled copy does differ after the cut."""
    scrambled = RaceStore(synth.scramble_after(race.root, 5, tmp_path / "s", seed=5))
    full = Cut(race_id=race.race_id, lap=race.total_laps)
    assert not store.table("laps", full).equals(scrambled.table("laps", full))


def test_action_at_reads_only_at_the_view_cut(race):
    spy = _SpyStore(race.root)
    actual_action_at(spy, "D02", decision_lap=5, view_lap=10)
    actual_action_at(spy, "D04", decision_lap=4, view_lap=10)
    assert spy.reads and all(cut.lap == 10 for _, cut in spy.reads)
    assert {name for name, _ in spy.reads} == {"laps"}


def test_a_stop_not_yet_ended_at_the_view_cut_is_not_known(race, store):
    """At the leader's lap-N cut a rival's lap N has not ended (D56), so its stop there is not
    known yet; neither is the compound until its out-lap has ended."""

    def leader(lap: int) -> str:
        return race.laps[race.laps.lap == lap].sort_values("lap_end_s").driver.iloc[0]

    assert leader(4) != "D05" and leader(5) != "D05"
    with pytest.raises(ActionNotKnown, match="D05"):
        actual_action_at(store, "D05", decision_lap=4, view_lap=4)
    # the in-lap has ended at cut 5 but the out-lap (lap 5) of a non-leader has not
    with pytest.raises(ActionNotKnown, match="D05"):
        actual_action_at(store, "D05", decision_lap=4, view_lap=5)
    assert actual_action_at(store, "D05", decision_lap=4, view_lap=6).pit_laps == [4]
    assert not issubclass(ActionNotKnown, FutureOrPastLap)


def test_retired_driver_has_no_action_after_retiring(store):
    with pytest.raises(ActionNotKnown, match=RETIRED):
        actual_action_at(store, RETIRED, decision_lap=10, view_lap=14)
    assert actual_action_at(store, RETIRED, decision_lap=5, view_lap=8) == Action(
        pit_laps=[5], compounds=["HARD"]
    )


# ---- ex_post_inputs -------------------------------------------------------------------------


def test_ex_post_inputs_are_refused_before_the_flag(race, store):
    for view_lap in (1, 10, race.total_laps - 1):
        with pytest.raises(FutureOrPastLap):
            ex_post_inputs(store, "D02", ["D01", "D03"], view_lap=view_lap)


def test_ex_post_inputs_at_the_flag_equal_the_readers(race, store):
    rivals = [d for d in race.drivers if d != "D03"]
    got = ex_post_inputs(store, "D03", rivals, view_lap=race.total_laps)
    assert got == ExPostInputs(
        rival_actions=actual_rival_strategies(store, rivals),
        target_action=actual_strategy(store, "D03"),
        sc_windows=actual_sc_windows(store),
        final_positions=realised_final_positions(store),
    )
    assert got.target_action == _expected_strategy(race, "D03")
    with pytest.raises(AttributeError):
        got.sc_windows = []  # frozen


def test_ex_post_inputs_name_an_unknown_driver(race, store):
    with pytest.raises(UnknownDriver, match="ZZZ"):
        ex_post_inputs(store, "ZZZ", ["D01"], view_lap=race.total_laps)


# ---- docstrings and the import boundary ------------------------------------------------------


def test_hindsight_functions_say_so():
    for f in (
        actual_strategy,
        actual_sc_windows,
        actual_rival_strategies,
        realised_final_positions,
        ex_post_inputs,
    ):
        assert "ex_post, hindsight" in (f.__doc__ or ""), f.__name__
    assert "view_lap" in (actual_action_at.__doc__ or "")


def test_only_the_baseline_imports_expost():
    assert _importers_of("parc.strategy.expost") <= {"parc.strategy.baseline"}


@pytest.mark.parametrize("name", ["actual_strategy", "actual_sc_windows"])
def test_real_strategy_readers_are_called_only_in_expost(name):
    assert _calls_outside(name, "parc/strategy/expost.py") == []


def test_expost_imports_only_what_it_may():
    path = SRC / "strategy" / "expost.py"
    names = _imported("parc.strategy.expost", path, ast.parse(path.read_text(encoding="utf-8")))
    parc_names = {n for n in names if n == "parc" or n.startswith("parc.")}
    allowed = ("parc.core", "parc.data.store", "parc.strategy.protocol")
    assert all(any(n == a or n.startswith(a + ".") for a in allowed) for n in parc_names), (
        parc_names
    )


# ---- helpers --------------------------------------------------------------------------------


def _outcome(store, driver, decision_lap, view_lap):
    try:
        return ("ok", actual_action_at(store, driver, decision_lap, view_lap))
    except ActionNotKnown:
        return ("not_known", None)


class _SpyStore(RaceStore):
    def __init__(self, root):
        super().__init__(root)
        self.reads: list[tuple[str, Cut]] = []

    def table(self, name, cut):
        self.reads.append((name, cut))
        return super().table(name, cut)

    def weekend_table(self, name, cut):
        self.reads.append((f"weekend:{name}", cut))
        return super().weekend_table(name, cut)


def _copy_with_laps(race, out: Path, change) -> Path:
    import shutil

    shutil.copytree(race.root, out)
    laps = pd.read_parquet(out / "laps.parquet")
    change(laps).to_parquet(out / "laps.parquet", index=False)
    synth.finalise_manifest(out, race.race_id)
    return out


def _lap_down(driver: str):
    def change(laps: pd.DataFrame) -> pd.DataFrame:
        last = int(laps.lap.max())
        keep = ~((laps.driver == driver) & (laps.lap == last))
        out = laps[keep].copy()
        late = (out.driver == driver) & (out.lap >= 10)
        out.loc[late, "lap_end_s"] = out.loc[late, "lap_end_s"] + 60.0
        return out.reset_index(drop=True)

    return change


def _modules() -> list[tuple[str, Path]]:
    out = []
    for path in sorted(SRC.rglob("*.py")):
        parts = list(path.relative_to(SRC.parent).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        out.append((".".join(parts), path))
    return out


def _imported(module: str, path: Path, tree: ast.AST) -> set[str]:
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                parts = parts[: len(parts) - (node.level - 1)]
                base = ".".join(parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            names.add(base)
            names.update(f"{base}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__":
            names.update(a.value for a in node.args if isinstance(a, ast.Constant))
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "import_module":
            names.update(a.value for a in node.args if isinstance(a, ast.Constant))
    return names


def _importers_of(module: str) -> set[str]:
    found = set()
    for name, path in _modules():
        if name == module:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any(n == module or n.startswith(module + ".") for n in _imported(name, path, tree)):
            found.add(name)
    return found


def _calls_outside(func: str, allowed: str) -> list[str]:
    hits = []
    for _, path in _modules():
        if path.as_posix().endswith(allowed):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                f = node.func
                name = getattr(f, "id", None) or getattr(f, "attr", None)
                if name == func:
                    hits.append(f"{path.as_posix()}:{node.lineno}")
            elif isinstance(node, ast.Name | ast.Attribute):
                # a reference passed around (`f = actual_strategy`) is a call in waiting
                name = getattr(node, "id", None) or getattr(node, "attr", None)
                if name == func and not path.as_posix().endswith(allowed):
                    hits.append(f"{path.as_posix()}:{node.lineno} (reference)")
    return sorted(set(hits))

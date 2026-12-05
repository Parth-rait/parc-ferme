"""The five tools' bodies as plain functions over a `Service` (A4; split out for A5).

`parc.mcp.server` wraps each one as an MCP tool and `parc.api` calls them directly, so both
surfaces share one set of argument checks and the same `ToolError` refusals. Each returns the
payload dict a tool result carries and raises `parc.mcp.errors.ToolError` (or the errors
`to_tool_error` maps). Parameter names are the tools' argument names. The simulator and the views
produce every number; these functions check arguments and pass the answer through (invariant 1).
"""

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any, Protocol

from parc.core import Cut, RefusalCode, find_unsourced_numbers
from parc.mcp.errors import invalid, refused, unavailable
from parc.rules.answer import answer_rules
from parc.rules.index import retrieve

if TYPE_CHECKING:
    from parc.mcp.server import Service

MAX_N_RUNS = 2000  # PLAN_TRACK_A.md A4: the most Monte Carlo runs a what-if may ask for
MIN_SELECTIONS, MAX_SELECTIONS = 2, 4
# ASSUMED: the longest rules query (get_rules) and /api/ask question, in characters. Generous
# beside the agent's own cap (max_question_chars in config/models.yaml); it bounds what a direct
# caller can send to the index and the model (red team rt70). Over it: INVALID_ARGUMENT.
MAX_QUERY_CHARS = 2000
_EVENT = re.compile(r"(\d{4})_[a-z0-9_]+")


class SelectionLike(Protocol):
    """One lap of one driver: `server.Selection` or any object with these two fields."""

    driver: str
    lap: int


def get_race_state(service: "Service", race_id: str, cut_lap: int) -> dict[str, Any]:
    store = service.store(race_id)
    service.require_eligible(store)
    if not 0 <= cut_lap <= store.total_laps:
        raise invalid(
            f"cut_lap {cut_lap} is outside the race.",
            f"cut_lap is from 0 to {store.total_laps} for {race_id}.",
        )
    from parc.mcp import views  # written beside this module; read only when a table is needed

    return views.race_state(
        store,
        Cut(race_id=store.race_id, lap=cut_lap),
        weekend_prior_on=service.strategy.weekend_prior != "off",
        long_runs_params=service.strategy.weekend_params.long_runs,
    )


def get_position_samples(service: "Service", race_id: str, cut_lap: int) -> dict[str, Any]:
    """The real position samples of the window ending at the cut (D69). Used by `parc.api`
    (`GET /api/race/positions`) only; it is not one of the five MCP tools. Same checks as
    `get_race_state`."""
    store = service.store(race_id)
    service.require_eligible(store)
    if not 0 <= cut_lap <= store.total_laps:
        raise invalid(
            f"cut_lap {cut_lap} is outside the race.",
            f"cut_lap is from 0 to {store.total_laps} for {race_id}.",
        )
    from parc.mcp import views  # written beside this module; read only when a table is needed

    return views.position_samples(store, Cut(race_id=store.race_id, lap=cut_lap))


def compare_laps(
    service: "Service", race_id: str, selections: Sequence[SelectionLike]
) -> dict[str, Any]:
    store = service.store(race_id)
    service.require_eligible(store)
    if not MIN_SELECTIONS <= len(selections) <= MAX_SELECTIONS:
        raise invalid(
            f"{len(selections)} selections were given.",
            f"Give {MIN_SELECTIONS} to {MAX_SELECTIONS} selections, each a driver and a lap.",
        )
    if any(not s.driver.strip() for s in selections):
        raise invalid("A selection has no driver.", "Give a driver code such as LEC.")
    if any(s.lap < 1 for s in selections):
        raise invalid("A selection's lap is below 1.", "Laps are numbered from 1.")
    if any(s.lap > store.total_laps for s in selections):
        raise refused(
            RefusalCode.FUTURE_LAP_BLOCKED,
            f"A selected lap is after lap {store.total_laps}, the last lap of {race_id}.",
            "Select laps that have been run: 1 to the race's laps.",
        )
    from parc.mcp import views  # written beside this module; read only when a table is needed

    cut_lap = views.compare_cut_lap([s.lap for s in selections], store.total_laps)
    cut = Cut(race_id=store.race_id, lap=cut_lap)
    visible = store.table("laps", cut)
    known = set(visible["driver"])
    unknown = sorted({s.driver for s in selections} - known)
    if unknown:
        raise invalid(
            f"No lap of {', '.join(d[:20] for d in unknown)} is visible at lap {cut_lap}.",
            "Driver codes in this race at that lap: " + ", ".join(sorted(known)) + ".",
        )
    shown = set(zip(visible["driver"], visible["lap"].astype(int), strict=True))
    if any((s.driver, s.lap) not in shown for s in selections):
        raise refused(
            RefusalCode.FUTURE_LAP_BLOCKED,
            f"A selected lap is not visible at the cut, lap {cut_lap}.",
            "The cut is the largest selected lap plus one (at most the last lap), and a lap "
            "is visible once it has ended by the leader's end of the cut lap; select earlier "
            "laps, or a later lap for another driver to raise the cut. At the last lap of "
            "the race only the leader's lap is visible.",
        )
    return views.compare_laps(
        store, [(s.driver, s.lap) for s in selections], quality=service.quality(store)
    )


def _rules_number_guard(index: Any, query: str, season: int, event: str | None):
    """The number guard (invariant 2, D53) for a rules reply: a callable text -> bool, True when
    every number in the reply is in a retrieved passage (or is the season or the event id, which
    are the call's arguments). `answer_rules` runs it before it accepts a citation, and a reply
    that fails counts as an invalid one: one regeneration, then the refusal template. The
    retrieval is repeated lazily (same arguments, so the same passages as the prompt's)."""
    allowed: list[Any] = []

    def guard(reply: str) -> bool:
        if not allowed:
            hits = retrieve(index, query, season, event)
            allowed.append([[v.doc, v.article, v.text] for v in hits])
            allowed.append({"season": season, "event": event})
        return not find_unsourced_numbers(reply, allowed)

    return guard


class _GuardedLLM:
    """Wraps the model so any failure of `complete` is UNAVAILABLE (parc.mcp never imports
    parc.agent, so the model's own exception type is not named here)."""

    def __init__(self, llm: Any):
        self._llm = llm

    def complete(self, prompt: str) -> str:
        try:
            return self._llm.complete(prompt)
        except Exception as exc:  # noqa: BLE001 - any model failure is "the model did not answer"
            raise unavailable(
                "The language model did not answer.", "Try again in a moment."
            ) from exc


def match_event_start(race_date: date, starts: Mapping[str, datetime]) -> str | None:
    """The event id whose recorded race start belongs to `race_date`, or None.

    A race id (`2023_spa`, from the circuit) is not always the event id of the start table
    (`2023_spa_francorchamps`, from FastF1's location), so the two are matched by date: the start
    whose UTC date is `race_date`, else (a race late in the evening local time falls on the next
    UTC date) the one start within a day. Two candidates at the same distance are no match: a date
    is never guessed."""
    for slack in (0, 1):
        near = [
            event
            for event, start in starts.items()
            if abs((start.astimezone(UTC).date() - race_date).days) <= slack
        ]
        if len(near) == 1:
            return near[0]
        if near:
            return None
    return None


def _rules_event(service: "Service", index: Any, season: int, event: str) -> str:
    """The event id the rules index knows for `event` (D71).

    An event in the index's table is used as it is. A configured race (config/races) without its
    own entry, such as 2023_spa, is matched to its event by race date and then answers from the
    season rules in force at that start (the event has no notes of its own). A configured race
    whose start is not recorded is UNAVAILABLE, never given a guessed date. Anything else is left
    for `answer_rules`, which rejects it as an unknown event."""
    if (season, event) in index.event_starts:
        return event
    race_date = service.race_date(event)
    if race_date is None:
        return event
    starts = {e: start for (y, e), start in index.event_starts.items() if y == season}
    matched = match_event_start(race_date, starts)
    if matched is None:
        raise unavailable(
            "The race start date is not recorded.",
            "Ask the person running the server to run scripts/make_race_starts.py, or leave "
            "event out for the end of the season.",
        )
    return matched


def get_rules(
    service: "Service", query: str, season: int, event: str | None = None
) -> dict[str, Any]:
    service.check_season(season)
    if not query.strip():
        raise invalid("The query is empty.", "Ask a question about the regulations.")
    if len(query) > MAX_QUERY_CHARS:
        raise invalid(
            f"The query is {len(query)} characters long.",
            f"Shorten the query to at most {MAX_QUERY_CHARS} characters.",
        )
    if event is not None:
        m = _EVENT.fullmatch(event)
        if not m or int(m[1]) != season:
            raise invalid(
                f"{event[:40]!r} is not an event of season {season}.",
                f"Write an event id such as {season}_<event>, or leave event out for the end of "
                "the season.",
            )
    llm = _GuardedLLM(service.llm())
    index = service.index()
    if event is not None:
        event = _rules_event(service, index, season, event)
    try:
        answer = answer_rules(
            index, query, season, event, llm, guard=_rules_number_guard(index, query, season, event)
        )
    except ValueError as exc:
        raise invalid(
            "The event is unknown for that season.",
            "Event start times are known for the open seasons (2025 only once the freeze is "
            "valid); leave event out for the end of "
            "the season.",
        ) from exc
    return answer.model_dump(mode="json")


def evaluate_decision(
    service: "Service",
    race_id: str,
    driver: str,
    decision_lap: int,
    view_lap: int | None = None,
) -> dict[str, Any]:
    store = service.store(race_id)
    if store.eligibility == "ok":
        if decision_lap == 1 or not 1 <= decision_lap <= store.total_laps:
            if decision_lap == 1:
                what = "A lap-1 stop can't be judged: nothing about the race was known before it."
                fix = "Ask about a stop from lap 2 on."
            else:
                what = f"Lap {decision_lap} is outside the race."
                fix = f"Ask about a stop from lap 2 to lap {store.total_laps}."
            raise invalid(what, fix)
        if view_lap is not None and not decision_lap <= view_lap <= store.total_laps:
            raise invalid(
                f"Lap {view_lap} can't be the lap the stop on lap {decision_lap} is viewed from.",
                f"View it from lap {decision_lap} to lap {store.total_laps}.",
            )
        service.check_driver(store, driver, decision_lap - 1)
    result = service.backend(store).evaluate_decision(race_id, driver, decision_lap, view_lap)
    return result.model_dump(mode="json")


def run_what_if(
    service: "Service",
    race_id: str,
    driver: str,
    cut_lap: int,
    alt_pit_lap: int | None = None,
    alt_compound: str | None = None,
    alt_stops: int | None = None,
    n_runs: int = 500,
) -> dict[str, Any]:
    service.check_n_runs(n_runs)
    store = service.store(race_id)
    service.check_compound(alt_compound)
    if alt_stops is not None and alt_stops < 0:
        raise invalid(
            "alt_stops is negative.", "alt_stops is the number of further stops, 0 or more."
        )
    if store.eligibility == "ok":
        if cut_lap < 1:
            raise invalid(
                f"The race has not started at lap {cut_lap}.",
                "Move the dashboard to lap 1 or later.",
            )
        if cut_lap > store.total_laps - 1:
            raise invalid(
                f"At lap {cut_lap} the race is over: there is nothing left to simulate.",
                f"Move the dashboard to a lap from 1 to {store.total_laps - 1}.",
            )
        if alt_pit_lap is not None and not cut_lap < alt_pit_lap <= store.total_laps:
            raise invalid(
                f"A stop on lap {alt_pit_lap} is not after the lap you are viewing (lap {cut_lap}).",
                f"Ask about a stop from lap {cut_lap + 1} on.",
            )
        service.check_driver(store, driver, cut_lap)
    result = service.backend(store).run_what_if(
        race_id, driver, cut_lap, alt_pit_lap, alt_compound, alt_stops, n_runs
    )
    return result.model_dump(mode="json")

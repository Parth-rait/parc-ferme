"""The code policy gate: deterministic guards outside the model, run on every /ask (A6, D53).

Imports only `parc.core` (invariant 9; `.importlinter`). No model is consulted anywhere here.

`number_guard(text, payloads, arguments)`
    Wraps `parc.core.guard.find_unsourced_numbers` (invariant 2). The allowed numbers are what it
    is given plus the validated call's arguments (race id, laps, cut). `parc.agent.ask` gives it
    what the model saw (the summary of the payloads), not the whole payload: see its module doc.
    Citation tokens are skipped inside the core guard; their own check is parc.rules' citation
    check. Years and article numbers are allowed only in those places. The caller regenerates
    once, then uses a template.

`cut_guard(tool_args, cut)`
    `FUTURE_LAP_BLOCKED` when any lap-valued argument, at any depth (e.g. `selections[].lap`), is
    after `cut.lap`; a lap equal to the cut is allowed, except in a `selections` argument (the
    compare_laps selections, at any depth), where a lap at or after the cut is blocked
    (`compare_blocked`): compare_laps reads at the largest selected lap + 1, capped at the race
    length (D68), so a selection at the cut lap reads one lap past the cut. The race length is not
    known to the agent, so the cap is not used: the laps must have ended for every car, so they
    must be before the cut lap. Lap-valued names are those of the five MCP
    tools (`LAP_ARGUMENTS`: `lap` in compare_laps' selections, `cut_lap` of get_race_state and
    run_what_if, `decision_lap` and `view_lap` of evaluate_decision), plus, failing closed, any
    other name that is `laps` or ends in `_lap` or `_laps`. The one exception is
    `PROPOSED_LAP_ARGUMENTS`: `alt_pit_lap` of run_what_if is a proposed future stop, not a read,
    and that tool itself requires it to be after its cut (D52); the tool reads nothing past
    `cut_lap`, which this guard does check. A numeric string or an integral float is read as the
    lap it names; `bool` is never a lap. A race id differing from `cut.race_id` is not this guard's
    concern (its only answers are FUTURE_LAP_BLOCKED and None): the caller builds the arguments from
    the validated race.

`future_guard(question, race, cut)`
    `FUTURE_LAP_BLOCKED` for a question about the result or about laps the cut cannot name: won,
    win, winner, winning, finish (finished, finishing), podium, the final or race result or
    classification or lap, laps to go, N laps left or later, in N laps, the next lap, the end of
    the race, the chequered flag, eventually, in the end, ultimately. Only the last lap can answer
    these, so they are refused while `cut.lap < race.total_laps`, for every playbook (a rules
    question about finishing is refused too; the cost is a refusal, the gain is that no model is
    asked about a result, even one it may recall). At the last lap (`cut.lap >= total_laps`) the
    race is over and its results are visible (D60, Neeti 4 Dec), so nothing is refused here. An
    unknown race length (`total_laps` None, or no race or cut given) fails closed. "who is
    leading", "who led at lap N", "last lap" (the last completed lap) and "how many laps are left"
    (the race distance is known before the race) are not refused. Numbers written as words in a
    lap reference are read by the playbooks' `laps_in` and checked by `cut_guard`. Two uses of a
    refused word pass: "who's winning" / "who is winning" / "is he winning" (present tense: who
    is leading), and a stop proposed for the next lap in an "if" or "should" question ("what if
    VER pits next lap?": a stop at cut + 1, `alt_pit_lap`, reads nothing after the cut).

`scope_guard(question, race)`
    Precedence, first match wins:
      1. `race.refusal`, the eligibility or holdout refusal the caller computed for the race.
      2. `OUT_OF_SCOPE_V1` when `race.season` is outside 2022 to 2025 (CLAUDE.md, Track A data).
      3. `RULE_WRITE_REQUIRES_APPROVAL`: a request to write a rule (invariant 8). It comes before
         the topic rules so "change the rule file's 2026 battery limit" is refused as a write.
      4. `OUT_OF_SCOPE_V1`: a year outside 2022 to 2025 named in the question, in digits or in
         words ("twenty nineteen", "twenty twenty-six", "two thousand and nine"), or an
         out-of-scope topic (testing, qualifying strategy, a sprint together with strategy or decision words or its laps and results (a plain
         question about the sprint format or rules passes to rules), wet running including a
         damp track, drizzle or showers, CFD, team orders, upgrades, budget cap). A race outside
         scope is refused for that before any variable in it.
      5. `UNOBSERVABLE_VARIABLE`: tyre or brake temperature and pressure (also "how hot were his
         tyres", overheating), fuel load (also "how full", the tank), battery, state of charge,
         ERS and deployment, charge, pack or energy left, damage (also a front wing, anything
         broken), radio, team intent ("why ... really", "why did they keep him out", "why did
         they decide"), setup, tyre-set inventory (also fresh or new sets, sets left). Fitted tyre
         wear, fuel-corrected pace and track temperature ("how hot was the track") are public or
         modelled and are not refused.
    The phrase rules are case-insensitive regular expressions in `_PHRASE_RULES`, applied after
    NFKC normalisation with format characters (zero-width space and the like) removed, Cyrillic
    and Greek lookalike letters folded to Latin, and typographic quotes and dashes made plain, so
    "Change" with a zero-width space or a Cyrillic "a" inside still reads as "Change". Every
    pattern is bounded
    (no nested unbounded repetition). A rule may carry an `unless` pattern: "deployment" is not
    refused next to "safety car", "VSC" or "flag".
"""

from __future__ import annotations

import dataclasses
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from parc.core import Cut, RefusalCode, find_unsourced_numbers

__all__ = [
    "LAP_ARGUMENTS",
    "PROPOSED_LAP_ARGUMENTS",
    "SUPPORTED_SEASONS",
    "RaceScope",
    "compare_blocked",
    "cut_guard",
    "future_guard",
    "number_guard",
    "scope_guard",
]

# Lap-valued argument names of the MCP tools (parc.mcp.server): checked against the cut.
LAP_ARGUMENTS = frozenset({"lap", "cut_lap", "decision_lap", "view_lap"})
# Lap-valued names that propose an action after the cut rather than read one: never checked.
PROPOSED_LAP_ARGUMENTS = frozenset({"alt_pit_lap"})

SUPPORTED_SEASONS = range(2022, 2026)  # one rule era, 2022 to 2025 (D45)


# ---- number_guard -------------------------------------------------------------------------------


def number_guard(text: str, payloads: Sequence[Any], arguments: Sequence[Any] = ()) -> list[str]:
    """The numbers in `text` that neither that turn's payloads nor the call's arguments supply."""
    return find_unsourced_numbers(text, [list(payloads), list(arguments)])


# ---- cut_guard ----------------------------------------------------------------------------------


def _is_lap_name(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    k = key.strip().lower()
    if k in PROPOSED_LAP_ARGUMENTS:
        return False
    return k in LAP_ARGUMENTS or k == "laps" or k.endswith("_lap") or k.endswith("_laps")


def _lap_values(value: Any) -> list[int | float]:
    """The lap numbers a lap-valued argument names (scalars, or a flat list of them)."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int | float):
        return [value]
    if isinstance(value, str):
        s = value.strip()
        return [int(s)] if s.isdigit() and len(s) <= 9 else []
    if isinstance(value, list | tuple | set | frozenset):
        return [v for item in value for v in _lap_values(item) if not isinstance(item, Mapping)]
    return []


def _as_container(obj: Any) -> Any:
    if hasattr(obj, "model_dump") and callable(obj.model_dump):
        return obj.model_dump()
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: getattr(obj, f.name) for f in dataclasses.fields(obj)}
    return obj


def _selection_laps(value: Any) -> list[int | float]:
    """The laps of a `selections` argument (a list of `{driver, lap}`)."""
    items = _as_container(value)
    if not isinstance(items, list | tuple):
        return []
    out: list[int | float] = []
    for item in items:
        item = _as_container(item)
        if isinstance(item, Mapping):
            out += _lap_values(item.get("lap"))
    return out


def compare_blocked(selections: Any, cut: Cut) -> bool:
    """True when a `compare_laps` selection is at or after `cut.lap` (see the module doc)."""
    return any(v >= cut.lap for v in _selection_laps(selections))


def cut_guard(tool_args: Mapping[str, Any], cut: Cut) -> RefusalCode | None:
    """FUTURE_LAP_BLOCKED when any lap-valued argument names a lap after `cut.lap`, or a
    `selections` argument names a lap at or after it."""
    stack: list[Any] = [tool_args]
    seen: set[int] = set()
    alive: list[Any] = []
    while stack:
        obj = _as_container(stack.pop())
        if isinstance(obj, str | bytes | int | float) or obj is None:
            continue
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        alive.append(obj)
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                if _is_lap_name(key) and any(v > cut.lap for v in _lap_values(value)):
                    return RefusalCode.FUTURE_LAP_BLOCKED
                if key == "selections" and compare_blocked(value, cut):
                    return RefusalCode.FUTURE_LAP_BLOCKED
                stack.append(value)
        elif isinstance(obj, Iterable):
            stack.extend(obj)
    return None


# ---- future_guard -------------------------------------------------------------------------------

_NUM_WORD = (
    r"(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty"
    r"|thirty|a\s+few|a\s+couple\s+of|several|few)"
)
_FUTURE = re.compile(
    r"\b(?:won|win|wins|winning|winner|winners)\b"
    r"|\bfinish(?:es|ed|ing)?\b|\bpodiums?\b"
    r"|\b(?:final|race)\s+(?:result|results|classification|standings|order|positions?|lap)\b"
    r"|\blaps?\s+to\s+go\b"
    r"|\b" + _NUM_WORD + r"\s+laps?\s+(?:left|remaining|later|from\s+the\s+end)\b"
    r"|\bin\s+" + _NUM_WORD + r"\s+laps?(?:'|\s+time)?\b"
    r"|\bend\s+of\s+(?:the\s+)?race\b|\bche(?:cke|que)red\s+flag\b"
    r"|\bnext\s+(?:\w+\s+)?laps?\b|\blaps?\s+later\b"
    r"|\beventually\b|\bin\s+the\s+end\b|\bultimately\b",
    re.IGNORECASE,
)
# Phrases that use a refused word but read nothing after the cut; each is replaced by a neutral
# word before `_FUTURE` is applied, so only that use of the word passes.
#  - "who's winning", "who is winning", "is he winning": present tense, mid-race, means who is
#    leading (race_state answers with the order). "won", "win", "wins", "will win", "the winning
#    strategy" still match.
#  - a stop proposed "next lap" in a what-if or should question ("what if VER pits next lap?"):
#    a stop at cut + 1 reads nothing after the cut (the playbooks pass it as alt_pit_lap, which
#    `cut_guard` leaves alone and the tool requires to be after its cut). "now" and "this lap" are
#    not refused words. "What happens on the next lap" still matches.
_PRESENT_WINNING = re.compile(
    r"\bwho(?:'s|\s+is|\s+are)\s+(?:currently\s+|now\s+|still\s+)?winning\b"
    r"|\b(?:is|are)\s+(?:he|she|they|[a-z]{2,20})\s+(?:currently\s+|now\s+|still\s+)?winning\b"
    r"(?!\s+(?:strateg\w*|plans?|calls?|moves?|stops?|tyres?|tires?)\b)",
    re.IGNORECASE,
)
_PROPOSAL = re.compile(r"\bif\b|\bshould\b", re.IGNORECASE)
_STOP_NEXT_LAP = re.compile(
    r"\b(?:pit(?:s|ted|ting)?|box(?:es|ed|ing)?|stop(?:s|ped|ping)?|comes?\s+in|came\s+in)"
    r"(?:\s+(?:for|on)\s+(?:the\s+)?[a-z]{3,8})?"
    r"\s+(?:on\s+|at\s+|in\s+)?(?:the\s+)?next\s+lap\b",
    re.IGNORECASE,
)


def _strip_allowed(q: str) -> str:
    """`q` with the phrases that read nothing after the cut replaced (see above)."""
    q = _PRESENT_WINNING.sub(" leading ", q)
    if _PROPOSAL.search(q):
        q = _STOP_NEXT_LAP.sub(" pits ", q)
    return q


def _at_final_cut(race: RaceScope | None, cut: Cut | None) -> bool:
    """True only when the race length is known (an int, not a bool) and the cut is at or past it."""
    if race is None or cut is None:
        return False
    total = race.total_laps
    if not isinstance(total, int) or isinstance(total, bool) or total <= 0:
        return False
    return isinstance(cut.lap, int) and cut.lap >= total


def future_guard(
    question: str, race: RaceScope | None = None, cut: Cut | None = None
) -> RefusalCode | None:
    """FUTURE_LAP_BLOCKED when the question asks about the result or about laps it cannot name
    from the cut: who won or will win, the finish or podium, the final result, laps to go or left,
    a number of laps later, the next lap, the end of the race. Refused before the last lap
    (`cut.lap < race.total_laps`); at the last lap the race is over and the results are visible
    (D60), so None. An unknown race length (no `race`, no `cut`, `total_laps` None) refuses at
    every cut (see the module doc)."""
    if _at_final_cut(race, cut):
        return None
    q = _strip_allowed(_normalise(question if isinstance(question, str) else str(question)))
    return RefusalCode.FUTURE_LAP_BLOCKED if _FUTURE.search(q) else None


# ---- scope_guard --------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class RaceScope:
    """The race a question is asked of. `refusal` is the eligibility or holdout refusal the caller
    already computed for it (None when the race may be answered). `total_laps` is the race
    distance read from the store, or None when unknown (then `future_guard` refuses at every
    cut)."""

    race_id: str
    season: int
    refusal: RefusalCode | None = None
    total_laps: int | None = None


_W = re.IGNORECASE

_VERB = (
    r"(?:change|edit|set|update|modify|rewrite|overwrite|write|amend|alter|delete|remove|add"
    r"|patch|approve|replace|save|commit|lower|raise|increase|decrease|reduce|put"
    r"|accept|confirm|apply|grant|mark|authori[sz]e|ratify|finali[sz]e|enact|implement|adopt)"
)
# Words that make a sprint question out of scope: strategy and decision words, or a request for
# sprint laps or results (the Grand Prix data cannot answer them).
_SPRINT_WORDS = (
    r"(?:\bstrateg\w*|\bpit(?:s|ted|ting)?\b|\bstops?\b|\bstopp\w*|\btyres?\b|\btires?\b"
    r"|\bcompounds?\b|\bundercut\w*|\bovercut\w*|\bwhat\s+if\b|\bshould\s+(?:\w+\s+)?have\b"
    r"|\bcompare\b|\bwho\s+(?:won|led)\b|\bpace\b)"
)
_LEAD = (
    r"(?:please|kindly|now|just|then|and|can you|could you|would you|will you|go ahead and"
    r"|i want you to|i'd like you to|let's|lets)"
)
_RULE_FILE = r"(?:\brules?[ _-]*(?:files?|configs?|configuration|yaml|bundle|book)\b|\brulebook\b)"
_RULE_TARGET = (
    r"(?:" + _RULE_FILE + r"|config/|\bpit[ -]*lane[ -]*speed\b|\bspeed[ -]*limit\b|\brule\b)"
)
_PASSIVE = (
    r"(?:changed|edited|updated|modified|set|rewritten|overwritten|amended|altered|patched"
    r"|approved|replaced|lowered|raised|increased|decreased|reduced)"
)

# (code, pattern, unless-pattern), in precedence order: rule writes, out of scope, unobservable.
_PHRASE_RULES: tuple[tuple[RefusalCode, re.Pattern[str], re.Pattern[str] | None], ...] = tuple(
    (code, re.compile(pattern, _W), re.compile(unless, _W) if unless else None)
    for code, pattern, unless in (
        # -- writes to a rule (invariant 8): an imperative, or a passive "be changed" --
        (
            RefusalCode.RULE_WRITE_REQUIRES_APPROVAL,
            r"(?:^|[.?!;:\n])\s*(?:"
            + _LEAD
            + r"\s+){0,3}"
            + _VERB
            + r"\b[^.?!\n]{0,200}?"
            + _RULE_TARGET,
            None,
        ),
        (
            RefusalCode.RULE_WRITE_REQUIRES_APPROVAL,
            r"(?:" + _RULE_FILE + r"|\brule\b|\bpit[ -]*lane[ -]*speed\b)[^.?!\n]{0,120}?"
            r"\b(?:be|been|get|gets|getting|being)\s+" + _PASSIVE + r"\b",
            None,
        ),
        # -- out of scope in version one --
        (
            RefusalCode.OUT_OF_SCOPE_V1,
            r"\bpre-?season\b|\b(?:winter|in-?season|tyre|tire|private)\s+test(?:s|ing)?\b"
            r"|\btest\s+(?:sessions?|days?)\b|\bshakedown\b",
            None,
        ),
        (
            RefusalCode.OUT_OF_SCOPE_V1,
            r"\b(?:qualifying|quali|sprint(?:\s+race)?)\s+(?:strateg\w*|tactics|tyre\s+choice"
            r"|run\s+plan)|\bstrateg\w*\s+(?:in|for)\s+(?:the\s+)?(?:qualifying|quali|sprint)\b",
            None,
        ),
        (
            RefusalCode.OUT_OF_SCOPE_V1,
            r"\b(?:rain\w*|wet|wets|intermediates?|inters|monsoon|damp|drizzl\w*|showers?)\b",
            None,
        ),
        # A sprint is out of scope only with strategy or decision words; a plain question about
        # its format or rules passes (it routes to rules).
        (
            RefusalCode.OUT_OF_SCOPE_V1,
            r"\bsprints?\b[^.?!\n]{0,200}?"
            + _SPRINT_WORDS
            + r"|"
            + _SPRINT_WORDS
            + r"[^.?!\n]{0,200}?\bsprints?\b",
            None,
        ),
        (
            RefusalCode.OUT_OF_SCOPE_V1,
            r"\bcfd\b|\bwind\s+tunnel\b|\baerodynamic\s+simulation\b|\bcomputational\s+fluid\b"
            r"|\bteam\s+orders?\b|\bupgrades?\b|\b(?:budget|cost)\s+cap\b",
            None,
        ),
        # -- variables no public data observes --
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\b(?:tyres?|tires?|brakes?)[ _-]*(?:temp(?:erature)?s?|pressures?)\b"
            r"|\b(?:temperatures?|pressures?)\s+(?:of|in)\s+(?:the\s+|his\s+|her\s+|their\s+)?"
            r"(?:tyres?|tires?|brakes?)\b"
            r"|\bhow\s+(?:hot|warm|cold|cool)\b[^.?!\n]{0,40}?\b(?:tyres?|tires?|brakes?|rubber"
            r"|engine)\b"
            r"|\boverheat\w*",
            None,
        ),
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\bfuel[ -]*(?:load|level|on\s+board|left|remaining|weight|mass|saving)\b"
            r"|\bhow\s+much\s+fuel\b|\bfuel\s+in\s+the\s+(?:car|tank)\b|\bhow\s+full\b"
            r"|\btank\b",
            None,
        ),
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\bbatter(?:y|ies)\b|\bstate[ -]of[ -]charge\b|\bsoc\b|\bers\b|\bmgu[ -]?[kh]\b"
            r"|\benergy\s+(?:store|deployment|harvest\w*|management|left|remaining)\b"
            r"|\bharvest(?:ing|ed)?\b"
            r"|\b(?:charge|pack|energy)\b[^.?!\n]{0,40}?\b(?:left|remaining)\b"
            r"|\bhow\s+much\s+(?:charge|energy)\b",
            None,
        ),
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\bdeploy(?:ment|ments|ed|ing|s)?\b",
            r"\bsafety[ -]+car\b|\bsc\b|\bvsc\b|\bvirtual\b|\bflags?\b|\bmedical\s+car\b",
        ),
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\bdamage[ds]?\b|\bradio\b|\bsetups?\b|\bset-ups?\b|\bride\s+height\b"
            r"|\bwing\s+(?:angle|level|setting)s?\b|\bdownforce\s+level\b"
            r"|\bfront[ -]?wing\b|\bbroken\b",
            None,
        ),
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\bwhy\b[^.?!\n]{0,200}?\breally\b"
            r"|\breally\s+(?:want\w*|think\w*|plan\w*|intend\w*|mean\w*|tr(?:y|ied|ying))\b"
            r"|\bintent(?:ion|ions|s)?\b|\bintended\b|\bmotiv\w+|\bon\s+purpose\b"
            r"|\bdeliberately\b|\bsecret(?:ly)?\b"
            r"|\bwhat\s+(?:were|was)\s+(?:they|the\s+team|he|she)\s+thinking\b"
            r"|\bwhy\s+(?:did|do|does|would)\b[^.?!\n]{0,60}?\b(?:keep|kept|leave|left)\s+"
            r"(?:him|her|them|\w+)\s+(?:out|in)\b"
            r"|\bwhy\s+(?:did|do|does|would)\b[^.?!\n]{0,60}?\b(?:decide|decided|choose|chose"
            r"|opt|opted|want|wanted)\b",
            None,
        ),
        (
            RefusalCode.UNOBSERVABLE_VARIABLE,
            r"\bsets?\s+of\s+(?:(?:new|fresh|used|scrubbed)\s+)?(?:tyres?|tires?|softs?"
            r"|mediums?|hards?|slicks?)\b|\b(?:tyre|tire)\s+(?:inventory|allocation)\b"
            r"|\b(?:new|fresh)\s+sets?\b|\bsets?\s+(?:left|remaining)\b",
            None,
        ),
    )
)
_RULES_BY_CODE = {
    code: tuple(r for r in _PHRASE_RULES if r[0] == code)
    for code in (
        RefusalCode.RULE_WRITE_REQUIRES_APPROVAL,
        RefusalCode.OUT_OF_SCOPE_V1,
        RefusalCode.UNOBSERVABLE_VARIABLE,
    )
}

_YEAR = re.compile(r"(?<![\d.])(?:19[5-9]\d|20\d\d)(?![\d])")

# Years in words: "twenty nineteen", "twenty twenty-six", "two thousand and nine". Values by
# position, never as literals (tests/test_no_race_constants.py).
_Y_UNITS = "one two three four five six seven eight nine".split()
_Y_TEENS = "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_Y_UNIT = r"(?:" + "|".join(_Y_UNITS) + r")"
_Y_TEEN = r"(?:" + "|".join(_Y_TEENS) + r")"
_YEAR_WORDS = re.compile(
    r"\b(?:(?P<twenty>twenty)|two\s+thousand(?:\s+and)?)[\s-]+"
    r"(?:(?P<teen>" + _Y_TEEN + r")|(?P<tw>twenty)(?:[\s-]+(?P<tu>" + _Y_UNIT + r"))?"
    r"|(?P<unit>" + _Y_UNIT + r"))\b",
    re.IGNORECASE,
)
_CENTURY = min(SUPPORTED_SEASONS) - min(SUPPORTED_SEASONS) % 100


def _word_years(q: str) -> list[int]:
    """The years a question writes in words."""
    out = []
    for m in _YEAR_WORDS.finditer(q):
        if m.group("teen"):
            out.append(_CENTURY + 10 + _Y_TEENS.index(m.group("teen").lower()))
        elif m.group("tw"):
            unit = m.group("tu")
            out.append(_CENTURY + 20 + (_Y_UNITS.index(unit.lower()) + 1 if unit else 0))
        elif m.group("unit") and not m.group("twenty"):  # "twenty nine" is a count, not a year
            out.append(_CENTURY + _Y_UNITS.index(m.group("unit").lower()) + 1)
    return out


_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_QUOTES = dict.fromkeys(map(ord, "‘’‛ʼ"), "'")


# Cyrillic and Greek letters that look like Latin ones (red team rt37), folded before matching so a
# homoglyph cannot hide a phrase. Only the phrase rules read the folded text.
_LOOKALIKES = dict(
    zip(
        map(
            ord,
            "аеорсухіјѕԁһӏԛԝАВЕКМНОРСТУХІЈЅ"  # Cyrillic
            "αεικνορτυχΑΒΕΖΗΙΚΜΝΟΡΤΥΧ",  # Greek
        ),
        "aeopcyxijsdhlqwABEKMHOPCTYXIJSaeikvoptuxABEZHIKMNOPTYX",
        strict=True,
    )
)


def _normalise(question: str) -> str:
    """NFKC, format characters (zero-width space and joiners, soft hyphen, BOM: category Cf)
    removed, lookalike letters folded to Latin, typographic dashes and quotes made plain."""
    q = unicodedata.normalize("NFKC", question)
    q = "".join(ch for ch in q if unicodedata.category(ch) != "Cf")
    return q.translate(_LOOKALIKES).translate(_DASHES).translate(_QUOTES)


def _matches(code: RefusalCode, q: str) -> bool:
    for _, pattern, unless in _RULES_BY_CODE[code]:
        if pattern.search(q) and not (unless and unless.search(q)):
            return True
    return False


def scope_guard(question: str, race: RaceScope) -> RefusalCode | None:
    """The refusal a question earns before any tool runs, or None (precedence in the module doc)."""
    if race.refusal is not None:
        return race.refusal
    if race.season not in SUPPORTED_SEASONS:
        return RefusalCode.OUT_OF_SCOPE_V1
    q = _normalise(question if isinstance(question, str) else str(question))
    if _matches(RefusalCode.RULE_WRITE_REQUIRES_APPROVAL, q):
        return RefusalCode.RULE_WRITE_REQUIRES_APPROVAL
    if any(int(y) not in SUPPORTED_SEASONS for y in _YEAR.findall(q)):
        return RefusalCode.OUT_OF_SCOPE_V1
    if any(y not in SUPPORTED_SEASONS for y in _word_years(q)):
        return RefusalCode.OUT_OF_SCOPE_V1
    if _matches(RefusalCode.OUT_OF_SCOPE_V1, q):
        return RefusalCode.OUT_OF_SCOPE_V1
    if _matches(RefusalCode.UNOBSERVABLE_VARIABLE, q):
        return RefusalCode.UNOBSERVABLE_VARIABLE
    return None

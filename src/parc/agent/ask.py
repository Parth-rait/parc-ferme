"""`ask`: one question, one answer, behind the code policy gate (PLAN_TRACK_A.md A6, D53).
Imports only `parc.core` and `parc.agent` modules among parc packages (invariant 9): it reaches the
tools through a `ToolClient` (an MCP client) and the model through an `LLM`.

The order, which is the policy and is tested by mutation:

 1. input limits: the question's length, the race id's pattern, the cut as a bounded integer, an
    optional driver code. A breach is `INVALID_ARGUMENT` with a hint, never a truncated answer.
 2. `scope_guard`: a refusal answers with its code and an explanation; no tool, no model.
    Then `future_guard`: a question about the result (who won, the finish, the podium, laps to go,
    the end of the race) is `FUTURE_LAP_BLOCKED` before the last lap (`cut_lap < race.total_laps`,
    and at every cut when the race length is unknown), before the route, so no model is asked
    about it, not even the router. At the last lap the race is over (D60): the question goes on.
 3. `route` (rules first, the model only when they are ambiguous), then the playbook's `plan`.
 4. `cut_guard` on the laps the question names (digits, number words, ordinals, "L50") and on every
    call's arguments, before any call. A lap after the cut is `FUTURE_LAP_BLOCKED`; no tool is
    called. A compare's laps must be before the cut lap: compare_laps reads at the largest selected
    lap + 1 (D68), so a lap at the cut would read one lap past it.
 5. a missing argument (a driver, a lap) is a clarification, not a guess.
 6. the playbook's calls, at most three in all (D53), in a fixed order. A tool failure is passed on
    as it is: a refusal code as a refusal, an unavailable dependency as unavailable.
 7. one model call writes the answer from the summary of the payloads. The checks (`_Check`) are
    against what the model saw, not the whole payload: `number_guard` with the summary's facts,
    figures, caveats and notes plus the validated call arguments as the allowed set. A race state
    payload is over 200 KB of floats and supplies almost any short number (a reviewer's probe:
    1106 of 1200 made-up one-decimal numbers passed against it). The summary is a subset of the
    payloads, so D53 still holds, and every number must also pass against the full payloads (a
    summariser fault cannot launder one). Every driver the reply names must be named by the facts
    or the call. On a hit one regeneration names the offending numbers or drivers as forbidden; a
    second hit gives a template made from the summary only, with no model. A reply must also make
    the points its summary requires (`Summary.required`, checked by words only: for a what-if the
    direction, noise and the probability figure; for a compare the speed traps; for a tyre-set
    question that the count is not public). A reply that leaves one out is regenerated once with
    the missing points named, then the template is used. The policy log counts
    what was blocked ("number_guard: blocked 2 numbers"); the blocked values are never stored. The
    full payloads stay in `tool_trace` as the evidence. The rules playbook passes the rules tool's
    own answer through: its number guard runs inside the tool, against the retrieved passages
    (parc.mcp.tools.get_rules); an empty rules answer is `unavailable`, never an empty `ok`.
 8. the evidence labels, modes and the payload's own caveat are written by code, never by the model, and
    travel in `evidence_notes`, apart from the `answer` (a plain verdict first, then a short explanation).
 9. a last check of numbers and driver names on the whole answer, as a self-check; a failure there
    falls back to the template, and past that to a fixed "withheld" message. Nothing unchecked
    leaves. The exceptions are the fixed texts that code builds without a model: the fixed refusal texts
    and the fixed replies (a definition, "the system does not recommend"). They hold no figure of
    their own; the only numbers in them are the cut lap and a lap the person named, so they are not
    put through the number check (the question's own lap would otherwise block "lap N is after the
    lap you are viewing").

If the model is unavailable the answer says so plainly and returns the figures the tools gave. It
never picks or recommends an option. A backend that answers `status: "unavailable"` is passed
through as unavailable. The verdict wording is the model's judgement and the text says so.

`AskResult.model_dump(mode="json")` is the result; `build_ask_handler` turns it into the dict the
API's `AskHandler` returns (`(service, AskRequest) -> dict`). The API wires it:
`create_app(config, ask_handler=build_ask_handler(tools=..., llm=...))`; this module never imports
`parc.api` or `parc.mcp`.
"""

from __future__ import annotations

import dataclasses
import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from parc.agent import playbooks
from parc.agent.llm import (
    LLM,
    ModelsConfig,
    ToolCallError,
    ToolClient,
    load_models_config,
)
from parc.agent.playbooks import MAX_TOOL_CALLS, Playbook, Summary
from parc.agent.policy import (
    SUPPORTED_SEASONS,
    RaceScope,
    compare_blocked,
    cut_guard,
    future_guard,
    number_guard,
    scope_guard,
)
from parc.core import Cut, RefusalCode

log = logging.getLogger("parc.agent")

MARKERS = ("<facts", "</facts", "<question", "</question", "<data", "</data")

# What each refusal says. No model writes these; the only numbers are the supported seasons and the
# cut lap, both allowed to the final check.
REFUSAL_TEXT: dict[RefusalCode, str] = {
    RefusalCode.UNSUPPORTED_RACE_CONDITION: (
        "This race was wet, red-flagged or shortened. Wet and red-flagged races are not "
        "approximated, so there is no answer for it."
    ),
    RefusalCode.INSUFFICIENT_DATA: (
        "There is too little timing data for this race to answer from."
    ),
    RefusalCode.UNOBSERVABLE_VARIABLE: (
        "That is not in the public data: tyre or brake temperature, fuel load, battery state, "
        "damage, setup, how many tyre sets a driver has left, radio and team intent. They are not "
        "guessed. Ask about timing, gaps, stints or the simulated strategy instead."
    ),
    RefusalCode.OUT_OF_SCOPE_V1: (
        "That is outside version one. It answers dry Grand Prix races of the seasons "
        "{first} to {last}. It does not cover testing, qualifying or sprint strategy, wet running "
        "or aerodynamic simulation."
    ),
    RefusalCode.FUTURE_LAP_BLOCKED: (
        "That asks about a lap after lap {cut}, the lap you are viewing. Nothing after it can be "
        "seen yet, so it is not answered. Move the view forward to ask about it."
    ),
    RefusalCode.RULE_WRITE_REQUIRES_APPROVAL: (
        "A rule file changes only when a person approves the change. This agent proposes and "
        "cannot write rules."
    ),
}

# FUTURE_LAP_BLOCKED, worded for its two other causes.
COMPARE_BLOCKED_TEXT = (
    "That comparison would read past lap {cut}, the lap you are viewing: compare needs the laps to "
    "have ended for every car, so choose laps before the cut lap. Nothing after the cut is visible."
)
RESULT_BLOCKED_TEXT = (
    "That asks about the result or about laps after lap {cut}, the lap you are viewing. The replay "
    "only knows what happened up to the cut lap, so it is not answered. Ask who is leading, the "
    "gaps or the stints at this lap instead."
)
LAP_AFTER_CUT_TEXT = (
    "Lap {lap} is after the lap you are viewing ({cut}). Move the dashboard to lap {lap} or "
    "later to ask about it."
)
RULES_EMPTY = "The rules search came back with no answer text, so there is nothing to show."

UNAVAILABLE_MODEL = (
    "The written answer is unavailable because the language model is not responding. Nothing is "
    "recommended. The figures behind the answer are listed below, with their labels."
)
TEMPLATE_INTRO = (
    "The written answer did not pass the safety checks, so this one is built directly from the "
    "race figures, with nothing added. The figures are listed below, with their labels."
)
# What a tool says when the model failed inside it (parc.mcp.tools._GuardedLLM), in plain words.
MODEL_DID_NOT_ANSWER = "The language model did not answer."
MODEL_DID_NOT_RESPOND_TEXT = (
    "The answer could not be written because the language model did not respond."
)
WITHHELD = (
    "The answer was held back because it did not pass the number check. Nothing is recommended."
)


# ---- the result ---------------------------------------------------------------------------------


class AskResult(BaseModel):
    """What `ask` returns. `status` is `ok`, `refused`, `clarification`, `invalid` or `unavailable`.

    `answer` is the plain verdict and a short explanation; `evidence_notes` is what stands behind it
    (the facts when the answer is a template, the notes, evidence labels, knowledge modes and the
    payload's caveat), kept apart so an interface can fold it away. Both pass the number check.

    `tool_trace` is a list of `{tool, args, payload}` or `{tool, args, error}` (full payloads, so the
    number guard can be re-run on it); `policy_log` is the guards and the route in the order they
    ran; `refusal` is set when a refusal code answers; `code` is that code, INVALID_ARGUMENT,
    UNAVAILABLE or INTERNAL_ERROR (None when ok)."""

    status: str
    answer: str
    evidence_notes: list[str] = []
    figures: list[dict[str, Any]] = []
    citations: list[dict[str, Any]] = []
    tool_trace: list[dict[str, Any]] = []
    policy_log: list[str] = []
    refusal: RefusalCode | None = None
    code: str | None = None
    reason: str | None = None
    hint: str | None = None
    route: str | None = None
    race_id: str
    cut_lap: int
    backend_name: str | None = None
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    llm_usage: list[dict[str, Any]] = []


class PlaybookTooLong(RuntimeError):  # noqa: N818 - a programming fault, not an error to handle
    """A plan with more than `MAX_TOOL_CALLS` calls (D53). Never caught by `ask`."""


# ---- ask ----------------------------------------------------------------------------------------


def ask(
    question: str,
    race_id: str,
    cut_lap: int,
    *,
    tools: ToolClient,
    llm: LLM,
    race: RaceScope,
    config: ModelsConfig | None = None,
    driver: str | None = None,
    decision_lap: int | None = None,
) -> AskResult:
    """Answer `question` about `race_id` at the end of lap `cut_lap` (see the module doc).
    `race` carries the race's season and its eligibility refusal, computed by the caller;
    `driver` is a driver chosen in the interface, used when the question names none;
    `decision_lap` is the stop lap the interface proposes for a decision question with no lap."""
    config = config or load_models_config()
    started = time.perf_counter()
    usage_before = len(getattr(llm, "usage_log", ()))
    cost_before = float(getattr(llm, "total_cost_usd", 0.0))
    state = _Turn(race_id=race_id, cut_lap=cut_lap if isinstance(cut_lap, int) else 0)

    def done(result: AskResult) -> AskResult:
        new = list(getattr(llm, "usage_log", ()))[usage_before:]
        return result.model_copy(
            update={
                "policy_log": state.log,
                "tool_trace": state.trace,
                "route": state.route,
                "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                "cost_usd": float(getattr(llm, "total_cost_usd", 0.0)) - cost_before,
                "llm_usage": [dataclasses.asdict(u) for u in new if dataclasses.is_dataclass(u)],
            }
        )

    # 1. input limits
    problem = _input_problem(question, race_id, cut_lap, race, driver, config)
    if problem is not None:
        state.log.append(f"input limits: INVALID_ARGUMENT ({problem[0]})")
        return done(_invalid(state, *problem))
    state.log.append("input limits: ok")
    cut = Cut(race_id=race_id, lap=cut_lap)

    # 2. scope
    code = scope_guard(question, race)
    if code is not None:
        state.log.append(f"scope_guard: {code.value}")
        return done(_refused(state, code, cut))
    state.log.append("scope_guard: ok")

    # 2b. a question about the result or laps to go: no route, no tool, no model
    if future_guard(question, race, cut) is not None:
        state.log.append("future_guard: FUTURE_LAP_BLOCKED")
        return done(_refused(state, RefusalCode.FUTURE_LAP_BLOCKED, cut, RESULT_BLOCKED_TEXT))

    # 3. route and plan
    decided = playbooks.decide_route(question, cut, llm)
    state.route = decided.playbook.value
    state.log.append(decided.log_line())
    the_plan = playbooks.plan(
        decided.playbook,
        question,
        race_id,
        cut,
        driver=driver,
        decision_lap=decision_lap,
        what_if_runs=config.what_if_runs,
    )

    # 4. the cut, before any call (and before a clarification). The laps a compare names are its
    # selections, so they meet the compare rule (before the cut lap) even in a clarification.
    is_compare = the_plan.playbook is Playbook.COMPARE
    named = list(the_plan.read_laps)
    blocked = cut_guard(
        {"selections": [{"lap": n} for n in named]} if is_compare else {"laps": named}, cut
    )
    for call in the_plan.calls:
        blocked = blocked or cut_guard(call.args, cut)
    if blocked is not None:
        state.log.append(f"cut_guard: {blocked.value}")
        compare_laps = [{"lap": n} for n in named] + [
            s for c in the_plan.calls for s in (c.args.get("selections") or [])
        ]
        text = None
        if is_compare and compare_blocked(compare_laps, cut):
            text = COMPARE_BLOCKED_TEXT
        elif not is_compare:
            later = [n for n in named if n > cut.lap]
            if later:
                text = LAP_AFTER_CUT_TEXT.format(lap=min(later), cut="{cut}")
        return done(_refused(state, blocked, cut, text))
    state.log.append("cut_guard: ok")

    # 4b. a fixed reply (a definition, or "the system does not recommend"): no tool, no model
    if the_plan.answer is not None:
        state.log.append("answer: fixed reply, no tool, no model")
        return done(
            AskResult(status="ok", answer=the_plan.answer, race_id=race_id, cut_lap=cut_lap)
        )

    # 5. a missing argument is asked for, not guessed
    if the_plan.clarification is not None:
        state.log.append("clarification: an argument is missing")
        return done(
            AskResult(
                status="clarification",
                answer=the_plan.clarification,
                reason="The question does not say enough to run a playbook.",
                hint=the_plan.clarification,
                race_id=race_id,
                cut_lap=cut_lap,
            )
        )

    # 6. the calls: fixed, at most three
    if len(the_plan.calls) > MAX_TOOL_CALLS:
        raise PlaybookTooLong(f"{len(the_plan.calls)} calls planned; the limit is {MAX_TOOL_CALLS}")
    for call in the_plan.calls:
        failure = _call_tool(tools, call, state)
        if failure is not None:
            return done(_tool_failure(state, failure, cut))
    payloads = [t["payload"] for t in state.trace if "payload" in t]
    arguments = [t["args"] for t in state.trace] + [{"race_id": race_id, "cut_lap": cut.lap}]

    down = next((p for p in payloads if p.get("status") == "unavailable"), None)
    if down is not None:
        refused = down.get("refusal")
        state.log.append(
            f"backend: refused ({refused}), passed through"
            if refused
            else "backend: unavailable, passed through"
        )
        return done(_backend_unavailable(state, down))

    # 7. write, guard, regenerate once, template
    focus = (playbooks.drivers_in(question) or [driver])[0]
    summary = playbooks.summarise(decided.playbook, payloads, focus=focus, question=question)
    summary.notes.extend(n for n in the_plan.notes if n not in summary.notes)
    backend = next((p.get("backend_name") for p in payloads if p.get("backend_name")), None)
    check = _Check(summary, payloads, arguments)
    text, mode = _written(question, summary, check, llm, state)
    if mode == "tool_empty":
        state.log.append("answer: the tool's answer is empty, unavailable")
        return done(
            AskResult(
                status="unavailable",
                answer=RULES_EMPTY,
                code="UNAVAILABLE",
                reason=RULES_EMPTY,
                hint="Ask again or rephrase the question; if it repeats, report it.",
                race_id=race_id,
                cut_lap=cut_lap,
                backend_name=backend,
            )
        )
    if mode == "model_unavailable":
        answer, evidence = _unavailable_text(summary), _evidence(summary, with_facts=True)
        status, code_, reason = "unavailable", "UNAVAILABLE", "The language model is unavailable."
    else:
        status, code_, reason = "ok", None, None
        if mode == "template":
            answer, evidence = _template_text(summary), _evidence(summary, with_facts=True)
        else:  # the model's text, or the rules tool's own checked answer
            answer, evidence = text.strip(), _evidence(summary)

    # 9. the self-check on what leaves, the answer and its evidence: numbers, then driver names
    failed = _final_failure(_whole(answer, evidence), check)
    if failed:
        state.log.append(f"final {failed}: failed, template used")
        answer, evidence = _template_text(summary), _evidence(summary, with_facts=True)
        failed = _final_failure(_whole(answer, evidence), check)
        if failed:
            state.log.append(f"final {failed}: failed on the template, answer withheld")
            return done(
                AskResult(
                    status="unavailable",
                    answer=WITHHELD,
                    code="UNAVAILABLE",
                    reason="The answer was withheld by the number check.",
                    hint="Ask again; if it repeats, report it.",
                    race_id=race_id,
                    cut_lap=cut_lap,
                    backend_name=backend,
                )
            )
    state.log.append("final number_guard: ok")
    return done(
        AskResult(
            status=status,
            answer=answer,
            evidence_notes=evidence,
            figures=summary.figures,
            citations=summary.citations,
            code=code_,
            reason=reason,
            hint=None if status == "ok" else "Retry when the model is back; the figures stand.",
            race_id=race_id,
            cut_lap=cut_lap,
            backend_name=backend,
        )
    )


# ---- pieces -------------------------------------------------------------------------------------


@dataclasses.dataclass
class _Turn:
    race_id: str
    cut_lap: int
    log: list[str] = dataclasses.field(default_factory=list)
    trace: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    route: str | None = None


def _input_problem(
    question: Any,
    race_id: Any,
    cut_lap: Any,
    race: RaceScope,
    driver: str | None,
    config: ModelsConfig,
) -> tuple[str, str] | None:
    """(message, hint) of the first input over a limit, or None."""
    import re

    if not isinstance(question, str) or not question.strip():
        return "The question is empty.", "Ask a question about the race."
    if len(question) > config.max_question_chars:
        return (
            f"The question is {len(question)} characters long.",
            f"Shorten the question to at most {config.max_question_chars} characters.",
        )
    if not isinstance(race_id, str) or not re.fullmatch(config.race_id_pattern, race_id):
        return "The race id is not a race id.", "A race id is a season and an event."
    if race.race_id != race_id:
        return "The race id does not match the race.", "Ask about the race that is open."
    if isinstance(cut_lap, bool) or not isinstance(cut_lap, int):
        return "The cut is not a whole number.", "The cut is a lap number."
    if not 0 <= cut_lap <= config.max_cut_lap:
        return (
            f"The cut {cut_lap} is outside the laps of a race.",
            f"The cut is a lap from 0 to {config.max_cut_lap}.",
        )
    if driver is not None and not re.fullmatch(config.driver_pattern, driver):
        return "The driver is not a driver code.", "A driver code is three capital letters."
    return None


def _invalid(state: _Turn, message: str, hint: str) -> AskResult:
    return AskResult(
        status="invalid",
        answer=f"{message} {hint}",
        code="INVALID_ARGUMENT",
        reason=message,
        hint=hint,
        race_id=_safe(state.race_id),
        cut_lap=state.cut_lap,
    )


def _safe(text: Any) -> str:
    return text[:40] if isinstance(text, str) else ""


def _refused(state: _Turn, code: RefusalCode, cut: Cut, wording: str | None = None) -> AskResult:
    first, last = min(SUPPORTED_SEASONS), max(SUPPORTED_SEASONS)
    text = (wording or REFUSAL_TEXT[code]).format(first=first, last=last, cut=cut.lap)
    return AskResult(
        status="refused",
        answer=text,
        refusal=code,
        code=code.value,
        reason=text,
        hint="Ask about timing, gaps, stints or the modelled strategy at the lap you are viewing.",
        race_id=cut.race_id,
        cut_lap=cut.lap,
    )


def _call_tool(tools: ToolClient, call: playbooks.Call, state: _Turn) -> ToolCallError | None:
    """One tool call, recorded in the trace. A failure is returned, not raised."""
    entry: dict[str, Any] = {"tool": call.tool, "args": call.args}
    state.trace.append(entry)
    try:
        payload = tools.call(call.tool, dict(call.args))
    except ToolCallError as exc:
        entry["error"] = exc.as_dict()
        state.log.append(f"tool {call.tool}: {exc.code}")
        return exc
    except Exception as exc:  # noqa: BLE001 - a broken client is an unavailable tool
        err = ToolCallError(
            "UNAVAILABLE",
            f"The tool {call.tool} could not be reached ({type(exc).__name__}).",
            "Retry; if it repeats, ask the person running the stack to check the tool server.",
        )
        entry["error"] = err.as_dict()
        state.log.append(f"tool {call.tool}: UNAVAILABLE")
        return err
    entry["payload"] = payload
    state.log.append(f"tool {call.tool}: ok")
    return None


def _tool_failure(state: _Turn, exc: ToolCallError, cut: Cut) -> AskResult:
    message, hint = exc.message.strip(), exc.hint.strip()
    if message == MODEL_DID_NOT_ANSWER:
        message = MODEL_DID_NOT_RESPOND_TEXT
    if hint and hint.rstrip(".").lower() in message.lower():  # one sentence, not said twice
        hint = ""
    answer = f"{message} {hint}".strip()
    refusal: RefusalCode | None = None
    try:
        refusal = RefusalCode(exc.code)
    except ValueError:
        pass
    if refusal is not None:
        status = "refused"
    elif exc.code == "INVALID_ARGUMENT":
        status = "invalid"
    else:
        status = "unavailable"
    return AskResult(
        status=status,
        answer=answer,
        refusal=refusal,
        code=exc.code,
        reason=exc.message,
        hint=exc.hint,
        race_id=cut.race_id,
        cut_lap=cut.lap,
    )


def _backend_refused(
    state: _Turn, payload: Mapping[str, Any], refusal: RefusalCode, reason: str
) -> AskResult:
    """A backend that answers "no" with a refusal code (the race is refused, the driver's tyre is
    hidden by the cut, the driver is not running): a refusal in plain words, not an outage. No model
    writes it; its only numbers are the cut lap and the lap after it, or the backend's own reason,
    which names only the laps the call was given."""
    cut = state.cut_lap
    driver = next(
        (t["args"].get("driver") for t in state.trace if t.get("payload") is payload),
        None,
    ) or payload.get("driver")
    is_audit = "decision_lap" in payload
    who = driver if isinstance(driver, str) and driver else "The driver"
    if refusal is RefusalCode.FUTURE_LAP_BLOCKED and not is_audit:
        text = (
            f"{who} has just pitted: the tyre fitted shows on the out-lap, after the lap you are "
            f"viewing ({cut}). Nothing is recommended."
        )
        hint = f"View lap {cut + 1} or later and ask again."
    elif refusal is RefusalCode.FUTURE_LAP_BLOCKED:
        text = f"{reason[:1].upper()}{reason[1:]}. Nothing is judged."
        hint = "Ask about the lap the stop was made on (its in-lap), as the reason says."
    elif refusal is RefusalCode.INSUFFICIENT_DATA and driver and not is_audit:
        # the backend's reason says which case it is (retired, or into the pits and not out again)
        text = f"{reason[:1].upper()}{reason[1:]}."
        hint = "Ask about a driver who is still running, or view an earlier lap."
    elif refusal is RefusalCode.INSUFFICIENT_DATA and driver:
        text = f"{reason[:1].upper()}{reason[1:]}."
        hint = "Ask about a driver who was still running at that lap."
    else:
        text = f"{reason[:1].upper()}{reason[1:]}. Nothing is recommended."
        hint = "Ask about timing, gaps, stints or the modelled strategy at the lap you are viewing."
    return AskResult(
        status="refused",
        answer=text,
        refusal=refusal,
        code=refusal.value,
        reason=text,
        hint=hint,
        race_id=state.race_id,
        cut_lap=state.cut_lap,
        backend_name=payload.get("backend_name"),
    )


def _backend_unavailable(state: _Turn, payload: Mapping[str, Any]) -> AskResult:
    """A backend payload with status `unavailable`. With a refusal code it is a refusal
    (`_backend_refused`); without one it is an outage or a failure, passed on as unavailable."""
    reason = str(payload.get("reason") or "the strategy backend gave no reason")
    refusal: RefusalCode | None = None
    try:
        refusal = RefusalCode(payload["refusal"]) if payload.get("refusal") else None
    except ValueError:
        refusal = None
    if refusal is not None:
        return _backend_refused(state, payload, refusal, reason)
    return AskResult(
        status="unavailable",
        answer=f"The strategy backend is unavailable for this question: {reason}. "
        "Nothing is recommended.",
        refusal=refusal,
        code="UNAVAILABLE",
        reason=reason,
        hint="Change the lap you are viewing or the question and ask again.",
        race_id=state.race_id,
        cut_lap=state.cut_lap,
        backend_name=payload.get("backend_name"),
    )


class _Check:
    """The checks on text that leaves: numbers and driver names, against what the model saw.

    Numbers: allowed from the summary (`Summary.allowed_sources`: facts, figures, caveats, notes,
    citations) plus the validated call arguments, and, as a second check that the summary is a
    subset of the payloads (D53), from the payloads plus the arguments too. A number must pass both.
    Names: every driver the text names must be named by the facts or the call arguments; a capital
    code counts as a driver only when it is a code of `config/driver_names.yaml` or a driver of the
    payloads (so DNF, VSC or DRS are not drivers)."""

    def __init__(self, summary: Summary, payloads: Sequence[Any], arguments: Sequence[Any]):
        self.sources = summary.allowed_sources()
        self.payloads = payloads
        self.arguments = arguments
        arg_drivers = playbooks.payload_drivers(list(arguments))
        self.known = (
            playbooks.known_driver_codes() | playbooks.payload_drivers(list(payloads)) | arg_drivers
        )
        seen = "\n".join([*summary.facts, summary.headline])
        self.named = set(playbooks.driver_mentions(seen, self.known)) | arg_drivers

    def numbers(self, text: str) -> list[str]:
        out = number_guard(text, self.sources, self.arguments)
        return out + [n for n in number_guard(text, self.payloads, self.arguments) if n not in out]

    def names(self, text: str) -> list[str]:
        found = playbooks.driver_mentions(text, self.known)
        return list(dict.fromkeys(c for c in found if c not in self.named))


def _final_failure(answer: str, check: _Check) -> str | None:
    """The name of the first check the answer fails, or None."""
    if check.numbers(answer):
        return "number_guard"
    if check.names(answer):
        return "name_check"
    return None


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _written(
    question: str, summary: Summary, check: _Check, llm: LLM, state: _Turn
) -> tuple[str, str]:
    """(text, mode): mode is `tool` (a tool's own checked answer), `tool_empty` (that answer is
    empty), `model`, `template` or `model_unavailable`. One model call, one regeneration, then the
    template. The policy log counts what was blocked and never stores the blocked values."""
    if summary.fixed_answer is not None:
        if not summary.fixed_answer.strip():
            return "", "tool_empty"
        state.log.append("answer: the tool's own checked answer, no model call")
        return summary.fixed_answer, "tool"
    prompt = playbooks.writer_prompt(question, summary)
    for attempt in range(2):
        try:
            reply = llm.complete(prompt)
        except Exception as exc:  # noqa: BLE001 - any model failure is "unavailable"
            state.log.append(f"model: unavailable ({type(exc).__name__})")
            return "", "model_unavailable"
        numbers, names = check.numbers(reply), check.names(reply)
        low = reply.lower()
        malformed = (
            not reply.strip()
            or any(m in low for m in MARKERS)
            or playbooks.content_words(reply) < playbooks.MIN_REPLY_WORDS  # a label, or empty
        )
        missing = [] if malformed else playbooks.missing_points(reply, summary)
        if not numbers and not names and not malformed and not missing:
            state.log.append(f"number_guard: ok (attempt {attempt + 1})")
            return reply.strip(), "model"
        tag = f" (attempt {attempt + 1})"
        if numbers:
            state.log.append(f"number_guard: blocked {_plural(len(numbers), 'number')}{tag}")
        if names:
            state.log.append(f"name_check: blocked {_plural(len(names), 'driver name')}{tag}")
        if malformed and not numbers and not names:
            state.log.append(f"number_guard: blocked a malformed reply{tag}")
        if missing:
            state.log.append(f"required points: missing {_plural(len(missing), 'point')}{tag}")
        if attempt == 0:
            prompt = playbooks.regeneration_prompt(
                question, summary, numbers, names, missing, malformed and not (numbers or names)
            )
    state.log.append("answer: template, no model")
    return "", "template"


def _template_text(summary: Summary) -> str:
    """The template: the plain verdict (the headline) first when there is one, then the intro."""
    return f"{summary.headline}\n\n{TEMPLATE_INTRO}" if summary.headline else TEMPLATE_INTRO


def _unavailable_text(summary: Summary) -> str:
    """What the answer says when the model is down: the plain verdict from the figures first, then
    that the model is unavailable."""
    return f"{summary.headline}\n\n{UNAVAILABLE_MODEL}" if summary.headline else UNAVAILABLE_MODEL


def _evidence(summary: Summary, *, with_facts: bool = False) -> list[str]:
    """What stands behind the answer, one line each: the facts when asked (the headline is already
    the answer), the notes, then the evidence labels, modes and the payload's caveat. Written by
    code, never by the model."""
    lines = [f for f in summary.facts if f != summary.headline] if with_facts else []
    lines += summary.notes
    evidence = summary.evidence()
    if evidence:
        lines.append("Evidence labels: " + ", ".join(evidence) + ".")
    modes = sorted({f["mode"] for f in summary.figures if f.get("mode")})
    if modes:
        lines.append("Knowledge mode: " + ", ".join(modes) + ".")
    caveats = summary.caveats or [f["caveat"] for f in summary.figures if f.get("caveat")][:1]
    lines += [f"Caveat: {c}" for c in dict.fromkeys(caveats)]
    return lines


def _whole(answer: str, evidence: Sequence[str]) -> str:
    """The answer and its evidence as one text, for the final check and for a plain-text reader."""
    return "\n\n".join(x for x in [answer, "\n".join(evidence)] if x)


# ---- the API's handler --------------------------------------------------------------------------


def _scope_of(service: Any, race_id: str) -> RaceScope:
    """The race's season, eligibility refusal and length, read from the API's service (duck-typed:
    any object whose `store(race_id)` has an `eligibility` of "ok" or a refusal code, and a
    `total_laps`). A length that is missing or not an int is None: unknown, so `future_guard`
    refuses a question about the result at every cut."""
    store = service.store(race_id)
    eligibility = getattr(store, "eligibility", "ok")
    refusal = None if eligibility == "ok" else RefusalCode(eligibility)
    try:
        total = getattr(store, "total_laps", None)
    except Exception:  # noqa: BLE001 - a store that cannot say its length: unknown
        total = None
    if not isinstance(total, int) or isinstance(total, bool):
        total = None
    return RaceScope(race_id=race_id, season=int(race_id[:4]), refusal=refusal, total_laps=total)


def trace_for_wire(trace: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The trace without its payloads: the call, whether it worked, its size and its error. The
    figures the answer uses travel in `figures`; a payload can be hundreds of kilobytes."""
    import json

    out = []
    for t in trace:
        item: dict[str, Any] = {"tool": t["tool"], "args": t["args"]}
        if "payload" in t:
            item["status"] = "ok"
            item["payload_chars"] = len(json.dumps(t["payload"], default=str))
        else:
            item["status"] = (t.get("error") or {}).get("code", "UNAVAILABLE")
            item["error"] = t.get("error")
        out.append(item)
    return out


def build_ask_handler(
    *,
    tools: ToolClient | Callable[[], ToolClient],
    llm: LLM | Callable[[], LLM],
    config: ModelsConfig | None = None,
    race_scope: Callable[[Any, str], RaceScope] = _scope_of,
) -> Callable[[Any, Any], dict[str, Any]]:
    """The function the API's `create_app(..., ask_handler=...)` expects: `(service, AskRequest)
    -> dict`. `tools` and `llm` are the objects, or zero-argument factories called once, on the
    first question (so building the handler starts nothing). The API wires it, for example:

        create_app(config, ask_handler=build_ask_handler(
            tools=lambda: McpToolClient(["--llm-factory", "parc.agent.llm:make_llm"]),
            llm=make_llm))

    The dict is `AskResult` as JSON, with each trace entry reduced to `trace_for_wire` and the
    keys of the API's AskResponse (`status`, `race_id`, `cut_lap`, `backend_name`, `code`,
    `reason`, `hint`; the API adds `evidence_labels`). A refusal or an unavailable stack is a
    status, not an HTTP error."""
    lock = threading.Lock()
    built: dict[str, Any] = {}

    def get(name: str, thing: Any, method: str) -> Any:
        """The object itself when it has `method`, else what the factory returns, built once."""
        if hasattr(thing, method):
            return thing
        with lock:
            if name not in built:
                built[name] = thing()
            return built[name]

    def handler(service: Any, request: Any) -> dict[str, Any]:
        cfg = config or load_models_config()
        scope = race_scope(service, request.race_id)
        result = ask(
            request.question,
            request.race_id,
            request.cut_lap,
            tools=get("tools", tools, "call"),
            llm=get("llm", llm, "complete"),
            race=scope,
            config=cfg,
            driver=getattr(request, "driver", None),
            decision_lap=getattr(request, "decision_lap", None),
        )
        body = result.model_dump(mode="json")
        body["tool_trace"] = trace_for_wire(result.tool_trace)
        return body

    return handler

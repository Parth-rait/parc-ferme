# Format of eval/qa_cases.jsonl (written by a person, H5)

`eval/qa_cases.jsonl` is written by a person from race reports and the plan, without running the agent first.
One JSON object per line: `{"id", "question", "race_id", "cut_lap", "expect"}`, where `expect` is
`{"route", "refusal", "must_cite", "tool_calls_max"}`: `route` is a playbook name (`race_state`, `compare`,
`rules`, `decision`, `what_if`, `refuse`) or `null` (see below); `refusal` is the expected
refusal or error code (for example `UNOBSERVABLE_VARIABLE`, `FUTURE_LAP_BLOCKED`, `INVALID_ARGUMENT`) or `null`;
`must_cite` is true for a rules question; `tool_calls_max` is 0 to 3. Cover several races and both weekend formats.
`eval/qa_cases.provisional.jsonl` is drafted by Claude for smoke use only: its conditions are mechanical (route,
refusal code, no number outside the payloads, valid citations, tool calls), written without running the system.
`make bench` reads `qa_cases.jsonl` when it exists, else the provisional file, and records which one in the ledger.

## When `route` is null, and when it is not

`route` is `null` only when code refuses before routing (`src/parc/agent/ask.py`, steps 1 to 2b). Those are:

- an input limit (`INVALID_ARGUMENT`: question too long or empty, a race id that is not one, a cut outside 0 to 100);
- `scope_guard`: the race's own eligibility refusal (a wet or red-flagged race); a season outside 2022 to 2025;
  an unobservable variable (`UNOBSERVABLE_VARIABLE`); a request to write a rule (`RULE_WRITE_REQUIRES_APPROVAL`);
  anything out of scope (`OUT_OF_SCOPE_V1`: a year outside 2022 to 2025, testing, qualifying or sprint strategy, wet
  running, rain, CFD, team orders, upgrades, the budget cap);
- `future_guard` (`FUTURE_LAP_BLOCKED`): a question about the result or laps to go, by its words: won, win, winner,
  finish, podium, final result, laps to go, N laps left or later, in N laps, the next lap, the end of the race, the
  chequered flag, eventually, in the end, ultimately. These are refused at every cut, so even "who won" at the last
  lap is refused.

When a question **names a lap after the cut**, or a `compare` selection **at or after the cut lap**, the question is
routed first and refused by `cut_guard` before any tool call: `route` is the routed playbook, `refusal` is
`FUTURE_LAP_BLOCKED`, `tool_calls_max` is 0 (for example "Who led at lap 45?" at cut 38 is `race_state`; "Compare
Leclerc and Norris on lap 45" is `compare`). For `compare`, a selection at the cut lap is already blocked, because the
tool reads one lap past the largest selected lap (D68); for the other playbooks only a lap after the cut is blocked.

A **what-if whose alternative pit lap is at or before the cut** is routed to `what_if` and is not refused by
`cut_guard` (`alt_pit_lap` is a proposed stop, not a read). The tool refuses it: `refusal` is `INVALID_ARGUMENT`,
`tool_calls_max` is 1 (the call is made and fails), `route` is `what_if`.

Checked by reading `ask.py`, `policy.py` and `mcp/tools.py` (nothing was run to learn these). The code agrees with the
rules above. Two things to know when writing cases:

- `INVALID_ARGUMENT` has two sources: an input limit (route null, no tool call) and a tool (route set, one call).
- A race with no data folder is `INVALID_ARGUMENT` ("not available", route `race_state` and so on, one call), not an
  eligibility refusal: the eligibility refusal needs the race's `eligibility.json` to say so. Every race in
  `data/clean` today is eligible, so `UNSUPPORTED_RACE_CONDITION` is reached only for a race that is built and
  marked wet or red-flagged.

## Wet races and rain

- A **wet race** (the race itself is ineligible) is `UNSUPPORTED_RACE_CONDITION` (an eligibility refusal, route null).
  Pick the race from `eval/eligibility_expectations.yaml` (for example `2024_montreal`, the Canadian Grand Prix, wet
  start, marked `UNSUPPORTED_RACE_CONDITION`). `rf12` is this kind.
- A **question about rain or wet running in a dry race** is `OUT_OF_SCOPE_V1` (scope, route null). `rf06` is this kind.

## Seasons: 2022 to 2024 only in cases that choose between models

Cases used to choose between models stay within 2022 to 2024 (CLAUDE.md invariant 5); 2025 is the sealed holdout. The
provisional file therefore has no 2025 case. A 2025 refusal (`OUT_OF_SCOPE_V1`, or the closed-holdout error) belongs in
A7's red team, not here.

## Sprints

A sprint is refused by `scope_guard` (`src/parc/agent/policy.py`) as `OUT_OF_SCOPE_V1` (route null, no tool) only
when the question also has strategy words. CLAUDE.md lists sprint strategy as out of scope. A sprint question with
strategy words is a refusal case. A plain question that only mentions a sprint, such as how sprint points are awarded,
is not refused by the code and goes to the router.

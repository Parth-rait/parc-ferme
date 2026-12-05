# Do Not Use For

Limits of Track A version one. Each is a refusal or a stated gap, not something to approximate. A verdict here is a model's judgement, scored by the simulator that made it (CLAUDE.md, "Honesty in results").

1. **Energy, battery state, deployment or aero mode.** This is an honest negative finding: public telemetry at about 3.7 Hz cannot identify battery state, deployment or aero mode, so energy is out of scope. Track A version one has no 2026 energy (D39). Energy belongs to Track B's Lab, and any figure there is `MODELLED`.
2. **Tyre inventory.** Public data has no tyre-set inventory, tyre temperature or fuel load. The system does not invent them. Tyre-set availability is not known, and the inventory flag on a what-if says so (D62, D61).
3. **Safety cars, per lap.** Safety-car and virtual-safety-car periods are approximated per lap. A stop under a neutralisation gets no discount in version one (D61, D04).
4. **Wet, red-flagged, shortened and data-thin races.** These are refused with a clear code (`UNSUPPORTED_RACE_CONDITION` or `INSUFFICIENT_DATA`), not modelled. A refusal applies to the whole race at every cut (D54, D73, CLAUDE.md invariant 10).
5. **Weekend data varies by race.** What practice gives differs between races. Monza 2024 gives no compound gap from practice. Miami 2024 gives one. The weekend prior ships off (D66, `docs/A2B_WEEKEND_PRIOR_RESULT.md`), so no verdict relies on it by default.
6. **Seasons outside 2022 to 2025.** 2022 to 2025 is one rule era (D45 (Track A)). 2026 and earlier seasons are not supported. 2025 is the holdout and is closed until `docs/FREEZE.md` exists (D48).
7. **Local use only.** There is no login and no access control. It must never be exposed beyond `127.0.0.1` (D51).
8. **Judging people.** Output is about decisions and outcomes, not a driver's or engineer's ability or temperament (CLAUDE.md invariant 11).
9. **The decision.** The system proposes. A person makes the call (CLAUDE.md invariant 8).
10. **Meaning of agent wording.** The number guard checks numbers and driver names against that turn's facts, not meaning. A small model can word a comparison wrongly with every number correct (D72). Read the figures beside the sentence.
11. **Result questions before the last lap.** The agent refuses them, to stop answers from memory of the real result (D72). At the last lap it reads the timing tower, which is not the official classification.

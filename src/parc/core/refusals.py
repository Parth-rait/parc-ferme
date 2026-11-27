"""The refusal codes. A refusal is explicit and never an approximation (CLAUDE.md invariant 10)."""

from enum import StrEnum


class RefusalCode(StrEnum):
    UNSUPPORTED_RACE_CONDITION = "UNSUPPORTED_RACE_CONDITION"  # wet, red-flagged or shortened race
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"  # timing data fails the coverage thresholds
    UNOBSERVABLE_VARIABLE = (
        "UNOBSERVABLE_VARIABLE"  # team intent, radio, tyre temperature, damage, fuel, battery
    )
    OUT_OF_SCOPE_V1 = "OUT_OF_SCOPE_V1"  # season outside 2022 to 2025, testing, 2026 energy, CFD
    FUTURE_LAP_BLOCKED = "FUTURE_LAP_BLOCKED"  # a lap after the cut
    RULE_WRITE_REQUIRES_APPROVAL = "RULE_WRITE_REQUIRES_APPROVAL"

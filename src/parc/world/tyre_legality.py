"""Tyre-set inventory and legality (W3 stream 2; FIA B6.2.4, B6.3.4, B6.3.6). Mirrored in world/scripts/parc/tyre-sets.ts.

Legality is computed AFTER the race from the sets actually used, and never repaired. A plan is checked the same way
before the race (its sets in order) and refused with the code when it has a violation. Wet tyres are unsupported (refused).
A car that did not finish is exempt from the two-spec rule (reported as info, not a violation)."""

from __future__ import annotations

import re
from dataclasses import dataclass

SPEC_PREFIX = {"H": "hard", "M": "medium", "S": "soft"}
_WET = re.compile(r"^(?:[IW]\d+|intermediate|wet)$", re.IGNORECASE)


@dataclass(frozen=True)
class TyreRules:
    hard: int = 2
    medium: int = 3
    soft: int = 8
    max_dry_sets_used: int = 13
    min_distinct_dry_specs: int = 2

    @staticmethod
    def from_defaults(d: dict) -> TyreRules:
        return TyreRules(
            int(d["hard_sets"]),
            int(d["medium_sets"]),
            int(d["soft_sets"]),
            int(d["max_dry_sets_used"]),
            int(d["min_distinct_dry_specs"]),
        )


def inventory(rules: TyreRules) -> dict[str, str]:
    """set id -> spec: H1..Hn, M1..Mn, S1..Sn (every set starts new: no qualifying history)."""
    out: dict[str, str] = {}
    for prefix, n in (("H", rules.hard), ("M", rules.medium), ("S", rules.soft)):
        for i in range(1, n + 1):
            out[f"{prefix}{i}"] = SPEC_PREFIX[prefix]
    return out


def check_usage(rules: TyreRules, used: list[str], finished: bool = True) -> list[tuple[str, str]]:
    """(code, severity) findings, in a fixed order. Severity is 'violation' or 'info'."""
    inv = inventory(rules)
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    specs: set[str] = set()
    if not used:
        out.append(("no_tyres_used", "violation"))
    for sid in used:
        if _WET.match(sid):
            out.append(("wet_tyres_unsupported", "violation"))
        elif sid not in inv:
            out.append(("unknown_set", "violation"))
        elif sid in seen:
            out.append(("set_reused", "violation"))
        else:
            specs.add(inv[sid])
        seen.add(sid)
    dry = {s for s in seen if s in inv}
    if len(dry) > rules.max_dry_sets_used:
        out.append(("too_many_dry_sets", "violation"))
    if used and len(specs) < rules.min_distinct_dry_specs:
        out.append(
            (
                "one_spec_only" if finished else "exempt_dnf_one_spec",
                "violation" if finished else "info",
            )
        )
    return out

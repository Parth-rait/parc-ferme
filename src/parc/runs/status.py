"""Run status machine: explicit, one-way transitions."""

from __future__ import annotations

from enum import StrEnum


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    VALIDATING = "VALIDATING"
    RUNNING = "RUNNING"
    EXPORTING = "EXPORTING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class IllegalTransition(Exception):
    pass


_S = RunStatus
TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    _S.QUEUED: frozenset({_S.VALIDATING, _S.FAILED, _S.REJECTED, _S.CANCELLED}),
    _S.VALIDATING: frozenset({_S.RUNNING, _S.FAILED, _S.REJECTED, _S.CANCELLED}),
    _S.RUNNING: frozenset({_S.EXPORTING, _S.FAILED, _S.CANCELLED}),
    _S.EXPORTING: frozenset({_S.VERIFYING, _S.FAILED, _S.CANCELLED}),
    _S.VERIFYING: frozenset({_S.COMPLETED, _S.FAILED, _S.CANCELLED}),
    _S.COMPLETED: frozenset(),
    _S.FAILED: frozenset(),
    _S.REJECTED: frozenset(),
    _S.CANCELLED: frozenset(),
}
TERMINAL: frozenset[RunStatus] = frozenset(s for s, nxt in TRANSITIONS.items() if not nxt)


def check_transition(current: RunStatus, new: RunStatus) -> None:
    if new not in TRANSITIONS[current]:
        raise IllegalTransition(f"{current.value} -> {new.value} is not allowed")

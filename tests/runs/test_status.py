import pytest

from parc.runs.status import TERMINAL, TRANSITIONS, IllegalTransition, RunStatus, check_transition

S = RunStatus


def test_happy_path():
    path = [S.QUEUED, S.VALIDATING, S.RUNNING, S.EXPORTING, S.VERIFYING, S.COMPLETED]
    for a, b in zip(path, path[1:], strict=False):
        check_transition(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (S.QUEUED, S.COMPLETED),
        (S.RUNNING, S.QUEUED),
        (S.RUNNING, S.COMPLETED),
        (S.EXPORTING, S.RUNNING),
        (S.VERIFYING, S.RUNNING),
        (S.QUEUED, S.QUEUED),
    ],
)
def test_illegal_transitions_raise(a, b):
    with pytest.raises(IllegalTransition):
        check_transition(a, b)


def test_terminal_states_cannot_move():
    assert TERMINAL == {S.COMPLETED, S.FAILED, S.REJECTED, S.CANCELLED}
    for t in TERMINAL:
        assert TRANSITIONS[t] == frozenset()
        for other in S:
            with pytest.raises(IllegalTransition):
                check_transition(t, other)

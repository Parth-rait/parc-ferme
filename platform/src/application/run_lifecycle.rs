//! Moves only the execution axis. Assessment and verdict are carried through unchanged.
use crate::domain::runs::{ExecutionStatus, RunStatus};

#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
#[error("execution status cannot move from {from:?} to {to:?}")]
pub struct IllegalTransition {
    pub from: ExecutionStatus,
    pub to: ExecutionStatus,
}

pub fn is_terminal(status: ExecutionStatus) -> bool {
    matches!(
        status,
        ExecutionStatus::Succeeded
            | ExecutionStatus::Failed
            | ExecutionStatus::Cancelled
            | ExecutionStatus::Partial
    )
}

pub fn allowed(from: ExecutionStatus, to: ExecutionStatus) -> bool {
    use ExecutionStatus::*;
    matches!(
        (from, to),
        (Created, Queued)
            | (Created, Cancelled)
            | (Queued, Running)
            | (Queued, Cancelled)
            | (Running, Succeeded)
            | (Running, Failed)
            | (Running, Partial)
            | (Running, Cancelled)
    )
}

pub fn advance_execution(
    status: RunStatus,
    to: ExecutionStatus,
) -> Result<RunStatus, IllegalTransition> {
    if !allowed(status.execution, to) {
        return Err(IllegalTransition {
            from: status.execution,
            to,
        });
    }
    Ok(RunStatus {
        execution: to,
        ..status
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::domain::runs::{Assessment, Verdict};

    fn status(execution: ExecutionStatus) -> RunStatus {
        RunStatus {
            execution,
            assessment: Assessment::Infeasible,
            verdict: Verdict::NotReviewed,
        }
    }

    #[test]
    fn execution_moves_and_other_axes_stay() {
        let next = advance_execution(status(ExecutionStatus::Running), ExecutionStatus::Succeeded)
            .unwrap();
        assert_eq!(next.execution, ExecutionStatus::Succeeded);
        assert_eq!(next.assessment, Assessment::Infeasible);
        assert_eq!(next.verdict, Verdict::NotReviewed);
    }

    #[test]
    fn terminal_states_do_not_move_and_skips_are_refused() {
        assert!(is_terminal(ExecutionStatus::Succeeded));
        assert!(
            advance_execution(status(ExecutionStatus::Succeeded), ExecutionStatus::Running)
                .is_err()
        );
        assert!(
            advance_execution(status(ExecutionStatus::Created), ExecutionStatus::Succeeded)
                .is_err()
        );
    }
}

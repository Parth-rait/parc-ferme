import { useMemo, useState } from "react";
import { evidenceSummary, rowCells } from "../charts";
import { CellTable } from "../components/CellTable";
import { EvidenceTag, ModeTag, Panel } from "../components/Evidence";
import { RunStatus } from "../components/RunStatus";
import { useRun } from "../components/useRun";
import { isStale } from "../stale";
import { auditRequest, auditSide, nextStep, ruleCitations, type AuditSide } from "../fullrace";
import { VERDICT_HELP, VERDICT_ORDER } from "../glossary";
import { VERDICT_WORDING } from "../charts";
import type { DecisionAuditRequest, DecisionAuditResult, Mode } from "../types";
import type { ModeProps } from "./types";
import "./modes.css";

export function FullRaceMode({ client, raceId, cutLap, state, pinned, decisionLap, onDecisionLap }: ModeProps) {
  const total = Number(state.race_laps.figure.value);
  const [hindsightLap, setHindsightLap] = useState<number>(total);
  const call = (body: DecisionAuditRequest, signal: AbortSignal) => client.decisionAudit(body, signal);
  const ante = useRun<DecisionAuditRequest, DecisionAuditResult>("audit-ante", call);
  const post = useRun<DecisionAuditRequest, DecisionAuditResult>("audit-post", call);

  const anteReq = auditRequest(raceId, pinned, decisionLap, cutLap, total);
  const postReq = auditRequest(raceId, pinned, decisionLap, hindsightLap, total);
  // ex_ante is read at the dashboard cut; ex_post at the hindsight lap the person set.
  const staleOf = (r: DecisionAuditRequest | undefined, nowCut: number) =>
    r !== undefined && isStale({ raceId: r.race_id, cut: r.view_lap ?? -1, driver: r.driver, decisionLap: r.decision_lap }, { raceId, cut: nowCut, driver: pinned, decisionLap });

  const citations = useMemo(
    () => [...ruleCitations(ante.run?.result.raw), ...ruleCitations(post.run?.result.raw)],
    [ante.run, post.run],
  );

  return (
    <div className="mode mode-fullrace" data-testid="fullrace">
      <Panel title={`Full race: ${pinned ?? "no driver pinned"}, pit call at lap ${decisionLap}`} testId="fullrace-form">
        <div className="explain" data-testid="fr-explain">
          <p>
            <strong>What this shows.</strong> A check on one driver's pit call, seen two ways in the two panels below. The first is the verdict as it looked
            at the time (<ModeTag mode="ex_ante" />: only what was known at the cut). The second is the verdict with hindsight (<ModeTag mode="ex_post" />:
            what happened afterwards). Hindsight stays locked until you press &ldquo;Reveal hindsight&rdquo;.
          </p>
          <p>
            <strong>The verdict is the model's judgement, not a fact.</strong> A call counts as poor when the model is very sure that another choice would
            have scored clearly more points, and as sound when it is very sure it would not.
          </p>
          <details className="verdict-key" data-testid="fr-verdict-key">
            <summary>
              <span className="vk-label">Verdict key</span>
              {VERDICT_ORDER.map((v) => (
                <span key={v} className={`vk-chip vk-${v}`}>
                  {VERDICT_WORDING[v]}
                </span>
              ))}
              <span className="vk-more">definitions</span>
            </summary>
            <dl className="verdicts" data-testid="fr-verdict-help">
              {VERDICT_ORDER.map((v) => (
                <div key={v}>
                  <dt>{VERDICT_WORDING[v]}</dt>
                  <dd>{VERDICT_HELP[v]}</dd>
                </div>
              ))}
            </dl>
          </details>
        </div>
        <p className="nextstep" data-testid="fr-next">
          {nextStep(pinned, ante.run !== null, post.run !== null)}
        </p>
        <div className="form fr-inputs">
          <label>
            Decision lap{" "}
            <input type="number" min={1} max={total} value={decisionLap} onChange={(e) => onDecisionLap(Number(e.target.value))} data-testid="fr-decision-lap" />
          </label>
          <label>
            Hindsight view lap{" "}
            <input type="number" min={1} max={total} value={hindsightLap} onChange={(e) => setHindsightLap(Number(e.target.value))} data-testid="fr-hindsight-lap" />
          </label>
        </div>
        <p className="small muted">
          Hindsight reads laps after the cut, up to lap {hindsightLap}, and the API works the full verdict out only at the flag (lap {total}). Before that
          the verdict shows as pending.
        </p>
        <div className="row">
          <button onClick={() => anteReq.body && void ante.start(anteReq.body)} disabled={ante.busy || !anteReq.body} data-testid="fr-run-ante" className="primary">
            Audit at the cut (ex_ante)
          </button>
          <button onClick={() => postReq.body && void post.start(postReq.body)} disabled={post.busy || !postReq.body} data-testid="fr-run-post">
            Reveal hindsight (ex_post)
          </button>
        </div>
        {anteReq.problems.length > 0 && (
          <ul className="problems" data-testid="fr-problems">
            {anteReq.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
      </Panel>
      <RunStatus busy={ante.busy} seconds={ante.seconds} error={ante.error} what="The ex_ante audit" onDismiss={ante.clearError} />
      <RunStatus busy={post.busy} seconds={post.seconds} error={post.error} what="The hindsight audit" onDismiss={post.clearError} />
      <div className="sides">
        <Side
          mode="ex_ante"
          heading={`As it looked at the time (ex_ante), view lap ${ante.run?.result.data.cut_lap ?? cutLap}`}
          result={ante.run?.result.data}
          stale={staleOf(ante.run?.body, cutLap)}
          waiting={pinned ? "Not run yet. Choose the pit lap above, then press “Audit at the cut”." : "Not run yet. Pick a car in the timing tower, choose the pit lap, then press “Audit at the cut”."}
        />
        <Side
          mode="ex_post"
          heading={`With hindsight (ex_post), view lap ${post.run?.result.data.cut_lap ?? hindsightLap}`}
          result={post.run?.result.data}
          stale={staleOf(post.run?.body, hindsightLap)}
          waiting={pinned ? "Hindsight is locked. Press “Reveal hindsight” to see how this call looks afterwards." : "Hindsight is locked. Pick a car in the timing tower first, then press “Reveal hindsight”."}
        />
      </div>
      <Panel title="Rule citations" testId="fr-citations">
        {citations.length === 0 ? (
          <p className="muted small" data-testid="fr-no-citations">
            No rule citations in these responses. The audit endpoint carries none; the agent attaches checked citations in a later step, and none are made
            up here.
          </p>
        ) : (
          <ul>
            {citations.map((c) => (
              <li key={c}>
                {c} <EvidenceTag evidence="CITED" />
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

function Side(p: { mode: Mode; heading: string; result: DecisionAuditResult | undefined; stale: boolean; waiting: string }) {
  const side: AuditSide | null = useMemo(() => (p.result ? auditSide(p.result, p.mode) : null), [p.result, p.mode]);
  const cells = useMemo(() => (side ? rowCells(side.rows) : []), [side]);
  return (
    <Panel
      title={p.heading}
      summary={p.result ? { ...evidenceSummary(p.result), modes: [p.mode] } : undefined}
      caveatsOpen
      note={
        side
          ? `Backend ${side.backend}. ${side.verdict ? "The verdict is the model's judgement, scored by the simulator that made the recommendation." : ""}`
          : undefined
      }
      testId={`side-${p.mode}`}
    >
      {!side ? (
        <p className="muted small">{p.waiting}</p>
      ) : (
        <>
          {p.stale && <p className="unavailable" data-testid={`side-${p.mode}-stale`}>This result was read at another cut, driver or decision lap than the one set now. Run it again.</p>}
          {side.status === "unavailable" ? (
            <div className="unavailable big" data-testid={`side-${p.mode}-unavailable`}>
              <strong>Unavailable.</strong> {side.reason ?? "The backend gave no reason."}
            </div>
          ) : (
            <>
              {side.verdict ? (
                <div className={`verdict verdict-${side.verdictCode}`} data-testid={`verdict-${p.mode}`}>
                  <ModeTag mode={p.mode} /> Model's judgement: <strong>{side.verdict}</strong>
                </div>
              ) : null}
              {side.verdictNote && <p className="small muted">{side.verdictNote}</p>}
              <ul className="plain actions">
                {side.actions.map((a) => (
                  <li key={a.label}>
                    <span>{a.label}</span> {a.text} <EvidenceTag evidence={a.evidence} />
                  </li>
                ))}
              </ul>
              {cells.length > 0 ? <CellTable cells={cells} testId={`cells-${p.mode}`} /> : <p className="muted small">No {p.mode} figures in this response.</p>}
              <p className="small">
                {side.priorsDominant.length > 0 && <>Priors dominate: {side.priorsDominant.join(", ")}. </>}
                {side.inventoryUnverified && "Tyre-set inventory is unverified."}
              </p>
            </>
          )}
        </>
      )}
    </Panel>
  );
}

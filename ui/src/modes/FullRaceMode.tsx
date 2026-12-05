import { useMemo, useState } from "react";
import { evidenceSummary, rowCells } from "../charts";
import { CellTable } from "../components/CellTable";
import { EvidenceTag, ModeTag, Panel } from "../components/Evidence";
import { RunStatus } from "../components/RunStatus";
import { useRun } from "../components/useRun";
import { isStale } from "../stale";
import {
  alternatives,
  auditRequest,
  auditSide,
  auditStory,
  caveatLines,
  columnTitle,
  nextStep,
  appliedRule,
  ruleCitations,
  raceRules,
  sideBadge,
  thresholdRow,
  thresholdSummary,
  unavailableExplanation,
  type AuditSide,
} from "../fullrace";
import { VERDICT_HELP, VERDICT_ORDER } from "../glossary";
import { VERDICT_WORDING } from "../charts";
import type { DecisionAuditRequest, DecisionAuditResult, Mode, VerdictCode } from "../types";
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

  const rules = useMemo(
    () => raceRules(ante.run?.result.raw ?? post.run?.result.raw),
    [ante.run, post.run],
  );

  const applied = useMemo(
    () => appliedRule(ante.run?.result.raw ?? post.run?.result.raw),
    [ante.run, post.run],
  );

  const story = auditStory(pinned, decisionLap, ante.run?.result.data, post.run?.result.data);
  const pd = post.run?.result.data;
  const combined: VerdictCode | undefined = pd?.status === "ok" && pd.verdict && pd.verdict !== "pending_hindsight" ? pd.verdict : undefined;
  const caveatSides = [ante.run?.result.data, post.run?.result.data]
    .filter((r): r is DecisionAuditResult => r !== undefined)
    .map((r) => auditSide(r, r === pd ? "ex_post" : "ex_ante"));
  const caveats = [...new Set(caveatSides.flatMap((sd) => caveatLines(sd)))];

  return (
    <div className="mode mode-fullrace" data-testid="fullrace">
      <Panel title={`Full race: ${pinned ?? "no driver pinned"}, pit call at lap ${decisionLap}`} testId="fullrace-form">
        <div className="explain" data-testid="fr-explain">
          <p>
            <strong>What this shows.</strong> One pit call judged twice: once on only what was known at the time (<ModeTag mode="ex_ante" />: what was
            known at the cut), once with hindsight (<ModeTag mode="ex_post" />: what happened afterwards). Hindsight stays locked until you press
            &ldquo;Reveal hindsight&rdquo;. Put together they give the model's verdict, which is its judgement, not a fact.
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
      <section className="fr-headline" data-testid="fr-headline">
        <h3 className="fr-decision" data-testid="fr-decision">{story.decision}</h3>
        <p className="fr-sentence" data-testid="fr-sentence">{story.sentence}</p>
        {story.verdictCode && story.verdictWord && (
          <span className={`fr-badge fr-badge-${story.verdictCode}`} data-testid="fr-final-verdict">
            Model's verdict: {story.verdictWord}
          </span>
        )}
      </section>
      <div className="sides fr-sides">
        <Side
          mode="ex_ante"
          heading={columnTitle("ex_ante", ante.run?.result.data.cut_lap ?? cutLap)}
          result={ante.run?.result.data}
          verdict={combined}
          decisionLap={decisionLap}
          viewLap={cutLap}
          stale={staleOf(ante.run?.body, cutLap)}
          waiting={pinned ? "Not run yet. Choose the pit lap above, then press “Audit at the cut”." : "Not run yet. Pick a car in the timing tower, choose the pit lap, then press “Audit at the cut”."}
        />
        <Side
          mode="ex_post"
          heading={columnTitle("ex_post", post.run?.result.data.cut_lap ?? hindsightLap)}
          result={post.run?.result.data}
          verdict={combined}
          decisionLap={decisionLap}
          viewLap={hindsightLap}
          stale={staleOf(post.run?.body, hindsightLap)}
          waiting={pinned ? "Hindsight is locked. Press “Reveal hindsight” to see how this call looks afterwards." : "Hindsight is locked. Pick a car in the timing tower first, then press “Reveal hindsight”."}
        />
      </div>
      <Panel title="Rules" testId="fr-citations">
        {applied === null && citations.length === 0 && rules.length === 0 ? (
          <p className="muted small" data-testid="fr-no-citations">
            No rule file for this race.
          </p>
        ) : (
          <>
            {applied && (
              <p data-testid="fr-applied">
                {applied.text} <EvidenceTag evidence={applied.evidence} />
                {applied.matchNote && <span className="muted small"> {applied.matchNote}</span>}
              </p>
            )}
            <ul>
              {rules.map((r) => (
                <li key={r.key} data-testid="fr-rule">
                  {r.label}: {r.value} <EvidenceTag evidence={r.evidence} />{" "}
                  <strong className="small">{r.usedByAudit ? "used in this verdict" : "for reference"}</strong>{" "}
                  <span className="muted small">{r.basis}</span>
                </li>
              ))}
              {citations.map((c) => (
                <li key={c}>
                  {c} <EvidenceTag evidence="CITED" />
                </li>
              ))}
            </ul>
          </>
        )}
      </Panel>
      <details className="fr-caveats" data-testid="fr-caveats">
        <summary>Caveats and limits ({caveats.length})</summary>
        {caveats.length === 0 ? (
          <p className="muted small">None yet: run an audit.</p>
        ) : (
          <ul>
            {caveats.map((c) => (
              <li key={c} className="small">{c}</li>
            ))}
          </ul>
        )}
      </details>
    </div>
  );
}

function Side(p: {
  mode: Mode;
  heading: string;
  result: DecisionAuditResult | undefined;
  verdict: VerdictCode | undefined;
  decisionLap: number;
  viewLap: number;
  stale: boolean;
  waiting: string;
}) {
  const side: AuditSide | null = useMemo(() => (p.result ? auditSide(p.result, p.mode) : null), [p.result, p.mode]);
  const cells = useMemo(() => (side ? rowCells(side.rows) : []), [side]);
  const badge = sideBadge(p.verdict, p.mode, side !== null && side.status === "ok", p.result?.ex_ante_judgement);
  const alts = side && side.status === "ok" ? alternatives(side) : [];
  const thr = side && side.status === "ok" ? thresholdRow(p.result) : null;
  const thrSummary = thresholdSummary(thr);
  return (
    <Panel
      title={p.heading}
      summary={p.result ? { ...evidenceSummary(p.result), modes: [p.mode] } : undefined}
      testId={`side-${p.mode}`}
    >
      {!side ? (
        <p className="muted small">{p.waiting}</p>
      ) : (
        <>
          {p.stale && <p className="unavailable" data-testid={`side-${p.mode}-stale`}>This result was read at another cut, driver or decision lap than the one set now. Run it again.</p>}
          {side.status === "unavailable" ? (
            <div className="unavailable big" data-testid={`side-${p.mode}-unavailable`}>
              <strong>Unavailable.</strong> {unavailableExplanation(side.reason, p.decisionLap, p.viewLap)}
            </div>
          ) : (
            <>
              <div className={`fr-badge fr-badge-${badge.tone}`} data-testid={`verdict-${p.mode}`}>
                <ModeTag mode={p.mode} /> {badge.text}
              </div>
              {thr && thrSummary && (
                <div className="fr-th" data-testid={`fr-th-${p.mode}`}>
                  <p className="small muted fr-th-q">How firm is this verdict?</p>
                  <ul className="fr-th-chips">
                    {thr.map((c) => (
                      <li key={c.threshold} className={`vk-chip vk-${c.verdict} fr-th-chip`}>
                        {c.text} <EvidenceTag evidence={c.evidence} />
                      </li>
                    ))}
                  </ul>
                  <p className="small fr-th-summary" data-testid={`fr-th-summary-${p.mode}`}>{thrSummary}</p>
                </div>
              )}
              {side.verdictNote && <p className="small muted">{side.verdictNote}</p>}
              {cells.length > 0 ? <CellTable cells={cells} testId={`cells-${p.mode}`} /> : <p className="muted small">No {p.mode} figures in this response.</p>}
              {alts.length > 0 && (
                <ul className="plain actions fr-alts" data-testid={`alts-${p.mode}`}>
                  {alts.map((a) => (
                    <li key={a.label}>
                      <span>{a.label}</span> {a.text} <EvidenceTag evidence={a.evidence} /> <ModeTag mode={p.mode} />
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </>
      )}
    </Panel>
  );
}

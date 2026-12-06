import type { AskView } from "../ask";
import type { Evidence, Mode } from "../types";
import { EvidenceTag, ModeTag } from "./Evidence";

/** What stands behind an Ask answer, folded away until it is opened: the figures with their evidence labels
 * and modes, the notes and caveats the API wrote, the citations, and how the answer was made. The answer
 * itself (the plain verdict and its short explanation) is shown above, never inside. `prefix` names the
 * test ids (`<prefix>-evidence`, `-figures`, `-notes`, `-citations`, `-how`). */
export function AskEvidence({ v, prefix, open = false }: { v: AskView; prefix: string; open?: boolean }) {
  const hasHow = v.how.route !== null || v.how.tools.length > 0 || v.how.policyLog.length > 0;
  if (v.figures.length === 0 && v.citations.length === 0 && v.evidenceNotes.length === 0 && !hasHow) return null;
  const labels = [...new Set(v.figures.map((f) => f.evidence).filter((e): e is Evidence => e !== undefined))];
  const modes = [...new Set(v.figures.map((f) => f.mode).filter((m): m is Mode => m !== undefined))];
  const noted = v.evidenceNotes.join(" ");
  const caveats = [...new Set(v.figures.map((f) => f.caveat).filter((c): c is string => c !== null))].filter((c) => !noted.includes(c));
  const unlabelled = v.figures.filter((f) => f.evidence === undefined).length;
  return (
    <details className="ask-evidence" open={open} data-testid={`${prefix}-evidence`}>
      <summary>{v.evidenceSummary}</summary>
      {labels.length + modes.length > 0 && (
        <p className="ask-tags">
          {labels.map((e) => (
            <EvidenceTag key={e} evidence={e} />
          ))}
          {modes.map((m) => (
            <ModeTag key={m} mode={m} />
          ))}
        </p>
      )}
      {unlabelled > 0 && <div className="unavailable">{unlabelled} figure(s) arrived without an evidence label.</div>}
      {v.figures.length > 0 && (
        <table className="plain" data-testid={`${prefix}-figures`}>
          <tbody>
            {v.figures.map((f, i) => (
              <tr key={i} title={f.caveat ?? undefined}>
                <td>{f.label}</td>
                <td>
                  {f.value} {f.unit}
                </td>
                <td>
                  <EvidenceTag evidence={f.evidence} />
                  <ModeTag mode={f.mode} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {caveats.length > 0 && (
        <ul className="plain small muted" data-testid={`${prefix}-caveats`}>
          {caveats.map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      )}
      {v.evidenceNotes.length > 0 && (
        <ul className="plain small" data-testid={`${prefix}-notes`}>
          {v.evidenceNotes.map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      )}
      {v.citations.length > 0 && (
        <ul className="plain small" data-testid={`${prefix}-citations`}>
          {v.citations.map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      )}
      {hasHow && (
        <details data-testid={`${prefix}-how`}>
          <summary>How this was answered</summary>
          <ul className="plain small">
            {v.how.route && <li>Route: {v.how.route}</li>}
            {v.how.latency && <li>Latency: {v.how.latency}</li>}
            {v.how.cost && <li>Cost: {v.how.cost}</li>}
            {v.how.tools.map((t, i) => (
              <li key={i}>
                Tool {t.tool} {t.args} &middot; {t.status}
                {t.detail ? ` (${t.detail})` : ""}
              </li>
            ))}
            {v.how.policyLog.map((l, i) => (
              <li key={`p${i}`}>Policy: {l}</li>
            ))}
          </ul>
        </details>
      )}
    </details>
  );
}

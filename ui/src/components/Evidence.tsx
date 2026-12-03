import type { ReactNode } from "react";
import type { EvidenceSummary } from "../charts";
import type { Evidence, Mode } from "../types";

/** The evidence label of a figure: always shown as the API's word. */
export function EvidenceTag({ evidence }: { evidence: Evidence | undefined }) {
  if (!evidence) return <span className="tag tag-missing" title="The API sent this number without an evidence label">UNLABELLED</span>;
  return <span className={`tag tag-${evidence}`}>{evidence}</span>;
}

export function ModeTag({ mode }: { mode: Mode | undefined }) {
  if (!mode) return null;
  return <span className="tag tag-mode">{mode}</span>;
}

/** A panel with the evidence tags and mode in its header and the caveats in its footer. */
export function Panel(props: {
  title: string;
  summary?: EvidenceSummary;
  note?: ReactNode;
  caveatsOpen?: boolean;
  children: ReactNode;
  testId?: string;
}) {
  const s = props.summary;
  return (
    <section className="panel" data-testid={props.testId}>
      <header className="panel-head">
        <h3>{props.title}</h3>
        {s && (
          <span className="tags">
            {s.evidence.map((e) => (
              <EvidenceTag key={e} evidence={e} />
            ))}
            {s.modes.map((m) => (
              <ModeTag key={m} mode={m} />
            ))}
          </span>
        )}
      </header>
      <div className="panel-body">{props.children}</div>
      {(s || props.note) && (
        <footer className="panel-foot">
          {props.note && <p className="note">{props.note}</p>}
          {s && s.caveats.length > 0 && (
            <details open={props.caveatsOpen}>
              <summary>
                Caveats ({s.caveats.length}) &middot; evidence {s.evidence.join(", ") || "none"} &middot; mode{" "}
                {s.modes.join(", ") || "none"}
              </summary>
              <ul>
                {s.caveats.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </details>
          )}
        </footer>
      )}
    </section>
  );
}

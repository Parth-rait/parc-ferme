import { useState, type ReactNode } from "react";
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

export type PanelAccent = "live" | "data" | "model";

/** A panel with the evidence tags and mode in its header and the caveats in its footer. With `collapsible` it is a
 * section bar instead: a closed bar draws nothing inside (a chart needs a width), `index` is its small numeral and
 * `accent` its tick (live = raspberry, data = periwinkle, model = satin). */
export function Panel(props: {
  title: string;
  summary?: EvidenceSummary;
  note?: ReactNode;
  caveatsOpen?: boolean;
  children: ReactNode;
  testId?: string;
  collapsible?: boolean;
  defaultOpen?: boolean;
  index?: string;
  accent?: PanelAccent;
}) {
  const s = props.summary;
  const [open, setOpen] = useState(props.defaultOpen ?? true);
  const tags = s && (
    <span className={props.collapsible ? "bar-tags" : "tags"}>
      {s.evidence.map((e) => (
        <EvidenceTag key={e} evidence={e} />
      ))}
      {s.modes.map((m) => (
        <ModeTag key={m} mode={m} />
      ))}
    </span>
  );
  const foot = (s || props.note) && (
    <footer className={props.collapsible ? "bar-note" : "panel-foot"}>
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
  );
  if (props.collapsible) {
    return (
      <details className={`bar ${props.accent ?? "data"}`} open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid={props.testId}>
        <summary>
          {props.index && <span className="bar-idx">{props.index}</span>}
          <span>{props.title}</span>
          {tags}
        </summary>
        {open && (
          <div className="bar-b">
            {props.children}
            {foot}
          </div>
        )}
      </details>
    );
  }
  return (
    <section className="panel" data-testid={props.testId}>
      <header className="panel-head">
        <h3>{props.title}</h3>
        {tags}
      </header>
      <div className="panel-body">{props.children}</div>
      {foot}
    </section>
  );
}

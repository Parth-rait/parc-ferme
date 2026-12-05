import { useState, type ReactNode } from "react";
import { GLOSSARY, HELP_SECTIONS } from "../glossary";
import { EvidenceTag, ModeTag } from "./Evidence";
import type { Evidence, Mode } from "../types";

/** A small round chip in a driver's colour (the key to its lines and dots). */
export function ColourChip({ colour, label }: { colour: string | undefined; label?: string }) {
  return <span className="colour-chip" style={{ background: colour ?? "var(--grey)" }} title={label} aria-hidden="true" />;
}

/** A closed-by-default section. Its children are not drawn until it is opened (a chart needs a width). */
export function Collapsible(props: { title: string; hint?: string; children: ReactNode; testId?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="collapsible" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid={props.testId}>
      <summary>
        <strong>{props.title}</strong>
        {props.hint && <span className="muted small"> &middot; {props.hint}</span>}
      </summary>
      {open && <div className="collapsible-body">{props.children}</div>}
    </details>
  );
}

const EVIDENCE_TERMS = new Set(["MEASURED", "INFERRED", "MODELLED", "CITED", "ASSUMED"]);
const MODE_TERMS = new Set(["ex_ante", "ex_post"]);

/** "What do these terms mean?": each term with its plain meaning, also as a tooltip on the term. */
export function Glossary() {
  return (
    <details className="glossary" data-testid="glossary">
      <summary>What do these terms mean?</summary>
      <dl>
        {GLOSSARY.map((g) => (
          <div key={g.term} className="gloss-row">
            <dt title={g.plain}>
              {EVIDENCE_TERMS.has(g.term) ? <EvidenceTag evidence={g.term as Evidence} /> : MODE_TERMS.has(g.term) ? <ModeTag mode={g.term as Mode} /> : g.term}
            </dt>
            <dd>{g.plain}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

/** The "How to read this" panel opened from the top bar. */
export function HelpPanel({ onClose }: { onClose: () => void }) {
  return (
    <section className="helppanel glass" data-testid="help-panel" aria-label="How to read this">
      <div className="helphead">
        <h3>How to read this</h3>
        <button onClick={onClose} data-testid="help-close">
          Close
        </button>
      </div>
      <div className="helpgrid">
        {HELP_SECTIONS.map((s) => (
          <div key={s.title}>
            <h4>{s.title}</h4>
            <p>{s.body}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

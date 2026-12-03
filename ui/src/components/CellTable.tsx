import type { Cell } from "../charts";
import { EvidenceTag, ModeTag } from "./Evidence";

/** Labelled numbers: each row has its value, its evidence label, its mode and its own caveat text beside it. */
export function CellTable({ cells, testId }: { cells: Cell[]; testId?: string }) {
  return (
    <table className="plain cells" data-testid={testId}>
      <tbody>
        {cells.map((c) => (
          <tr key={c.key}>
            <td>{c.label}</td>
            <td className="num">{c.text}</td>
            <td className="tagcol">
              <EvidenceTag evidence={c.evidence} />
              <ModeTag mode={c.mode} />
            </td>
            <td className="caveatcol">
              {c.caveat ? (
                <details>
                  <summary>caveat</summary>
                  <span className="small">{c.caveat}</span>
                </details>
              ) : (
                <span className="muted small">no caveat</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

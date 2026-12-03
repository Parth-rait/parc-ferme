import type { ApiClient } from "../api";
import type { RaceState } from "../types";

export type ModeId = "replay" | "whatif" | "compare" | "fullrace";

export const MODE_LIST: { id: ModeId; label: string }[] = [
  { id: "replay", label: "Replay" },
  { id: "whatif", label: "What-If" },
  { id: "compare", label: "Compare Laps" },
  { id: "fullrace", label: "Full Race" },
];

/** What every mode's centre component receives. The next modes add their own panels to
 * `src/modes/` and register in `MODE_VIEWS` (src/modes/index.tsx); the shell does not change. */
export interface ModeProps {
  client: ApiClient;
  raceId: string;
  /** The cut the displayed `state` was read at (the knowledge cut shown in the curtain). */
  cutLap: number;
  state: RaceState;
  pinned: string | null;
  onPin: (driver: string | null) => void;
  /** The decision lap shared with the timing tower's "Judge pit call" and the auditor. */
  decisionLap: number;
  onDecisionLap: (n: number) => void;
  setMode: (mode: ModeId) => void;
}

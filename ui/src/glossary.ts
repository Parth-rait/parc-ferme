// Plain-English help text. Static words only: no number is stated here (invariant 1), and every
// definition follows what the API returns (src/parc/mcp/views.py, src/parc/strategy/protocol.py).

import type { VerdictCode } from "./types";

export interface GlossaryEntry {
  term: string;
  plain: string;
}

export const GLOSSARY: GlossaryEntry[] = [
  {
    term: "Cut",
    plain:
      "The lap the replay is paused at. The dashboard may only use what was known by the end of that lap: nothing after it is read, drawn or used in a judgement, so the picture is the same whatever happened later. Move the lap slider to move the cut.",
  },
  {
    term: "Sector",
    plain:
      "The timing system splits each lap into three parts, Sector 1, 2 and 3. A sector time is how long the car took for that part of the lap. It is read straight from the timing data.",
  },
  {
    term: "Speed trap",
    plain:
      "The car's speed in km/h at a fixed point on the circuit. The data has four: intermediate 1, intermediate 2, the finish line, and the main speed trap. Read straight from the timing data.",
  },
  {
    term: "Zone",
    plain:
      "A named stretch of the circuit, such as a corner or a straight, fixed for each circuit. The zone time is how long the car spent in it, added up from the car's data samples, so it is accurate to about one sample. It depends on the estimated distance along the lap, so it is inferred, not measured.",
  },
  {
    term: "Elapsed time",
    plain:
      "The time since the lap started, at each point along the lap. Plotting it for two laps shows where one lap pulled ahead or fell behind the other. The distance along the lap is itself an estimate.",
  },
  {
    term: "MEASURED",
    plain: "Read straight from the recorded timing or car data, for example a lap time or a sector time.",
  },
  {
    term: "INFERRED",
    plain: "Worked out in code from measured data by a stated rule, for example running order, tyre age or distance along the lap. It always comes with a caveat.",
  },
  {
    term: "MODELLED",
    plain: "Produced by the simulator, for example expected points. It is the model's estimate, not something that happened.",
  },
  {
    term: "CITED",
    plain: "Taken from a named source, such as an FIA regulation, and shown with that source.",
  },
  {
    term: "ASSUMED",
    plain: "A chosen input with no source, such as a threshold. It is a stated assumption, not a finding.",
  },
  {
    term: "ex_ante",
    plain:
      "What was known at the time of the decision, at the cut. It is the same whatever happens afterwards.",
  },
  {
    term: "ex_post",
    plain:
      "With hindsight: it also looks at what happened after the decision, which is only possible once the race is over. It is never mixed into an ex_ante figure.",
  },
];

/** The verdict names are the strategy package's (src/parc/strategy/protocol.py, "Verdict mapping"). */
export const VERDICT_ORDER: VerdictCode[] = ["good_call", "unlucky", "lucky", "mistake", "too_close_to_call", "pending_hindsight"];

export const VERDICT_HELP: Record<VerdictCode, string> = {
  good_call: "The call looked sound when it was made, and it still looks sound with hindsight.",
  unlucky: "The call looked sound when it was made, but with hindsight it turned out poor.",
  lucky: "The call looked poor when it was made, but with hindsight it turned out fine.",
  mistake: "The call looked poor when it was made, and it still looks poor with hindsight.",
  too_close_to_call: "The model is not confident either way on one or both views, so it does not call it.",
  pending_hindsight: "The hindsight half has not been worked out yet, so there is no full verdict.",
};

export interface HelpSection {
  title: string;
  body: string;
}

/** The "How to read this" panel. Short on purpose. */
export const HELP_SECTIONS: HelpSection[] = [
  {
    title: "The cut",
    body: "The knowledge-cut line at the top left, with its red dot, shows the lap the knowledge is cut at. Everything on screen is what was known by the end of that lap, and nothing later. Drag the lap slider or press Play to move it. The laps after the cut are greyed out on the charts.",
  },
  {
    title: "Timing tower (left)",
    body: "One row per car. Pos is the running order. Gap is the time behind the leader. Last lap is the car's most recent lap time. Tyre is the compound in use, and Age is how many laps it has done. Stops is the number of pit stops so far. Click a row to pin that car: it is then highlighted on every chart.",
  },
  {
    title: "Colours",
    body: "Each car has its own colour, the same on the map, the gap chart and the traces. The colours are only there to tell cars apart: they are not team colours. Lines are also labelled with the car's code.",
  },
  {
    title: "Grey and struck through",
    body: "A row that is grey and struck through is a car that has retired. A chart area that is greyed is after the cut, so it is not known yet. A car shown as 'on lap N' has not finished a lap yet.",
  },
  {
    title: "Map and gap chart",
    body: "The map shows where each car was at the cut, on an outline drawn from one lap of position data (not an official map). The gap chart shows each car's time behind the leader lap by lap, up to the cut, the leader's 0 s at the top: a line going down is a car losing time to the leader. While Play runs, each line grows toward the current lap's point in step with the lap clock.",
  },
  {
    title: "Tags on every number",
    body: "Each number has a tag saying where it comes from (MEASURED, INFERRED, MODELLED, CITED or ASSUMED) and whether it is ex_ante or ex_post. Open the 'What do these terms mean?' list in Compare Laps for what each means. Verdicts are the model's judgement, not facts.",
  },
];

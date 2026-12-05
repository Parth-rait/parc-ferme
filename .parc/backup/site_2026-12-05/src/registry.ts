// The site's content and evidence registry. Every entry says what it is, how far along it is, and where in the
// repository the claim comes from. The site computes no numbers and shows none that a source here does not hold.

export type Status = "live" | "accepted" | "in-progress" | "experimental" | "planned" | "pending-docs" | "completed";

export type Visual = "line" | "trace" | "graph" | "bars" | "machine" | "timeline" | "films" | "helix";

export interface Entry {
  slug: string;
  index: string; // "01"
  title: string;
  kicker: string; // small line above the title on the card
  group: "section" | "case" | "workshop";
  status: Status;
  tint: "teal" | "amber" | "green" | "violet" | "steel" | "rose";
  visual: Visual;
  summary: string;
  body: string[];
  facts?: [string, string][]; // label, value — values only from the named source
  links?: { label: string; href: string; note?: string }[];
  source: string; // where in the repo this comes from
  provenance: "MEASURED" | "MODELLED" | "ILLUSTRATIVE" | "DOCUMENTED";
}

export const STATUS_LABEL: Record<Status, string> = {
  live: "Runs today",
  accepted: "Gate accepted",
  "in-progress": "In progress",
  experimental: "Experimental",
  planned: "Planned",
  "pending-docs": "Awaiting real architecture",
  completed: "Completed",
};

export const ENTRIES: Entry[] = [
  {
    slug: "the-world",
    index: "01",
    title: "The World",
    kicker: "Experience",
    group: "section",
    status: "live",
    tint: "teal",
    visual: "line",
    summary: "A full-physics simulated 2026 season you can drive: cars, circuits and race weekends.",
    body: [
      "The World is a fork of the open-source LibreCorsa simulator, pinned at commit 70b4bf7, with 500 Hz vehicle dynamics running in the browser.",
      "Parc Fermé adds the 2026 rules, a race weekend, a 12-car field and exports the Lab can read. Real team names and colours appear only as a display layer; field data keeps fictional names.",
      "It stays a separately deployable application. This page links to it rather than absorbing it.",
    ],
    facts: [
      ["Upstream", "LibreCorsa @ 70b4bf7"],
      ["Field size", "12 cars (owner decision, 26 Nov 2026)"],
      ["Location", "world/"],
    ],
    links: [{ label: "Launch the World", href: "http://localhost:3000", note: "start it first: npm run dev in world/" }],
    source: "README.md · CLAUDE.md · .parc/build_state.json",
    provenance: "DOCUMENTED",
  },
  {
    slug: "the-machine",
    index: "02",
    title: "The Machine",
    kicker: "Understand",
    group: "section",
    status: "live",
    tint: "steel",
    visual: "machine",
    summary: "An interactive car: aero mode, load transfer, power unit, battery and brakes around one lap.",
    body: [
      "mech-v0 is the first, deliberately simple mechanical model, built so the mechanics can be understood before any rigorous model exists.",
      "It is a point mass on a fixed line with one isotropic grip coefficient, constant aero per mode and an invented flat circuit. Every simplification is named, and a later version replaces it with World physics or a calibrated Lab model.",
      "Illustrative only. No number from this model is a Parc Fermé figure.",
    ],
    facts: [
      ["Version", "mech-v0 (baseline)"],
      ["Origin", "ASSUMED"],
      ["Retired at", "W8, when the viewer reads stored run traces"],
    ],
    links: [{ label: "Open the car viewer", href: "/apps/machine/f1-car.html" }],
    source: "web/baseline/mech-v0/BASELINE.json",
    provenance: "ILLUSTRATIVE",
  },
  {
    slug: "the-laboratory",
    index: "03",
    title: "The Laboratory",
    kicker: "Experiment",
    group: "section",
    status: "live",
    tint: "violet",
    visual: "trace",
    summary: "The mathematics: quasi-steady laps, ideal driver, energy deployment and race strategy.",
    body: [
      "The Lab (src/parc/lab) optimises against the World. It holds the 2026 ERS rules, a battery ledger, the g-g-v envelope contract, a fixed-line quasi-steady solver, an ideal-driver transcription, an energy optimal-control problem, a pace model and a seeded race model.",
      "Until the World is connected, everything runs on synthetic inputs and is labelled SYNTHETIC_DEMO_ONLY.",
    ],
    facts: [
      ["Implemented", "rules · powertrain · envelope · qss · energy_ocp · pace"],
      ["Prototype", "ideal_driver · free_trajectory"],
      ["Baseline", "race"],
    ],
    source: "docs/IMPLEMENTATION_STATUS.md",
    provenance: "DOCUMENTED",
  },
  {
    slug: "the-simulation",
    index: "04",
    title: "The Simulation",
    kicker: "Investigate",
    group: "section",
    status: "in-progress",
    tint: "amber",
    visual: "bars",
    summary: "Race runs, AI behaviour, HPC race generation and the comparison between engines.",
    body: [
      "One run platform carries every engine: World races, Lab surrogates and their comparison. HPC is used at W6 for race-corpus generation, scheduled through Slurm.",
      "Every simulated figure is MODELLED and carries the caveat of its origin. A race explorer with recorded-run replay comes first; live telemetry is a planned capability, not a running one.",
    ],
    facts: [
      ["HPC", "W6 only, Slurm (owner decision, 26 Nov 2026)"],
      ["Live telemetry", "Planned — interfaces only, no networking"],
    ],
    source: "PLAN.md W6 · .parc/build_state.json",
    provenance: "DOCUMENTED",
  },
  {
    slug: "the-workshop",
    index: "05",
    title: "The Workshop",
    kicker: "How it was built",
    group: "section",
    status: "pending-docs",
    tint: "green",
    visual: "graph",
    summary: "Meridian, agent swarms, compute and verification: the engineering process itself.",
    body: [
      "The Workshop documents how Parc Fermé was built: how context persists across long tasks, how development agents divide work, how HPC jobs are scheduled, and how claims are verified before anyone believes them.",
      "Five systems: Meridian (context and memory), Swarm (orchestration), Agents (the engineering workforce), Compute (execution) and Verification (discipline).",
      "These are presentation categories. Module boundaries, memory flow and the agent lifecycle will be drawn from the real implementation once documented. Nothing here is invented to look impressive.",
    ],
    source: "Workshop proposal · awaiting Meridian architecture notes",
    provenance: "ILLUSTRATIVE",
  },
  {
    slug: "the-films",
    index: "06",
    title: "The Films",
    kicker: "Watch",
    group: "section",
    status: "planned",
    tint: "rose",
    visual: "films",
    summary: "Engineering documentaries in which the physics controls the motion.",
    body: [
      "Three rules: the physics controls the motion; the visual style can be creative; every technical film carries provenance — measured, modelled, inferred, assumed or illustrative.",
      "First three: how an F1 car works; how an F1 car uses energy; why our AI cars crash.",
      "Every film gets a page here with chapters, the relevant equations and an interactive model underneath.",
    ],
    source: "Films proposal",
    provenance: "ILLUSTRATIVE",
  },

  // —— Research archive: engineering case studies ——
  {
    slug: "w3-ai-crashes",
    index: "W3",
    title: "Why do our AI drivers crash?",
    kicker: "Case study",
    group: "case",
    status: "experimental",
    tint: "amber",
    visual: "trace",
    summary: "A side-by-side, high-speed incident, a startle-response hypothesis and a racecraft parameter search.",
    body: [
      "Problem: too many incidents and off-track events in 12-car races. A tick-by-tick trace of a high-speed side-by-side interaction points to a startle reaction as a possible mechanism.",
      "Experiment: a cross-entropy search over following distance, overtaking timing, attack push and braking margin, trained on eight seeds and tested on six unseen seeds and Monza.",
      "Evaluation will report contacts, spins, retirements and pace separately against the standard AI. No conclusion is shown until held-out results exist.",
    ],
    facts: [
      ["Method", "Cross-entropy policy parameter search (not PPO)"],
      ["Held-out", "6 unseen seeds + Monza"],
      ["Result", "Pending held-out evaluation"],
    ],
    source: ".parc/handoff/W3_* · project notes",
    provenance: "DOCUMENTED",
  },
  {
    slug: "w6-strategy-learner",
    index: "W6",
    title: "Teaching an agent race strategy",
    kicker: "Experiment",
    group: "case",
    status: "experimental",
    tint: "violet",
    visual: "bars",
    summary: "Q-learning and REINFORCE learning pit decisions on the synthetic Lab race, compared with an oracle.",
    body: [
      "The agent chooses to stay out or pit for a compound, on the simplified Lab race model. It is a strategy learner, not an agent that drives the 3D car.",
      "Learned decisions are compared with the W6 mathematical oracle and evaluated on unseen races.",
    ],
    facts: [
      ["Learners", "Q-learning · REINFORCE"],
      ["Environment", "Synthetic Lab race model"],
      ["Result", "Pending — jobs queued"],
    ],
    source: "project notes",
    provenance: "DOCUMENTED",
  },
  {
    slug: "apex-sampling-bias",
    index: "05",
    title: "Apex sampling bias",
    kicker: "Investigation",
    group: "case",
    status: "completed",
    tint: "teal",
    visual: "trace",
    summary: "What a telemetry stream sampled at about 3.7 Hz does to the minimum speed you read at an apex.",
    body: [
      "Sampling at about 3.7 Hz rarely lands on the true apex, so a minimum-speed reading is biased upward. The investigation records how large that effect is and what it means for anything fitted on apex speeds.",
    ],
    source: "docs/investigations/05-apex-sampling-bias.md",
    provenance: "DOCUMENTED",
  },
  {
    slug: "qss-integrator",
    index: "QSS",
    title: "The solver the documents didn't describe",
    kicker: "Review finding",
    group: "case",
    status: "in-progress",
    tint: "steel",
    visual: "line",
    summary: "The documents described explicit Heun at 1 m; the code solves an implicit trapezoidal step by bisection.",
    body: [
      "An external review found that the quasi-steady solver's documentation and its code disagree on the integration scheme and step length.",
      "The code was kept; a grid-convergence test was added and tightened to the plan's tolerance. The documentation fix waits for the owner.",
    ],
    source: "docs/IMPLEMENTATION_STATUS.md · .parc/build_state.json (W0-b2)",
    provenance: "DOCUMENTED",
  },
  {
    slug: "wind-tunnel-case",
    index: "04",
    title: "What a wind-tunnel case can tell us",
    kicker: "Investigation",
    group: "case",
    status: "completed",
    tint: "green",
    visual: "helix",
    summary: "What the Inductiva wind-tunnel case computes, and whether it can inform this project.",
    body: [
      "An assessment of a public CFD case: what it computes, under which assumptions, and which of its outputs could responsibly inform a project that does not run CFD itself.",
    ],
    source: "docs/investigations/04-wind-tunnel-case.md",
    provenance: "DOCUMENTED",
  },
  {
    slug: "wear-fuel",
    index: "02",
    title: "Separating tyre wear from fuel",
    kicker: "Investigation",
    group: "case",
    status: "completed",
    tint: "rose",
    visual: "trace",
    summary: "How quickly wear and fuel effects separate, and what a pre-stop recommendation can carry.",
    body: [
      "Both make a car faster or slower lap by lap, in opposite directions. This investigation asks how many laps it takes before the two can be told apart, and what that means for a recommendation made before the first stop.",
    ],
    source: "docs/investigations/02-wear-fuel-separation.md",
    provenance: "DOCUMENTED",
  },

  // —— The Workshop ——
  {
    slug: "flight-recorder",
    index: "FR",
    title: "Project Flight Recorder",
    kicker: "Timeline",
    group: "workshop",
    status: "in-progress",
    tint: "teal",
    visual: "timeline",
    summary: "One chronological record of the build, gate by gate, with the evidence behind each.",
    body: [
      "Each entry opens an evidence page: what was attempted, which agents worked on it, the code changes, test verdicts, failures and decisions. Unverified agent claims are never recorded as facts.",
    ],
    source: ".parc/gates/*.json · .parc/build_state.json",
    provenance: "DOCUMENTED",
  },
  {
    slug: "meridian",
    index: "M",
    title: "Meridian",
    kicker: "The brain",
    group: "workshop",
    status: "pending-docs",
    tint: "violet",
    visual: "graph",
    summary: "The context and memory system that keeps long engineering tasks continuous.",
    body: [
      "What problem Meridian solves, why ordinary context windows were not enough, how memory is stored and retrieved, how outdated information is handled, and how a task picks up the context it needs.",
      "The diagram here is a conceptual placeholder. It will be replaced with Meridian's real modules, memory hierarchy and data flow.",
    ],
    source: "Awaiting architecture notes",
    provenance: "ILLUSTRATIVE",
  },
  {
    slug: "swarm",
    index: "S",
    title: "Swarm",
    kicker: "Orchestration",
    group: "workshop",
    status: "pending-docs",
    tint: "green",
    visual: "graph",
    summary: "How development agents divide work: an orchestrator, specialist builders and a review gate.",
    body: [
      "Four kinds of agent appear in this project and must never be conflated: development agents that build Parc Fermé; simulation agents that drive the virtual cars; learning agents that learn racecraft or strategy; verification agents that check claims.",
      "The swarm map shown is an illustrative reconstruction of documented experiments, not a verified map of the orchestration.",
    ],
    source: "Workshop proposal",
    provenance: "ILLUSTRATIVE",
  },
];

export const TIMELINE: { phase: string; title: string; date: string; status: Status; note: string }[] = [
  { phase: "W0", title: "Repository, fork and reproducible execution", date: "26 Nov 2026", status: "accepted", note: "Passed with owner-accepted exceptions" },
  { phase: "W1", title: "World source audit and export contract", date: "1 Dec 2026", status: "accepted", note: "Accepted; commit SHA for the owner to record" },
  { phase: "W2", title: "Rule-correct 2026 vehicle and energy", date: "1 Dec 2026", status: "in-progress", note: "Ready for owner acceptance" },
  { phase: "W3", title: "Full race weekend and a 12-car World", date: "—", status: "in-progress", note: "Handoffs S1 and S2 in .parc/handoff" },
  { phase: "W4", title: "F1 track packs and geometry", date: "—", status: "planned", note: "Not yet gated" },
  { phase: "W5", title: "Ideal driver and control optimisation", date: "—", status: "planned", note: "Not yet gated" },
  { phase: "W6", title: "Pace model, strategy search and regret", date: "—", status: "planned", note: "Not yet gated" },
  { phase: "W7", title: "Multi-lap tyre, energy and driving style", date: "—", status: "planned", note: "Not yet gated" },
  { phase: "W8", title: "Agents, strategy cockpit and World viewer", date: "—", status: "planned", note: "Not yet gated" },
  { phase: "W9", title: "Sim-versus-real and the Track A bridge", date: "—", status: "planned", note: "Not yet gated" },
];

export const FILTERS: { label: string; group: Entry["group"] | "all" }[] = [
  { label: "the platform", group: "section" },
  { label: "case studies", group: "case" },
  { label: "the workshop", group: "workshop" },
  { label: "everything", group: "all" },
];

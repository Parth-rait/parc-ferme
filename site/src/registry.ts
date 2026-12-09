// The site's content and evidence registry. Every entry says what it is, how far along it is, and where in the
// repository the claim comes from. The site computes no numbers and shows none that a source here does not hold.

export type Status = "live" | "accepted" | "in-progress" | "experimental" | "planned" | "pending-docs" | "completed";

export type Visual =
  | "line" | "trace" | "graph" | "bars" | "machine" | "timeline" | "films" | "helix"
  | "pitwall" | "agents" | "qwen" | "gates" | "architecture" | "image" | "embed";

export type Provenance = "MEASURED" | "MODELLED" | "ILLUSTRATIVE" | "DOCUMENTED" | "SCREENSHOT";

export interface Entry {
  slug: string;
  index: string; // "01"
  title: string;
  kicker: string; // small line above the title on the card
  group: "section" | "case" | "workshop";
  track?: "A" | "B";
  status: Status;
  tint: "teal" | "amber" | "green" | "violet" | "steel" | "rose";
  visual: Visual;
  /** a real image; when present it replaces the motion-design art on the card and in the detail frame */
  image?: { src: string; caption: string };
  /** an existing page embedded unchanged */
  embed?: { src: string; title: string; missing: string };
  summary: string;
  body: string[];
  facts?: [string, string][]; // label, value — values only from the named source
  links?: { label: string; href: string; note?: string }[];
  source: string; // where in the repo this comes from
  provenance: Provenance;
  provNote?: string; // what the frame label says after the provenance tag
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

const REPO = "https://github.com/Parth-rait/parc-ferme";

// Pit Wall dashboard (ui/, Vite on :5173, needs the API on :8000). Override per machine with VITE_LINK_PIT_WALL,
// the same variable portal/src/links.ts reads. The race and lap deep link is kept.
const PIT_WALL_URL = ((import.meta as unknown as { env?: Record<string, string | undefined> }).env?.VITE_LINK_PIT_WALL ?? "http://localhost:5173/").replace(/\/?$/, "/");

// The World (world/, Next.js). Override with VITE_LINK_WORLD (also read by portal/src/links.ts), e.g. the public address of
// a hosted build; the default is the local dev server.
const WORLD_URL = ((import.meta as unknown as { env?: Record<string, string | undefined> }).env?.VITE_LINK_WORLD || "http://localhost:3000").replace(/\/+$/, "");

// Measured gate results, copied from .parc/gates/W0.json, W1.json and W2.json (the gate reports' own output).
export const GATES = {
  source: ".parc/gates/W0.json · W1.json · W2.json",
  testsPassed: [
    { gate: "W0", n: 312, detail: "make lab-verify: 312 passed in 62.92 s" },
    { gate: "W1", n: 950, detail: "tests lab/runs/world: 950 passed, 2 skipped, 1 xfailed" },
  ],
  criteria: [
    { gate: "W0", pass: 6, caveat: 1, partial: 0, out: 0, verdict: "Passed with owner-accepted exceptions" },
    { gate: "W1", pass: 15, caveat: 0, partial: 0, out: 1, verdict: "Accepted" },
    { gate: "W2", pass: 13, caveat: 1, partial: 1, out: 0, verdict: "Ready for owner acceptance" },
  ],
};

export const ENTRIES: Entry[] = [
  {
    slug: "pit-wall-replay",
    index: "00",
    title: "Pit Wall Replay",
    kicker: "Track A · Neeti",
    group: "section",
    track: "A",
    status: "live",
    tint: "rose",
    visual: "pitwall",
    embed: { src: "/media/pit-wall-monza-2024.html", title: "Pit Wall Replay, 2024 Italian GP, measured positions, laps 1 to 10 (placeholder clip)", missing: "site/public/media/pit-wall-monza-2024.html" },
    summary: "Neeti's telemetry dashboard: real F1 races replayed lap by lap, with a knowledge cut that never leaks the future.",
    body: [
      "Track A asks how a real race happened. The Pit Wall Replay walks through a real Grand Prix lap by lap and shows only what was known at that lap: timing tower, track map with measured position trails, tyre pace and the decision auditor.",
      "Four modes: Replay, What-If, Compare Laps and Full Race. The dashboard talks to the API only and computes no numbers itself; every value carries its evidence label (MEASURED, INFERRED, MODELLED, CITED, ASSUMED) and its mode (ex_ante or ex_post).",
      "Real data comes from offline FastF1 caches of 2022 to 2025 Grand Prix weekends. It runs as its own application (the ui/ front end plus the Python API), so this page links to it rather than absorbing it.",
    ],
    facts: [
      ["Built by", "Neeti (Track A)"],
      ["Front end", "React · Vite · TypeScript (ui/)"],
      ["API", "parc.api on localhost:8000"],
      ["Data", "FastF1 caches, 2022–2025, read offline"],
    ],
    links: [
      { label: "Code on GitHub", href: `${REPO}/tree/main/ui`, note: "ui/ — the dashboard; src/parc/api — its API" },
      { label: "Launch the dashboard", href: `${PIT_WALL_URL}?race=2024_monza&lap=38`, note: "start the API first (uv run --extra track-a uvicorn parc.api.app:app --port 8000), then npm run dev in ui/; needs data/clean" },
    ],
    source: "ui/README.md · CLAUDE.md (Track A) · ui/src/modes",
    provenance: "MEASURED",
    provNote: "baked-in clip of real Monza 2024 positions, laps 1 to 10; the live dashboard needs the API",
  },
  {
    slug: "the-world",
    index: "01",
    title: "The World",
    kicker: "Experience",
    group: "section",
    track: "B",
    status: "live",
    tint: "teal",
    visual: "image",
    image: { src: "/media/world-home-hub.jpg", caption: "The World's home hub, running at localhost:3000, 4 Dec 2026" },
    summary: "A full-physics simulated 2026 season you can drive: cars, circuits and race weekends.",
    body: [
      "The World is a fork of the open-source LibreCorsa simulator, pinned at commit 70b4bf7, with 500 Hz vehicle dynamics running in the browser.",
      "Parc Fermé adds the 2026 rules, a race weekend, a 12-car field and exports the Lab can read. Real team names and colours appear only as a display layer; field data keeps fictional names.",
      "The home hub leads to Quick Race, Race Weekend, Teams, the Garage with the 2026 prototype, and Data. It stays a separately deployable application.",
    ],
    facts: [
      ["Upstream", "LibreCorsa @ 70b4bf7"],
      ["Field size", "12 cars (owner decision, 26 Nov 2026)"],
      ["Location", "world/"],
    ],
    links: [
      { label: "Launch the World", href: WORLD_URL, note: WORLD_URL.includes("localhost") ? "start it first: npm run dev in world/" : undefined },
      { label: "Code on GitHub", href: `${REPO}/tree/main/world` },
    ],
    source: "README.md · CLAUDE.md · .parc/build_state.json · screenshot supplied by the owner",
    provenance: "SCREENSHOT",
    provNote: "the World's home hub, localhost:3000",
  },
  {
    slug: "the-machine",
    index: "02",
    title: "The Machine",
    kicker: "Anatomy",
    group: "section",
    track: "B",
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
    links: [{ label: "Open the car viewer full screen", href: "/apps/machine/f1-car.html" }],
    source: "web/baseline/mech-v0/BASELINE.json",
    provenance: "ILLUSTRATIVE",
    provNote: "mech-v0, origin ASSUMED",
  },
  {
    slug: "ers-battery",
    index: "02b",
    title: "The 2026 battery",
    kicker: "Explainer",
    group: "section",
    track: "B",
    status: "in-progress",
    tint: "green",
    visual: "trace",
    summary: "How a 2026 car harvests and deploys electrical energy around a lap.",
    body: [
      "The energy view shows the 2026 ERS-K harvest and deployment story across a lap. It is a source-linked explainer, not a battery electrochemistry simulation.",
      "The 2026 ERS-K limits and rules the Lab uses are read from config/rules/2026/fia-section-c-issue-21.yaml.",
    ],
    source: "explainer page (ers.html) · config/rules/2026",
    provenance: "DOCUMENTED",
    provNote: "rules source cited; the visual is illustrative",
  },
  {
    slug: "aero-wind-tunnel",
    index: "02c",
    title: "The wind tunnel",
    kicker: "Explainer",
    group: "section",
    track: "B",
    status: "in-progress",
    tint: "steel",
    visual: "helix",
    embed: { src: "/apps/explainers/aero.html", title: "Wind tunnel explainer", missing: "web/explainers/aero.html" },
    summary: "Downforce, drag and the 2026 active-aero modes, explained.",
    body: [
      "The aero explainer page, embedded unchanged the same way as the car viewer.",
      "It is an explainer, not CFD: Parc Fermé runs no aerodynamic simulation.",
    ],
    source: "explainer page (aero.html)",
    provenance: "ILLUSTRATIVE",
    provNote: "explainer page",
  },
  {
    slug: "the-laboratory",
    index: "03",
    title: "Halo Spark",
    kicker: "Mathematical Lab",
    group: "section",
    track: "B",
    status: "live",
    tint: "green",
    visual: "trace",
    summary: "A mathematical workbench for configuring models, running the GGV → QSS workflow and inspecting traceable results.",
    body: [
      "Halo Spark is the engineering workspace for mathematical models and controlled experiments. The current vertical slice accepts a registered GGV-to-QSS graph, validates the World capability input, and reports its run, provenance and output artifacts.",
      "The platform keeps scientific execution in Python and manages submission, lifecycle, checksums and retrieval through Rust. World-generated simulation inputs are labelled as simulated evidence; Pit Wall telemetry is optional.",
    ],
    facts: [
      ["Current graph", "World GGV → validated envelope → QSS"],
      ["Run manager", "Rust platform"],
      ["Scientific runtime", "Python"],
    ],
    links: [
      { label: "Open Halo Spark", href: "/lab.html", note: "standalone Lab workspace" },
      { label: "Lab runtime source", href: `${REPO}/tree/main/src/parc/lab` },
    ],
    source: "platform/src/application · scripts/platform_lab_runner.py · site/lab.html",
    provenance: "DOCUMENTED",
    provNote: "implemented workflow; model outputs remain MODELLED",
  },
  {
    slug: "the-simulation",
    index: "04",
    title: "Rust Platform",
    kicker: "Runs · Jobs · Provenance",
    group: "section",
    track: "B",
    status: "in-progress",
    tint: "amber",
    visual: "gates",
    summary: "The shared control plane submits registered work, tracks jobs and records artifacts with provenance.",
    body: [
      "The Rust platform is Parc Fermé's control plane. It accepts registered run requests, applies idempotency, records lifecycle state, and exposes run, job and artifact metadata.",
      "Scientific calculations remain in Python, vehicle simulation remains in World, and HPC execution remains on Slurm. The platform stores their shared run identity and provenance rather than replacing their runtimes.",
    ],
    facts: [
      ["API", "Run · job · artifact records"],
      ["Storage", "SQLite for the current single-machine deployment"],
      ["Execution", "Python locally · World/HPC adapters"],
    ],
    links: [{ label: "Platform source", href: `${REPO}/tree/main/platform` }],
    source: "platform/src/application · platform/src/http · platform/src/persistence",
    provenance: "DOCUMENTED",
    provNote: "platform capabilities; no live service status implied",
  },
  {
    slug: "the-workshop",
    index: "05",
    title: "The Workshop",
    kicker: "How it was built",
    group: "section",
    status: "in-progress",
    tint: "green",
    visual: "agents",
    summary: "Claude agents, local models, compute and verification: the engineering process itself.",
    body: [
      "The Workshop documents how Parc Fermé was built: how a lead agent plans and dispatches work, how fresh subagents implement and review it, how state survives between sessions, and how a person accepts every gate.",
      "Systems: the Claude build team (documented in BUILD_PROMPT.md), Qwen 7B with Aider, Meridian (context and memory) and the Swarm. Meridian and the Swarm wait for their real architecture; nothing here is invented to look impressive.",
    ],
    source: "BUILD_PROMPT.md <roles_and_cost>, <owner_rules>, <state_and_resume>",
    provenance: "DOCUMENTED",
    provNote: "drawn from BUILD_PROMPT.md",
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
    ],
    source: "Films proposal",
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
  },

  {
    slug: "system-architecture",
    index: "07",
    title: "System Architecture",
    kicker: "One platform · independent systems",
    group: "workshop",
    status: "in-progress",
    tint: "steel",
    visual: "architecture",
    summary: "How World, Halo Spark, Pit Wall, Rust and HPC exchange runs and evidence while keeping their own responsibilities.",
    body: [
      "World owns interactive and headless vehicle simulation. Halo Spark owns scientific model configuration and analysis. Pit Wall owns real-race telemetry workflows and remains optional for Lab and World.",
      "The Rust platform coordinates registered runs, jobs, artifacts and provenance. Python executes the scientific graph; World executes vehicle simulation; Slurm supplies batch compute. Artifacts retain their source and evidence class across these boundaries.",
    ],
    facts: [
      ["Simulation", "World · interactive, headless and replay"],
      ["Engineering", "Halo Spark · Python runtime"],
      ["Control plane", "Rust · run lifecycle and provenance"],
      ["Compute", "Local execution and Slurm HPC"],
    ],
    links: [
      { label: "Current integration audit", href: `${REPO}/blob/main/docs/INTEGRATION_INTERFACE_AUDIT.md` },
      { label: "Platform API source", href: `${REPO}/tree/main/platform/src/http` },
    ],
    source: "docs/INTEGRATION_INTERFACE_AUDIT.md · platform/src · src/parc/bridge",
    provenance: "DOCUMENTED",
    provNote: "architecture description; connection status is not inferred",
  },

  // —— The Workshop ——
  {
    slug: "claude-build-team",
    index: "WK1",
    title: "The Claude build team",
    kicker: "Agents",
    group: "workshop",
    status: "live",
    tint: "violet",
    visual: "agents",
    summary: "An Opus lead, fresh Opus and Sonnet subagents, handoff files, gates — and a person who accepts each one.",
    body: [
      "Lead: Opus 5.5. It writes each phase's task list, the interfaces and, for Tier 1 work, the failing tests; it dispatches, reviews, runs the gates and keeps the state file.",
      "Tier 1 (work where an error spreads everywhere — run manifests, schemas, the rule audit, race-control state, every data split): a fresh Opus subagent implements and a second fresh Opus subagent reviews, seeing only the task, the diff and the test output.",
      "Tier 2 (everything else): a fresh Sonnet subagent at high effort implements; one Opus reviewer reads the whole phase diff before the gate. Wide reading uses parallel read-only subagents that cite file and line for every claim.",
      "State lives on disk, not in the conversation: .parc/build_state.json, handoff files in .parc/handoff and gate reports in .parc/gates. Agents run no git; the owner commits, and reviewer findings are advice — the owner accepts or rejects every task and gate.",
    ],
    facts: [
      ["Lead", "Opus 5.5"],
      ["Tier 1", "Opus implements · Opus reviews"],
      ["Tier 2", "Sonnet implements · Opus reviews the phase"],
      ["State", ".parc/build_state.json · handoff · gates"],
      ["Git", "Owner only"],
    ],
    links: [{ label: "BUILD_PROMPT.md on GitHub", href: `${REPO}/blob/main/BUILD_PROMPT.md` }],
    source: "BUILD_PROMPT.md <roles_and_cost>, <owner_rules>, <state_and_resume>",
    provenance: "DOCUMENTED",
    provNote: "drawn from BUILD_PROMPT.md",
  },
  {
    slug: "qwen-aider",
    index: "WK2",
    title: "Qwen 7B with Aider",
    kicker: "Local models",
    group: "workshop",
    status: "live",
    tint: "amber",
    visual: "qwen",
    summary: "A local Qwen 7B served by Ollama on the Mac, driven by Aider — and the same local stack behind Track A's agent.",
    body: [
      "Qwen2.5-7B-Instruct runs locally through Ollama on the Mac, and Aider calls it as a terminal pair-programmer against the repository, so the work stays on the machine.",
      "The same kind of local endpoint backs Track A's agent: config/models.yaml points LiteLLM at Ollama on localhost:11434, with Qwen2.5-3B (Q4_K_M) as the default and Qwen2.5-7B (Q4_K_M) as the larger option. The agent routes each question to a fixed playbook of at most three tool calls, and its text goes through the number guard.",
      "The diagram is illustrative. Which tasks Aider handled and any timings join here when the logs are added.",
    ],
    facts: [
      ["Model", "Qwen2.5-7B-Instruct, Q4_K_M"],
      ["Server", "Ollama, localhost:11434"],
      ["Agent default", "qwen2.5:3b (config/models.yaml)"],
      ["Playbook limit", "3 tool calls (MAX_TOOL_CALLS)"],
    ],
    links: [{ label: "config/models.yaml on GitHub", href: `${REPO}/blob/main/config/models.yaml` }],
    source: "owner's confirmation · config/models.yaml · src/parc/agent/llm.py · src/parc/agent/playbooks.py",
    provenance: "ILLUSTRATIVE",
    provNote: "how the local stack fits together",
  },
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
      "Each entry records what was attempted, the checks that ran and the owner's verdict. Unverified agent claims are never recorded as facts.",
      "W0 brought the pinned LibreCorsa fork into world/ and got it running; the screenshot on its row is the World's home hub.",
    ],
    source: ".parc/gates/*.json · .parc/build_state.json",
    provenance: "DOCUMENTED",
    provNote: "from .parc/gates",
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
      "What problem Meridian solves, what goes into its graph, how the graph is used and what it saves will be written from its real modules.",
      "The diagram here is a placeholder until then.",
    ],
    source: "Awaiting Meridian's location and architecture",
    provenance: "ILLUSTRATIVE",
    provNote: "placeholder, not Meridian's architecture",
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
      "Whether the Swarm is the Claude build team above or a separate system is still to be confirmed.",
    ],
    source: "Workshop proposal",
    provenance: "ILLUSTRATIVE",
    provNote: "placeholder",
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
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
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
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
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
    links: [{ label: "Read on GitHub", href: `${REPO}/blob/main/docs/investigations/05-apex-sampling-bias.md` }],
    source: "docs/investigations/05-apex-sampling-bias.md",
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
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
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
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
    links: [{ label: "Read on GitHub", href: `${REPO}/blob/main/docs/investigations/04-wind-tunnel-case.md` }],
    source: "docs/investigations/04-wind-tunnel-case.md",
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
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
    links: [{ label: "Read on GitHub", href: `${REPO}/blob/main/docs/investigations/02-wear-fuel-separation.md` }],
    source: "docs/investigations/02-wear-fuel-separation.md",
    provenance: "ILLUSTRATIVE",
    provNote: "motion design, not data",
  },
];

// The front-door experience deliberately presents these seven destinations only.
// The searchable archive below continues to hold the wider project record.
export const HOME_CARD_SLUGS = [
  "the-world",
  "the-laboratory",
  "pit-wall-replay",
  "the-simulation",
  "the-machine",
  "ers-battery",
  "system-architecture",
] as const;

export const HOME_CARDS: Entry[] = HOME_CARD_SLUGS.map((slug, i) => {
  const entry = ENTRIES.find((item) => item.slug === slug);
  if (!entry) throw new Error(`Missing home card entry: ${slug}`);
  const card = { ...entry, index: String(i + 1).padStart(2, "0") };
  if (slug === "the-world") return { ...card, title: "World", kicker: "Simulation · Play", summary: "The interactive and headless vehicle simulation: drive, race, validate and replay World runs." };
  if (slug === "the-laboratory") return { ...card, title: "Halo Spark", kicker: "Mathematical Lab", summary: "Configure models, run the GGV → QSS workflow and inspect results with provenance." };
  if (slug === "pit-wall-replay") return { ...card, title: "Pit Wall", kicker: "Real-race analysis", summary: "Inspect permitted telemetry and race decisions through a separate, optional data system." };
  if (slug === "the-simulation") return { ...card, title: "Platform", kicker: "Rust · Runs · Provenance", summary: "Coordinate registered jobs, run records and artifact lineage across Parc Fermé." };
  if (slug === "the-machine") return { ...card, title: "The Car", kicker: "Vehicle engineering", group: "case", summary: "Explore the current illustrative vehicle anatomy and its named model assumptions." };
  if (slug === "ers-battery") return { ...card, title: "The Battery", kicker: "Energy · ERS", group: "case", summary: "Explore the 2026 energy-recovery and deployment explainer." };
  return { ...card, group: "workshop" };
});

export const TIMELINE: { phase: string; title: string; date: string; status: Status; note: string; image?: string }[] = [
  { phase: "W0", title: "Repository, fork and reproducible execution", date: "26 Nov 2026", status: "accepted", note: "Pinned LibreCorsa fork running in world/ · 312 tests passed · passed with owner-accepted exceptions", image: "/media/world-home-hub.jpg" },
  { phase: "W1", title: "World source audit and export contract", date: "1 Dec 2026", status: "accepted", note: "15 criteria pass, 1 known out of scope · 950 tests passed" },
  { phase: "W2", title: "Rule-correct 2026 vehicle and energy", date: "1 Dec 2026", status: "in-progress", note: "13 pass, 1 with caveat, 1 partial · ready for owner acceptance" },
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
  { label: "the workshop", group: "workshop" },
  { label: "case studies", group: "case" },
  { label: "everything", group: "all" },
];

// Where each destination goes. For the demo each app runs on its own local server; override an address per machine with
// VITE_LINK_PIT_WALL / VITE_LINK_WORLD / VITE_LINK_HALO_SPARK (in night-lap/.env.local, or the environment) without editing this file.
// Halo Spark is Parth's standalone Lab workspace (halo-spark/, port 4175); it does not mount inside the portal.

const env = import.meta.env as Record<string, string | undefined>;
const PIT_WALL_URL = env.VITE_LINK_PIT_WALL ?? "http://localhost:5173/"; // ui/ (needs the API on :8000)
const WORLD_URL = env.VITE_LINK_WORLD ?? "http://localhost:3100/"; // world/ (Next.js dev server; 3100 because 3000 is in use for other work)
const HALO_SPARK_URL = env.VITE_LINK_HALO_SPARK ?? "http://127.0.0.1:4175/"; // halo-spark/ (Vite dev server; needs npm install once)

export type Tint = "raspberry" | "periwinkle" | "satin";

export interface Destination {
  href: string;
  navLabel: string;
  tag: string;
  title: string;
  desc: string;
  tint: Tint;
}

// Used by the navbar here and by the archive page.
export const DESTINATIONS: Destination[] = [
  {
    href: PIT_WALL_URL,
    navLabel: "Pit Wall",
    tag: "01 · PIT WALL",
    title: "Pit Wall",
    desc: "Replay real races with only what was known at each lap, and audit past calls.",
    tint: "raspberry",
  },
  {
    href: WORLD_URL,
    navLabel: "World",
    tag: "02 · WORLD",
    title: "The World",
    desc: "The simulated 2026 world that strategy is tested in.",
    tint: "periwinkle",
  },
  {
    href: HALO_SPARK_URL,
    navLabel: "Halo Spark",
    tag: "03 · HALO SPARK",
    title: "Halo Spark",
    desc: "The Lab workbench: a World capability envelope run through the quasi-steady lap solver, with its provenance.",
    tint: "satin",
  },
  {
    href: "/archive.html",
    navLabel: "Archive",
    tag: "04 · ARCHIVE",
    title: "Engineering archive",
    desc: "Decisions, investigations and the research record behind each result.",
    tint: "raspberry",
  },
];

// The tints are the dashboard's, as the archive uses them: raspberry, periwinkle, satin.
export const TINT_HEX: Record<Tint, string> = { raspberry: "#e0405f", periwinkle: "#93a6ff", satin: "#5fc795" };

// The three stops on the night lap. Copy is a first draft; the owner may edit it. Each title is set as Halo Spark sets
// its own: one word heavy, one light. The screen is a picture of the page itself (public/screens/, see the README).
export interface StopPage {
  id: "pitwall" | "world" | "halo";
  index: string;
  kicker: string;
  title: string;
  heavy: string;
  light: string;
  heavyFirst: boolean;
  line: string;
  action: string;
  href: string;
  tint: Tint;
  screen: string;
}

export const STOP_PAGES: StopPage[] = [
  {
    id: "pitwall",
    index: "01",
    kicker: "Track A · real races",
    title: "Pit Wall",
    heavy: "Pit",
    light: "Wall",
    heavyFirst: true,
    line: "Replay a real race knowing only what was known at each lap, then ask what if.",
    action: "Enter the Pit Wall",
    href: PIT_WALL_URL,
    tint: "raspberry",
    screen: "/screens/pitwall.jpg",
  },
  {
    id: "world",
    index: "02",
    kicker: "Track B · simulation",
    title: "The World",
    heavy: "World",
    light: "The",
    heavyFirst: false,
    line: "A simulated 2026 season, where a strategy is tested before anyone trusts it.",
    action: "Enter the World",
    href: WORLD_URL,
    tint: "periwinkle",
    screen: "/screens/world.jpg",
  },
  {
    id: "halo",
    index: "03",
    kicker: "Track B · the Lab",
    title: "Halo Spark",
    heavy: "Halo",
    light: "Spark",
    heavyFirst: true,
    line: "One simulated car, taken apart: the engineering lab behind the World.",
    action: "Open Halo Spark",
    href: HALO_SPARK_URL,
    tint: "satin",
    screen: "/screens/halo.jpg",
  },
];

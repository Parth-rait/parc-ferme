// Where each card goes. For the demo each app runs on its own local server; override an address per machine with
// VITE_LINK_PIT_WALL / VITE_LINK_WORLD / VITE_LINK_HALO_SPARK (in portal/.env.local, or the environment) without editing this file.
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
  /** Lap fraction (0..1) of this destination's gate on the track. */
  at: number;
}

export const DESTINATIONS: Destination[] = [
  {
    href: PIT_WALL_URL,
    navLabel: "Pit Wall",
    tag: "01 · PIT WALL",
    title: "Pit Wall",
    desc: "Replay real races with only what was known at each lap, and audit past calls.",
    tint: "raspberry",
    at: 0.05,
  },
  {
    href: WORLD_URL,
    navLabel: "World",
    tag: "02 · WORLD",
    title: "The World",
    desc: "The simulated 2026 world that strategy is tested in.",
    tint: "periwinkle",
    at: 0.095,
  },
  {
    href: HALO_SPARK_URL,
    navLabel: "Halo Spark",
    tag: "03 · HALO SPARK",
    title: "Halo Spark",
    desc: "The Lab workbench: a World capability envelope run through the quasi-steady lap solver, with its provenance.",
    tint: "satin",
    at: 0.14,
  },
  {
    href: "/archive.html",
    navLabel: "Archive",
    tag: "04 · ARCHIVE",
    title: "Engineering archive",
    desc: "Decisions, investigations and the research record behind each result.",
    tint: "raspberry",
    at: 0.185,
  },
];

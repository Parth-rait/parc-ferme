// The two rooms at the end of the landing page. Each is an application that runs on its own; the landing page
// only links to it. Ports are the ones .claude/launch.json starts them on. No room shows a number of its own.

// Set at build time (see vite.config.ts); without a setting they are the local dev servers.
const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env ?? {};
const WORLD_URL = (env.VITE_LINK_WORLD || "http://localhost:3100").replace(/\/+$/, "");
const HALO_SPARK_URL = (env.VITE_LINK_HALO_SPARK || "http://127.0.0.1:4175").replace(/\/+$/, "");
const local = (url: string) => /\/\/(localhost|127\.0\.0\.1)[:/]/.test(url + "/");

export interface Room {
  slug: string;
  index: string;
  title: string;
  short: string; // the line on the card
  media: { video?: string; poster: string; alt: string; prov: string };
  body: string[];
  links: { label: string; href: string; note?: string }[];
  owner: string;
}

export const ROOMS: Room[] = [
  {
    slug: "world",
    index: "01",
    title: "World",
    short: "A simulated 2026 season. Fictional teams drive the 2026 prototype round real-shaped circuits.",
    media: {
      video: "/media/landing/world-chase.mp4",
      poster: "/media/landing/world-chase.jpg",
      alt: "The 2026 prototype on autopilot at Rise Motordrome, chase camera",
      prov: "SCREENSHOT · the World on autopilot, recorded 6 Dec 2026 · MODELLED",
    },
    body: [
      "The World is Track B's simulated 2026 world: a fork of LibreCorsa with a race weekend, the 2026 rules, exports and a strategy hook. Its drivers are fictional; their style, skill and reaction settings belong to no real driver.",
      "Everything it produces is modelled. Its exports feed the Lab, which takes the car's envelope from them and never keeps a tyre model of its own.",
      "Drive it yourself, hand the car to the autopilot, run an AI race or open a simulated replay.",
    ],
    links: [
      { label: "Enter the World", href: WORLD_URL, note: local(WORLD_URL) ? "npm run dev in world/ (port 3100)" : undefined },
      { label: "Quick drive", href: `${WORLD_URL}/play` },
    ],
    owner: "Track B · Parth",
  },
  {
    slug: "halo-spark",
    index: "02",
    title: "Halo Spark",
    short: "The engineering lab above the clouds. The World drives; the Lab asks why.",
    media: {
      video: "/media/landing/halo-hero.mp4",
      poster: "/media/landing/halo-hero.jpg",
      alt: "The 2026 prototype floating in a cloudscape in the Halo Spark showroom",
      prov: "SCREENSHOT · Halo Spark showroom, recorded 6 Dec 2026",
    },
    body: [
      "Halo Spark is the Lab's showroom. The World sweeps its car on a flat pad and exports what it can do; the Lab turns that export into an envelope, solves a lap on it and sets the lap against a World replay.",
      "It is one model against another. There is no tolerance, and a person reviews the verdict. Every figure on its page is read from a registered artifact and keeps its label.",
    ],
    links: [{ label: "Open Halo Spark", href: HALO_SPARK_URL, note: local(HALO_SPARK_URL) ? "npm run dev in halo-spark/ (port 4175)" : undefined }],
    owner: "Track B · Parth",
  },
];

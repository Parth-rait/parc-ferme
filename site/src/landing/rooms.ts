// The four rooms at the end of the landing page. Each is an application that runs on its own; the landing page
// only links to it. Ports are the ones .claude/launch.json starts them on. No room shows a number of its own.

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
      { label: "Enter the World", href: "http://localhost:3100", note: "npm run dev in world/ (port 3100)" },
      { label: "Quick drive", href: "http://localhost:3100/play" },
    ],
    owner: "Track B · Parth",
  },
  {
    slug: "pit-wall",
    index: "02",
    title: "Pit Wall",
    short: "Real races replayed lap by lap, with a knowledge cut that never leaks the future.",
    media: {
      poster: "/media/landing/pitwall-empty.jpg",
      alt: "The Pit Wall Replay with no race open, its mode bar and replay controls",
      prov: "SCREENSHOT · Pit Wall Replay at localhost:5173 with no race data on this machine",
    },
    body: [
      "Neeti's Pit Wall Replay (Track A) walks through a real Grand Prix and shows only what was known at that lap: the timing tower, the track map, tyre pace and the decision auditor.",
      "Four modes: Replay, What-If, Compare Laps and Full Race. The dashboard computes no numbers; every value carries its evidence label and its knowledge mode.",
      "It reads offline FastF1 caches of 2022 to 2025 Grand Prix weekends. Without them it waits for a race, as in the frame above.",
    ],
    links: [
      { label: "Open the Pit Wall", href: "http://localhost:5173", note: "start the API (port 8000) and ui/ (port 5173)" },
    ],
    owner: "Track A · Neeti",
  },
  {
    slug: "halo-spark",
    index: "03",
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
    links: [{ label: "Open Halo Spark", href: "http://127.0.0.1:4175", note: "npm run dev in halo-spark/ (port 4175)" }],
    owner: "Track B · Parth",
  },
  {
    slug: "experiments",
    index: "04",
    title: "Experiments",
    short: "The archive, the Lab workspace, the explainers and the first car viewer.",
    media: {
      video: "/media/landing/archive.mp4",
      poster: "/media/landing/archive.jpg",
      alt: "The archive's opening: a chrome ring with a P emblem over a racing-line ribbon",
      prov: "SCREENSHOT · the archive (front-door.html), recorded 6 Dec 2026 · ILLUSTRATIVE motion design",
    },
    body: [
      "Where the work in progress lives. The archive is the 3D index of everything we have built and the evidence for it; the Lab workspace browses registered runs and launches the synthetic benchmark.",
      "The explainers and the first car viewer are served unchanged from the repository. A page that is not there yet returns a plain 404.",
    ],
    links: [
      { label: "The archive", href: "/front-door.html" },
      { label: "Lab workspace", href: "/lab.html", note: "needs the platform API on port 8080" },
      { label: "ERS explainer", href: "/apps/explainers/ers.html" },
      { label: "Aero explainer", href: "/apps/explainers/aero.html" },
      { label: "Car viewer", href: "/apps/machine/" },
    ],
    owner: "Both tracks",
  },
];

// New in Parc Fermé (design): the display layer over the World's field. The field (src/data/field_2026.json, hashed, in
// every run id) keeps its fictional names; the menus and HUD show the real team and driver names, numbers and three-colour
// liveries below instead. Display only: nothing here reaches the simulation, the field data or a run id.
// Source: owner decision, 2 December 2026 (local non-commercial demo; F1 branding allowed). Colours are approximate
// display values chosen for the UI, not official specifications.
import { FIELD_TEAMS, type FieldTeam } from "./field";
import type { LiveryConfig, LiveryDecalSet } from "@/types/f1";

export type LiveryStyle = "split" | "fade" | "cut-lines" | "stripe" | "solid";

export interface TeamLook {
  slug: string;
  /** Full display name */
  name: string;
  /** Short name for tight places (carousel, timing tower) */
  short: string;
  primary: string;
  secondary: string;
  accent: string;
  style: LiveryStyle;
  /** Optional crest file under public/brand/teams/ (owner-supplied); without it the UI draws a colour mark */
  crest?: string;
}

export interface DriverLook {
  code: string;
  name: string;
  number: string;
}

/** Keyed by the field team's slug (data/field.ts teamSlug) */
export const TEAM_LOOKS: Readonly<Record<string, TeamLook>> = {
  "raging-bull-racing": { slug: "raging-bull-racing", name: "Oracle Red Bull Racing", short: "Red Bull", primary: "#1b2a5c", secondary: "#0d0f14", accent: "#e8002d", style: "fade", crest: "teams/red-bull.svg" },
  "silberpfeil-racing": { slug: "silberpfeil-racing", name: "Mercedes-AMG Petronas", short: "Mercedes", primary: "#c8ccd1", secondary: "#101214", accent: "#00d2be", style: "fade", crest: "teams/mercedes.svg" },
  "scuderia-rosso": { slug: "scuderia-rosso", name: "Scuderia Ferrari", short: "Ferrari", primary: "#dc0000", secondary: "#161616", accent: "#fff200", style: "split", crest: "teams/ferrari.svg" },
  "papaya-gp": { slug: "papaya-gp", name: "McLaren Formula 1 Team", short: "McLaren", primary: "#ff8000", secondary: "#141414", accent: "#47c7fc", style: "cut-lines", crest: "teams/mclaren.svg" },
  "viridian-racing": { slug: "viridian-racing", name: "Aston Martin Aramco", short: "Aston Martin", primary: "#00594f", secondary: "#0b0d0c", accent: "#cedc00", style: "stripe", crest: "teams/aston-martin.svg" },
  "grove-racing": { slug: "grove-racing", name: "Atlassian Williams Racing", short: "Williams", primary: "#0a2a63", secondary: "#00a0de", accent: "#f5f5f5", style: "split", crest: "teams/williams.svg" },
};

/** Keyed by the field driver's code */
export const DRIVER_LOOKS: Readonly<Record<string, DriverLook>> = {
  VRS: { code: "VER", name: "Max Verstappen", number: "3" },
  HDJ: { code: "HAD", name: "Isack Hadjar", number: "6" },
  ANO: { code: "ANT", name: "Kimi Antonelli", number: "12" },
  RSL: { code: "RUS", name: "George Russell", number: "63" },
  HMD: { code: "HAM", name: "Lewis Hamilton", number: "44" },
  LCL: { code: "LEC", name: "Charles Leclerc", number: "16" },
  NRR: { code: "NOR", name: "Lando Norris", number: "4" },
  PST: { code: "PIA", name: "Oscar Piastri", number: "81" },
  ALZ: { code: "ALO", name: "Fernando Alonso", number: "14" },
  STL: { code: "STR", name: "Lance Stroll", number: "18" },
  ALN: { code: "ALB", name: "Alex Albon", number: "23" },
  SNZ: { code: "SAI", name: "Carlos Sainz", number: "55" },
};

/** A team's look; a team the map doesn't know keeps its field name and colour */
export function lookForTeam(team: FieldTeam): TeamLook {
  return (
    TEAM_LOOKS[team.slug] ?? {
      slug: team.slug,
      name: team.name,
      short: team.name,
      primary: team.color,
      secondary: "#121214",
      accent: "#f5f5f5",
      style: "solid",
    }
  );
}

/** A driver's look; a code the map doesn't know keeps the field's code and name */
export function lookForDriver(d: { code: string; name: string }): DriverLook {
  return DRIVER_LOOKS[d.code] ?? { code: d.code, name: d.name, number: "" };
}

/** Surname for tight places ("Charles Leclerc" -> "Leclerc") */
export const surname = (name: string): string => name.split(" ").slice(1).join(" ") || name;

/**
 * Where a team livery's pictures go (scripts/build-team-liveries.ts draws them to this; render/livery-decals.ts projects
 * them). Measured on the 2026 prototype's BODY mesh: nose tip z +2.7 m, sidepods out to x 0.88 m, tail z -2.7 m, the
 * body between y 0.05 and 1.1 m. One picture covers each whole side (projected across x -0.05..0.95 m), one the top.
 */
export const TEAM_DECAL_LAYOUT = {
  atlas: 2048,
  side: { size: [5.5, 1.07] as const, z0: 2.75, y1: 1.12, px: 2048, py: 398, atlasLeft: [0, 0] as const, atlasRight: [0, 416] as const },
  top: { size: [1.8, 5.5] as const, z0: 2.75, px: 335, py: 1024, atlasAt: [0, 832] as const },
} as const;

/** A team's livery pictures (public/cars/f12026/liveries/team-<slug>/decals.svg) and where they sit on the body */
export function teamDecals(slug: string): LiveryDecalSet {
  const { atlas: A, side: S, top: T } = TEAM_DECAL_LAYOUT;
  const midY = S.y1 - S.size[1] / 2;
  return {
    atlas: `/cars/f12026/liveries/team-${slug}/decals.svg`,
    decals: [
      { rect: [S.atlasLeft[0] / A, S.atlasLeft[1] / A, S.px / A, S.py / A], face: "left", centre: [0.45, midY, S.z0 - S.size[0] / 2], size: S.size, depth: 0.5 },
      { rect: [S.atlasRight[0] / A, S.atlasRight[1] / A, S.px / A, S.py / A], face: "right", centre: [-0.45, midY, S.z0 - S.size[0] / 2], size: S.size, depth: 0.5 },
      { rect: [T.atlasAt[0] / A, T.atlasAt[1] / A, T.px / A, T.py / A], face: "top", centre: [0, 0.6, T.z0 - T.size[1] / 2], size: T.size, depth: 0.62 },
    ],
  };
}

/** The livery a team's car wears: the look's three colours on the 2026 body, with its stripes, numbers and name (decals) */
export function liveryForTeam(team: FieldTeam): LiveryConfig {
  const look = lookForTeam(team);
  const first = team.drivers[0];
  return {
    id: `team-${team.slug}`,
    name: look.name,
    team: look.name,
    primary: look.primary,
    secondary: look.secondary,
    accent: look.accent,
    number: first ? lookForDriver(first).number || "1" : "1",
    ...(TEAM_LOOKS[team.slug] ? { decals: teamDecals(team.slug) } : {}),
  };
}


/** The six team liveries, in the field's order: offered beside the built-in liveries (lib/track-data.ts SELECTABLE_LIVERIES) */
export const TEAM_LIVERIES: readonly LiveryConfig[] = FIELD_TEAMS.map(liveryForTeam);

/** The team-look colour for a field driver code (timing tower strips); a code not in the field keeps `fallback` */
export function teamColourForCode(code: string, fallback: string): string {
  const team = FIELD_TEAMS.find((t) => t.drivers.some((d) => d.code === code));
  return team ? lookForTeam(team).primary : fallback;
}

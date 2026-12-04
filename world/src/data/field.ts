// The World's 2026 field for the Teams page and the home hero: a typed view of src/data/field_2026.json, which is a
// byte-for-byte copy of config/world/field_2026.json (hash in field_2026.sha256, checked by scripts/check-field-copy.mjs).
// Names and colours are the owner's fictional display values. `pace` is the YAML's final_pace: an ASSUMED model input
// (fraction of the car's limit the driver runs at), never a measurement.
import raw from "./field_2026.json";

export interface FieldDriver {
  code: string;
  name: string;
  team: string;
  teamColorHex: string;
  /** final_pace: ASSUMED */
  pace: number;
  /** consistencyBias, -0.1 to 0.1, 0 unless the field says otherwise: ASSUMED (negative = more lap-to-lap variation) */
  consistencyBias: number;
}

export interface FieldTeam {
  slug: string;
  name: string;
  color: string;
  /** car_level (formula 4 of the field YAML): ASSUMED. Absent until the field data carries it (see .parc/handoff/PROPOSED_DESIGN_V5.diff) */
  carLevel?: number;
  drivers: FieldDriver[];
}

/** The scale of a pace bar. The field spans 0.936 to 0.975 (the upstream AI's tested range), so a 0 to 1 bar would show twelve equal bars */
export const PACE_SCALE = { min: 0.93, max: 0.98 } as const;

/** A consistency bar runs over the field's -0.1..+0.1 range; 0 sits in the middle */
export const consistencyFraction = (bias: number): number => Math.min(1, Math.max(0, (bias + 0.1) / 0.2));

/** A car-level bar: 0.975 (the lowest the formula gives) to 1.000 */
export const CAR_SCALE = { min: 0.975, max: 1 } as const;
export const carFraction = (level: number): number => Math.min(1, Math.max(0, (level - CAR_SCALE.min) / (CAR_SCALE.max - CAR_SCALE.min)));

/** Fraction of a pace bar to fill, 0 to 1 */
export const paceFraction = (pace: number): number =>
  Math.min(1, Math.max(0, (pace - PACE_SCALE.min) / (PACE_SCALE.max - PACE_SCALE.min)));

/** A team's file name under public/teams (scripts/render-team-heroes.ts writes `<slug>.webp`) */
export const teamSlug = (name: string): string =>
  name
    .toLowerCase()
    .normalize("NFD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

/** The six teams in the field's order (fastest driver first), each with its two drivers, fastest first */
export const FIELD_TEAMS: readonly FieldTeam[] = (() => {
  const teams = new Map<string, FieldTeam>();
  for (const d of raw.drivers as (FieldDriver & { carLevel?: number })[]) {
    const team = teams.get(d.team) ?? { slug: teamSlug(d.team), name: d.team, color: d.teamColorHex, carLevel: d.carLevel, drivers: [] };
    team.drivers.push({ code: d.code, name: d.name, team: d.team, teamColorHex: d.teamColorHex, pace: d.pace, consistencyBias: d.consistencyBias });
    teams.set(d.team, team);
  }
  for (const t of teams.values()) t.drivers.sort((a, b) => b.pace - a.pace);
  return [...teams.values()];
})();

export const teamBySlug = (slug: string | null | undefined): FieldTeam | undefined => FIELD_TEAMS.find((t) => t.slug === slug);

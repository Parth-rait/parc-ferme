// New in Parc Fermé (design, Horizon pass): where the menus find the studio renders of each livery. The renders are the
// What-If Lab Blender car (f1_whatif.blend) painted in every livery a player can pick (lib/track-data.ts
// SELECTABLE_LIVERIES), made by scripts/make_livery.py outside the app; the six real teams wear their 2026 colour schemes
// (scripts/official_layouts.py: colours and layout only, no sponsor or team marks).
import { withBasePath } from "@/lib/base-path";

/** The liveries that have renders, in SELECTABLE_LIVERIES order */
export const RENDERED_LIVERIES = [
  "librecorsa",
  "aurora",
  "verdant",
  "team-raging-bull-racing",
  "team-silberpfeil-racing",
  "team-scuderia-rosso",
  "team-papaya-gp",
  "team-viridian-racing",
  "team-grove-racing",
] as const;

/** Frames in a turntable: one every 10 degrees, frame 0 the front three-quarter */
export const TURN_FRAMES = 36;

/** front / side / rear: studio stills (1920 x 1080); blur: a soft backdrop; thumb: a 640 px card picture */
export type LiveryView = "front" | "side" | "rear" | "blur" | "thumb";

const HAS = new Set<string>(RENDERED_LIVERIES);

export const hasLiveryRender = (id: string | null | undefined): id is string => !!id && HAS.has(id);

/** A team's livery id, as liveryForTeam names it */
export const teamLiveryId = (slug: string): string => `team-${slug}`;

/** The still of a livery, or null when it has none (a hidden or unknown livery) */
export const liveryArt = (id: string | null | undefined, view: LiveryView): string | null =>
  hasLiveryRender(id) ? withBasePath(`/menu-art/liveries/${id}-${view}.webp`) : null;

/** One turntable frame (transparent background, 960 x 418), wrapped round */
export const turnFrame = (id: string, i: number): string =>
  withBasePath(`/menu-art/liveries/turn/${id}/${String(((Math.round(i) % TURN_FRAMES) + TURN_FRAMES) % TURN_FRAMES).padStart(2, "0")}.webp`);

/**
 * The Blender car in a livery as a 3D model (GLB, about 3.5 MB: the livery's paint baked into one 4096 px texture), for
 * the Garage's live showroom; null when the livery has none
 */
export const liveryModel = (id: string | null | undefined): string | null =>
  hasLiveryRender(id) ? withBasePath(`/menu-art/liveries/models/${id}.glb`) : null;

/**
 * The same car for racing (about 0.9 MB: 1024 px paint, meshopt-compressed), rigged on track by lib/whatif-car-model.ts;
 * null when the livery has none
 */
export const liveryRaceModel = (id: string | null | undefined): string | null =>
  hasLiveryRender(id) ? withBasePath(`/menu-art/liveries/models/race/${id}.glb`) : null;

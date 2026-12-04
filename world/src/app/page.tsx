// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { HomeHub } from "@/components/home/HomeHub";
import type { HomeData, WhatsNewDay } from "@/components/home/home-data";
import { withBasePath } from "@/lib/base-path";
import { CAR_CLASSES, CARS, carThumbUrl, type CarId } from "@/lib/cars/car-registry";
import { carBoardTag } from "@/lib/cars/board-tag";
import { VEHICLE_MODEL_IDS } from "@/types/f1";
import { REPO_CAR_IDS } from "@/lib/hosted-content";
import outlines from "@/lib/home/circuit-outlines.json";
import type { LapOutline } from "@/lib/home/lap-outline";
import { carModelSource, trackModelSource } from "@/lib/model-source";
import { REPO_URL } from "@/lib/site";
import { CIRCUIT_TYPE_LABELS, CIRCUIT_VENUES, DEFAULT_TRACK_ID, circuitModder, circuitType } from "@/lib/track-registry";

/** Written by scripts/build-home-outlines.ts, so its shape is LapOutline's (JSON reads a tuple as an array) */
const OUTLINES = outlines as unknown as Record<string, LapOutline>;

/**
 * A car's picture, or null when this copy has none. The repository's own cars keep theirs in the repository, so a
 * missing file means there is no picture; a hosted car's is served from the asset bucket, not from this folder.
 */
function thumbOf(id: CarId): string | null {
  const url = carThumbUrl(id);
  if (REPO_CAR_IDS.has(id) && !existsSync(join(process.cwd(), "public", url))) return null;
  return withBasePath(url);
}

/** The home page: the World's circuit and car, with Drive into the game at /play and the About page */
export default function HomePage() {
  const missing = CIRCUIT_VENUES.flatMap((v) => v.layouts.filter((t) => !OUTLINES[t.id]).map((t) => t.id));
  if (missing.length) console.warn(`Home page: no outline for ${missing.join(", ")} (npm run home-outlines)`);

  const data: HomeData = {
    defaultTrackId: DEFAULT_TRACK_ID,
    defaultCarId: CARS[0].id,
    venues: CIRCUIT_VENUES.map((v) => ({
      name: v.name,
      country: v.country,
      types: [...new Set(v.layouts.map((t) => CIRCUIT_TYPE_LABELS[circuitType(t)]))],
      modders: [...new Set(v.layouts.map(circuitModder))],
      layouts: v.layouts.map((t) => ({
        id: t.id,
        layout: t.layout,
        lengthM: t.lengthM,
        turns: t.turns,
        grade: t.quality === "sketchfab" ? "model" : "sim",
        outline: OUTLINES[t.id] ?? null,
      })),
      source: trackModelSource(v.layouts[0]),
    })),
    cars: CARS.map((c) => ({
      id: c.id,
      title: c.title,
      classTitle: CAR_CLASSES.find((k) => k.id === c.classId)?.title ?? "",
      year: c.year,
      grade: c.quality === "own" ? "sim" : "model",
      thumb: thumbOf(c.id),
      source: carModelSource(c),
    })),
    // Parc Fermé has no press coverage, contact address or tip jar; the data's fields stay for the hub's types
    coverage: [],
    coverageCount: 0,
    contactEmail: "",
    repoUrl: REPO_URL,
    supportUrl: "",
    boardCars: Object.fromEntries(VEHICLE_MODEL_IDS.map((v) => [v, carBoardTag(v)])),
    // The imported change log is the upstream project's, not Parc Fermé's: the section shows no notes
    whatsNew: [] as WhatsNewDay[],
  };

  // Old links to "/" that belong to the game go on to /play from the root layout (forward-to-game.ts)
  return <HomeHub data={data} />;
}

// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
import type { CarDefinition } from "@/lib/cars/car-registry";
import { REPO_URL } from "@/lib/site";
import type { TrackInfo } from "@/lib/track-registry";

/** Where a car's or circuit's 3D model comes from, as its Source chip shows it (CREDITS.md has the full notes) */
export interface ModelSource {
  title: string;
  author: string;
  /** The model's page */
  url: string;
  /** The author's own site */
  authorUrl?: string;
  license: string;
  licenseUrl?: string;
  note?: string;
}

/** RISE Motordrome, with two trackside tree models (the full attribution is on the About page) */
const RISE_SOURCE: ModelSource = {
  title: "RISE Motordrome",
  author: "Alp Yalay",
  url: `${REPO_URL}/tree/main/world/public/tracks/rwanda_official`,
  license: "CC BY-NC-SA 4.0",
  licenseUrl: `${REPO_URL}/blob/main/world/public/tracks/rwanda_official/LICENSE.md`,
  note: "Its trees are the acacia by evolveduk and the shrub by Natural_Disbuster, both CC BY 4.0.",
};

export const carModelSource = (car: Pick<CarDefinition, "credit" | "modelSource">): ModelSource => {
  const { title, author, url, license, licenseUrl, note } = car.modelSource ?? car.credit;
  return { title, author, url, license, licenseUrl, note };
};

/** A circuit's model source; null for one with no credit that isn't the project's own */
export const trackModelSource = (track: Pick<TrackInfo, "credit" | "quality">): ModelSource | null => {
  if (!track.credit) return track.quality === "original" ? RISE_SOURCE : null;
  const { title, author, authorUrl, url, license, licenseUrl, note } = track.credit;
  return { title, author, authorUrl, url, license, licenseUrl, note };
};

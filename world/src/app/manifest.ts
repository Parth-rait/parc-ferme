// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
import type { MetadataRoute } from "next";
import { withBasePath } from "@/lib/base-path";
import { FAVICON_SVG, SITE_DESCRIPTION, SITE_NAME } from "@/lib/site";

export const dynamic = "force-static";

/** One text icon ("PF", site.ts): the snapshot carries no brand image files */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: SITE_NAME,
    short_name: SITE_NAME,
    description: SITE_DESCRIPTION,
    start_url: withBasePath("/play"),
    scope: withBasePath("/"),
    display: "fullscreen",
    orientation: "landscape",
    // ui-allow: hex-in-style the browser reads the manifest, which cannot hold a CSS token (lc-void)
    background_color: "#08090D",
    // ui-allow: hex-in-style as above
    theme_color: "#08090D",
    categories: ["games", "sports"],
    icons: [{ src: FAVICON_SVG, sizes: "any", type: "image/svg+xml", purpose: "any" }],
  };
}

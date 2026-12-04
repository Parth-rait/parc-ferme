// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
/** Address this build is served from, for canonical URLs, the sitemap and share cards (local by default) */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(/\/+$/, "");

export const SITE_NAME = "Parc Fermé";
export const SITE_TITLE = "Parc Fermé \u2014 a 2026 F1 race-strategy world";
export const SITE_DESCRIPTION =
  "Parc Fermé \u2014 a 2026 F1 race-strategy world: a simulated 2026 grid on the RISE Motordrome for dry-race pit and tyre strategy. Every result it produces is modelled.";
/** The project's repository: the one place the About, Privacy and Credits pages send people */
export const REPO_URL = "https://github.com/Parth-rait/parc-ferme";
/** Where a rights holder asks for an asset to be credited, corrected or removed */
export const TAKEDOWN_URL = `${REPO_URL}/issues/new`;
/** Where to write about the project, privacy requests included */
export const ISSUES_URL = `${REPO_URL}/issues`;
/** A text favicon (no image file): a dark tile with "PF" in white, as an SVG data URI */
export const FAVICON_SVG =
  "data:image/svg+xml," +
  encodeURIComponent(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='12' fill='black'/>" +
      "<text x='32' y='43' text-anchor='middle' font-family='sans-serif' font-size='32' font-weight='700' font-style='italic' fill='white'>PF</text></svg>",
  );

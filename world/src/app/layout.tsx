// Modified by Parc Fermé (rebrand, design): UI name, links, credits, design tokens and the Horizon tile face (Big Shoulders Display) only, no change to the simulation; see world/UPSTREAM.md.
import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { buildIdFromEnv } from "@/lib/build-id";
import { FORWARD_TO_GAME } from "@/lib/home/forward-to-game";
import { FAVICON_SVG, REPO_URL, SITE_DESCRIPTION, SITE_NAME, SITE_TITLE, SITE_URL } from "@/lib/site";

/*
 * The UI fonts ship with the app (Latin subsets, as Google Fonts serves them; SIL OFL 1.1, licences in ./fonts).
 * next/font/google fetched them at build time, and its Turbopack loader cannot take Google's newer
 * `/l/font?kit=…&skey=…` file URLs, so a build depended on what Google happened to return that day.
 */
// Racing Line type (docs/DESIGN.md §3): Geist for UI text, Geist Mono for labels and data,
// Chakra Petch (bold italic) for display. The wordmark is drawn as outlines (LibreCorsaLogo), so no Orbitron loads.
// Variable fonts: one file serves every weight
const geist = localFont({
  src: "./fonts/geist-variable.woff2",
  weight: "100 900",
  variable: "--font-geist",
  display: "swap",
});

// Headings: Saira at its Semi Expanded width, bold, in capitals (one variable file, wdth and wght axes, SIL OFL 1.1).
// UI text and body: Titillium Web (SIL OFL 1.1). Numbers stay Geist Mono. Licences alongside.
const saira = localFont({
  src: "./fonts/saira-variable.woff2",
  weight: "100 900",
  variable: "--font-display",
  display: "swap",
  declarations: [{ prop: "font-stretch", value: "50% 125%" }],
});

const titillium = localFont({
  src: [
    { path: "./fonts/titillium-web-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/titillium-web-600.woff2", weight: "600", style: "normal" },
    { path: "./fonts/titillium-web-700.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-ui",
  display: "swap",
});

const geistMono = localFont({
  src: "./fonts/geist-mono-variable.woff2",
  weight: "100 900",
  variable: "--font-geist-mono",
  display: "swap",
});

const chakraPetch = localFont({
  src: [
    { path: "./fonts/chakra-petch-600-normal.woff2", weight: "600", style: "normal" },
    { path: "./fonts/chakra-petch-600-italic.woff2", weight: "600", style: "italic" },
    { path: "./fonts/chakra-petch-700-normal.woff2", weight: "700", style: "normal" },
    { path: "./fonts/chakra-petch-700-italic.woff2", weight: "700", style: "italic" },
  ],
  variable: "--font-chakra",
  display: "swap",
});

// Horizon pass: the condensed heavy face of the menu tiles and screen titles (Big Shoulders Display, SIL OFL 1.1)
const bigShoulders = localFont({
  src: "./fonts/big-shoulders-display-variable.woff2",
  weight: "100 900",
  variable: "--font-tile",
  display: "swap",
});

const BUILD_ID = buildIdFromEnv();

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: SITE_TITLE, template: `%s | ${SITE_NAME}` },
  description: SITE_DESCRIPTION,
  applicationName: SITE_NAME,
  keywords: ["F1 strategy", "race strategy", "pit stop strategy", "tyre strategy", "race simulator", "2026 F1", "WebGL"],
  authors: [{ name: SITE_NAME, url: REPO_URL }],
  creator: SITE_NAME,
  category: "sports",
  alternates: { canonical: "/" },
  robots: {
    index: true,
    follow: true,
    googleBot: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1, "max-video-preview": -1 },
  },
  openGraph: {
    type: "website",
    url: "/",
    siteName: SITE_NAME,
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    locale: "en_US",
  },
  twitter: { card: "summary_large_image", title: SITE_TITLE, description: SITE_DESCRIPTION },
  // The deployed build's commit (src/lib/build-id.ts), read from the page by the usage counter and the update check
  // rather than built into the game's script, so a deploy doesn't change the game's cached files
  ...(BUILD_ID ? { other: { "lc-build": BUILD_ID } } : {}),
  // A text favicon ("PF", site.ts): the snapshot carries no brand image files
  icons: { icon: [{ url: FAVICON_SVG, type: "image/svg+xml" }] },
};

export const viewport: Viewport = {
  // ui-allow: hex-in-style the browser chrome's colour is metadata, which cannot read a CSS token (lc-void)
  themeColor: "#08090D",
  colorScheme: "dark",
  // Draw under the notch, Dynamic Island and home indicator: the scene runs edge to edge and the UI keeps
  // to the safe area by itself (.lc-safe-frame, env(safe-area-inset-*); docs/DESIGN.md §9)
  viewportFit: "cover",
};

// schema.org description of the app for search results
const jsonLd = {
  "@context": "https://schema.org",
  "@type": ["VideoGame", "WebApplication"],
  name: SITE_NAME,
  url: `${SITE_URL}/`,
  description: SITE_DESCRIPTION,
  applicationCategory: "GameApplication",
  genre: ["Racing", "Simulation"],
  gamePlatform: "Web browser",
  operatingSystem: "Any (runs in a WebGL2 browser)",
  playMode: ["SinglePlayer"],
  isAccessibleForFree: true,
  codeRepository: REPO_URL,
  sameAs: [REPO_URL],
  author: { "@type": "Organization", name: SITE_NAME, url: REPO_URL },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`dark ${geist.variable} ${geistMono.variable} ${chakraPetch.variable} ${titillium.variable} ${saira.variable} ${bigShoulders.variable}`}
    >
      <body className="bg-lc-void text-lc-chalk antialiased">
        {/* Old links to "/" go on to the game at /play before the home page is drawn (forward-to-game.ts) */}
        <script dangerouslySetInnerHTML={{ __html: FORWARD_TO_GAME }} />
        <script
          type="application/ld+json"
          // Static data, escaped so it can't close the script element
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }}
        />
        {children}
      </body>
    </html>
  );
}


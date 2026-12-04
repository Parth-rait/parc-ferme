// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
import type { Metadata } from "next";
import { notFound } from "next/navigation";

// Parc Fermé has no press page: the upstream project's coverage and press kit are not ours to show. The address answers
// "not found"; CoverageList.tsx, press-ui.ts and src/lib/press.ts stay in the tree, unused.
export const metadata: Metadata = { title: "Page not found", robots: { index: false, follow: false } };

export default function PressPage() {
  notFound();
}

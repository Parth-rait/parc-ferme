// New in Parc Fermé (design): a logo slot. Shows an owner-supplied file from public/brand/ once it has loaded; until then,
// and when there is no file, a text mark in the team's colours. Claude does not draw logos; the owner drops the files in.
"use client";

import React, { useEffect, useState } from "react";
import { withBasePath } from "@/lib/base-path";
import { cx } from "./styles";

/** The logo files the owner has put in public/brand/ (listed in its manifest.json), fetched once: only those are requested */
let manifest: Promise<ReadonlySet<string>> | null = null;
function brandFiles(): Promise<ReadonlySet<string>> {
  manifest ??= fetch(withBasePath("/brand/manifest.json"))
    .then((r) => (r.ok ? (r.json() as Promise<{ files?: unknown }>) : { files: [] }))
    .then((m) => new Set(Array.isArray(m.files) ? m.files.filter((f): f is string => typeof f === "string") : []))
    .catch(() => new Set<string>());
  return manifest;
}

/** The first of these brand files (paths under public/brand/) that the manifest lists, as a URL; null until known or none */
export function useBrandFile(candidates: readonly string[]): string | null {
  const [url, setUrl] = useState<string | null>(null);
  const key = candidates.join("|");
  useEffect(() => {
    let live = true;
    void brandFiles().then((files) => {
      const hit = key.split("|").find((f) => f && files.has(f));
      if (live) setUrl(hit ? withBasePath(`/brand/${hit}`) : null);
    });
    return () => {
      live = false;
    };
  }, [key]);
  return url;
}

export const BrandMark: React.FC<{
  /** Path under public/brand/ (e.g. "teams/ferrari.svg") */
  file?: string;
  /** Fallback text (short team name) */
  text: string;
  color?: string;
  accent?: string;
  className?: string;
}> = ({ file, text, color = "var(--color-f1-red)", accent = "var(--color-lc-chalk)", className }) => {
  // Probe the file in the browser: the text mark shows until it loads, and stays when it doesn't (no broken image)
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    setSrc(null);
    if (!file) return;
    const url = withBasePath(`/brand/${file}`);
    let live = true;
    void brandFiles().then((files) => {
      if (!live || !files.has(file)) return;
      const img = new Image();
      img.onload = () => live && setSrc(url);
      img.src = url;
    });
    return () => {
      live = false;
    };
  }, [file]);
  if (src) {
    return (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={src} alt={text} className={cx("object-contain", className)} />
    );
  }
  return (
    <span className={cx("inline-flex items-center gap-1.5", className)} aria-label={text}>
      <span aria-hidden className="inline-block h-[1.4em] w-[0.45em] -skew-x-12" style={{ background: color, boxShadow: `0.22em 0 0 ${accent}` }} />
      <span className="f1-title ml-1 text-[0.8em] leading-none">{text}</span>
    </span>
  );
};

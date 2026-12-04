// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
import React from "react";

/*
 * Parc Fermé's wordmark and mark: plain text in the display font, no image files and no marks of any series or team.
 * The file keeps the name and the exports it had (`LibreCorsaLogo`, `LibreCorsaMark`, `LogoTone`) so every place that
 * draws the logo is unchanged; the drawing is new. The old emblem and outlined wordmark live on in ./logo/geometry.ts,
 * which `scripts/build-brand.ts` still reads.
 */

export type LogoTone = "on-dark" | "on-light" | "mono";

export interface LibreCorsaLogoProps {
  /**
   * - "full": mark + PARC FERMÉ wordmark + the product line
   * - "compact": mark + wordmark (headers, the HUD)
   * - "mark": the "PF" mark alone (wheel badge)
   */
  variant?: "full" | "compact" | "mark";
  /** Overall size of the lock-up (the mark alone is sized by className) */
  size?: "sm" | "md" | "lg";
  className?: string;
  subtitle?: string;
  /** "on-dark" (default), "on-light" (wordmark in void) or "mono" (everything in the current text colour) */
  tone?: LogoTone;
}

export interface LibreCorsaMarkProps {
  className?: string;
  /** Accessible name; an empty string makes the mark decorative */
  title?: string;
  tone?: LogoTone;
  /** Kept for callers of the old emblem; the text mark has one drawing */
  detail?: "auto" | "full" | "small";
}

/** The product line under the full lock-up */
export const PRODUCT_LINE = "A 2026 F1 race-strategy world";

const SIZES = {
  sm: { mark: "h-8 w-8", word: "text-lg", gap: "gap-2.5" },
  md: { mark: "h-11 w-11", word: "text-2xl", gap: "gap-3" },
  // lg shrinks on a phone (width) and a landscape phone (height) so the lock-up never runs off the screen
  lg: {
    mark: "h-[clamp(2.75rem,min(13vw,12vh),4rem)] w-[clamp(2.75rem,min(13vw,12vh),4rem)]",
    word: "text-[clamp(1.5rem,min(8.4vw,7vh),2.6rem)]",
    gap: "gap-[clamp(0.75rem,3.5vw,1rem)]",
  },
} as const;

const TONES: Record<LogoTone, { tile: string; letters: string; word: string; shadow: string; tagline: string }> = {
  "on-dark": {
    tile: "fill-lc-carbon stroke-lc-keyline",
    letters: "fill-lc-chalk",
    word: "text-lc-chalk",
    // keeps the wordmark legible where the lock-up sits over the scene
    shadow: "drop-shadow-[0_2px_18px_color-mix(in_srgb,var(--color-lc-void)_60%,transparent)]",
    tagline: "text-lc-slate",
  },
  "on-light": {
    tile: "fill-lc-chalk stroke-lc-void",
    letters: "fill-lc-void",
    word: "text-lc-void",
    shadow: "",
    tagline: "text-lc-slate",
  },
  mono: { tile: "fill-none stroke-current", letters: "fill-current", word: "text-current", shadow: "", tagline: "" },
};

/** The "PF" mark: a rounded tile with the two letters in the display font */
export const LibreCorsaMark: React.FC<LibreCorsaMarkProps> = ({ className = "h-10 w-10", title = "Parc Fermé", tone = "on-dark" }) => {
  const t = TONES[tone];
  const a11y = title ? ({ role: "img", "aria-label": title } as const) : ({ "aria-hidden": true } as const);
  return (
    <svg viewBox="0 0 128 128" xmlns="http://www.w3.org/2000/svg" className={className} {...a11y}>
      <rect x="6" y="6" width="116" height="116" rx="22" strokeWidth="4" className={t.tile} />
      <text
        x="64"
        y="84"
        textAnchor="middle"
        fontSize="60"
        fontWeight="700"
        fontStyle="italic"
        className={t.letters}
        style={{ fontFamily: 'var(--font-chakra), "Segoe UI", system-ui, sans-serif' }}
      >
        PF
      </text>
    </svg>
  );
};

export const LibreCorsaLogo: React.FC<LibreCorsaLogoProps> = ({
  variant = "full",
  size,
  className = "",
  subtitle = PRODUCT_LINE,
  tone = "on-dark",
}) => {
  if (variant === "mark") return <LibreCorsaMark className={className || "h-10 w-10"} tone={tone} />;
  const s = SIZES[size ?? (variant === "compact" ? "sm" : "md")];
  const t = TONES[tone];

  return (
    <div translate="no" className={`inline-flex max-w-full items-center select-none ${s.gap} ${className}`}>
      <LibreCorsaMark className={`${s.mark} shrink-0`} title="" tone={tone} />
      <div className="flex min-w-0 flex-col justify-center">
        <div className={s.word}>
          <span
            role="img"
            aria-label="Parc Fermé"
            className={`lc-disp block whitespace-nowrap leading-none tracking-[0.04em] ${t.word} ${t.shadow}`}
          >
            Parc Fermé
          </span>
        </div>
        {variant === "full" ? (
          <span className={`mt-2 font-lc-mono text-[11px] font-bold tracking-[0.24em] text-balance uppercase ${t.tagline}`}>{subtitle}</span>
        ) : null}
      </div>
    </div>
  );
};

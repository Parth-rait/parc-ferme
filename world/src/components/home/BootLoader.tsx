// New in Parc Fermé (design, Horizon pass): the game's boot loading screen, shown once per browser session over the
// home hub. It really loads what the menus show first (the team car renders, the menu art and the fonts) and counts
// them; once they are in, any key, click, tap or controller button starts. Behind it the Blender studio car turns through
// every livery a player can pick, one still at a time. Look and loading only: no game logic.
"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { connectedPads } from "@/lib/input/device-input";
import { padPressTracker } from "@/components/menu/useMenuNav";
import { useInputMode } from "@/components/menu/input-mode";
import { PadGlyph } from "@/components/ui/prompts";
import { FIELD_TEAMS } from "@/data/field";
import { withBasePath } from "@/lib/base-path";
import { RENDERED_LIVERIES, liveryArt } from "@/data/livery-renders";

const SEEN_KEY = "parcferme.booted";

const TIPS = [
  "Q and E, or LB and RB on a controller, switch between sections.",
  "Pick a team on Teams: its car and livery follow you onto the track.",
  "Quick Race writes the game's own race setup, so the race starts on what you set there.",
  "In the Garage, click a part on the car to open its data.",
  "Drive now skips the menus and puts you on track with your current picks.",
  "Every lap time here is modelled by the simulator, not taken from a real race.",
];

/** The stills behind the loader: every rendered livery, front three-quarter, then side on, in turn */
const SLIDES = RENDERED_LIVERIES.flatMap((id) => [liveryArt(id, "front"), liveryArt(id, "side")]).filter((u): u is string => !!u);

/** What the menus draw first: preloaded and counted */
const ASSETS = [
  ...SLIDES,
  ...RENDERED_LIVERIES.map((id) => liveryArt(id, "blur")).filter((u): u is string => !!u),
  ...FIELD_TEAMS.map((t) => withBasePath(`/teams/${t.slug}.webp`)),
];

function preload(src: string): Promise<void> {
  return new Promise((resolve) => {
    const img = new Image();
    img.decoding = "async";
    img.onload = img.onerror = () => resolve();
    img.src = src;
  });
}

export const BootLoader: React.FC = () => {
  // Drawn by default, so the hub never flashes before it; a session that has seen it drops it on mount
  const [shown, setShown] = useState(true);
  const [leaving, setLeaving] = useState(false);
  const [loaded, setLoaded] = useState(0);
  const [tip, setTip] = useState(0);
  const [slide, setSlide] = useState(0);
  const leavingRef = useRef(false);
  const total = ASSETS.length + 1;
  const ready = loaded >= total;
  const { family } = useInputMode();

  useEffect(() => {
    try {
      if (sessionStorage.getItem(SEEN_KEY)) {
        setShown(false);
        return;
      }
    } catch {
      // Storage unavailable: show it this time
    }
    let alive = true;
    const bump = () => alive && setLoaded((n) => n + 1);
    for (const a of ASSETS) void preload(a).then(bump);
    void (document.fonts?.ready ?? Promise.resolve()).then(bump);
    setTip(Math.floor(Math.random() * TIPS.length));
    setSlide(Math.floor(Math.random() * RENDERED_LIVERIES.length) * 2);
    const id = window.setInterval(() => {
      setTip((t) => (t + 1) % TIPS.length);
      setSlide((n) => (n + 1) % SLIDES.length);
    }, 4200);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  const start = useCallback(() => {
    if (leavingRef.current) return;
    leavingRef.current = true;
    try {
      sessionStorage.setItem(SEEN_KEY, "1");
    } catch {
      // Storage unavailable: it shows again next visit
    }
    setLeaving(true);
    window.setTimeout(() => setShown(false), 480);
  }, []);

  // While it is up it owns the keys (capture, so the hub's own shortcuts never see the press that starts)
  useEffect(() => {
    if (!shown) return;
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (ready && !e.repeat) start();
    };
    window.addEventListener("keydown", onKey, true);
    let raf = 0;
    const pressed = padPressTracker();
    const poll = () => {
      raf = requestAnimationFrame(poll);
      if (pressed(connectedPads()) && ready) start();
    };
    raf = requestAnimationFrame(poll);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      cancelAnimationFrame(raf);
    };
  }, [shown, ready, start]);

  if (!shown) return null;
  const pct = Math.round((Math.min(loaded, total) / total) * 100);
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Parc Fermé is loading"
      onPointerDown={() => ready && start()}
      className={`fixed inset-0 z-(--z-lc-loading) overflow-hidden bg-fh-night text-white transition-opacity duration-500 ${leaving ? "opacity-0" : "opacity-100"} ${ready ? "cursor-pointer" : ""}`}
    >
      {/* The car from the studio (the Blender car in each livery in turn), slowly pushing in */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img key={slide} aria-hidden src={SLIDES[slide] ?? withBasePath("/menu-art/whatif-front.webp")} alt="" className="fh-load-photo fh-slide" />
      <div aria-hidden className="absolute inset-0 bg-linear-to-t from-black/90 via-black/20 to-black/40" />
      <div aria-hidden className="absolute inset-0 bg-linear-to-r from-black/70 via-transparent to-transparent" />

      <div className="absolute top-[max(2.5vh,env(safe-area-inset-top))] left-[max(3vw,env(safe-area-inset-left))]">
        <span className="fh-brand">
          <span aria-hidden className="fh-brand-mark" />
          Parc Fermé
        </span>
      </div>

      {/* Bottom left: the event card, as on FH5's load screens */}
      <div className="fh-fade-in absolute bottom-[max(6vh,env(safe-area-inset-bottom))] left-[max(3vw,env(safe-area-inset-left))] flex max-w-[min(44rem,90%)] flex-col gap-2">
        <span className="fh-label">2026 season</span>
        <h1 className="fh-title text-[clamp(48px,11vh,128px)]">
          Parc
          <br />
          Fermé
        </h1>
        <p className="m-0 text-[clamp(14px,2vh,22px)] font-bold tracking-wide uppercase">A 2026 F1 race-strategy world</p>
        <div className="fh-panel mt-3 max-w-[38rem]">
          <div className="fh-panel-head fh-panel-head--plum">Tip</div>
          <p key={tip} className="fh-fade-in m-0 px-3 py-2.5 text-[clamp(13px,1.8vh,18px)] leading-snug">
            {TIPS[tip]}
          </p>
        </div>
      </div>

      {/* Bottom right: the ring and the count, then the prompt */}
      <div className="absolute right-[max(3vw,env(safe-area-inset-right))] bottom-[max(6vh,env(safe-area-inset-bottom))] flex w-[min(22rem,40vw)] flex-col items-end gap-3 max-sm:w-[calc(100%-6vw)]">
        <span className="sr-only" aria-live="polite">
          {ready ? "Ready. Press any key, click, tap or press a controller button to start." : ""}
        </span>
        {ready ? (
          <span className="fh-pulse flex flex-col items-end gap-1 text-right">
            <span className="fh-title text-[clamp(22px,3.6vh,40px)]">
              <span className="pointer-coarse:hidden">Press any key</span>
              <span className="hidden pointer-coarse:inline">Tap to start</span>
            </span>
            <span className="inline-flex items-center gap-1.5 text-[clamp(12px,1.5vh,15px)] font-semibold text-white/80">
              A key, a click, <PadGlyph button="a" family={family} /> or any wheel button
            </span>
          </span>
        ) : (
          <span className="flex items-center gap-3">
            <span className="text-right">
              <span className="block font-[family-name:var(--font-tile)] text-[clamp(18px,2.8vh,30px)] font-extrabold uppercase">Loading</span>
              <span className="lc-mono block text-[clamp(12px,1.5vh,15px)] text-white/70">{pct}%</span>
            </span>
            <span aria-hidden className="fh-ring" />
          </span>
        )}
        <div
          role="progressbar"
          aria-label="Loading the menus"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          className="fh-bar w-full"
        >
          <span style={{ width: `${pct}%` }} />
        </div>
      </div>
    </div>
  );
};

// Modified by Parc Fermé (design): colour tokens; Horizon pass load screen (the Blender studio car in the livery raced, event card, ring spinner) with the player's team car (static render) and team line, no change to the simulation; see world/UPSTREAM.md.
"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BASE_ALTITUDE_M, type BuiltTrackData, DEFAULT_TRACK_ID, TURN_METADATA } from "@/lib/track-data";
import { getTrackInfo } from "@/lib/track-registry";
import { formatMegabytes, useAssetProgress, type AssetTask } from "@/lib/loading/asset-progress";
import { connectedPads } from "@/lib/input/device-input";
import { enterFullscreenOnTouch } from "@/lib/install-app";
import { padPressTracker } from "./useMenuNav";
import { withBasePath } from "@/lib/base-path";
import { liveryArt, teamLiveryId } from "@/data/livery-renders";
import { TeamCar } from "@/components/home/TeamsPanel";
import { useBrandFile } from "@/components/ui/BrandMark";
import { FIELD_TEAMS, type FieldTeam } from "@/data/field";
import { lookForDriver, lookForTeam } from "@/data/team-looks";
import { loadPlayerSettings } from "@/lib/settings/player-settings";
import { Meter } from "@/components/ui";
import { Icon } from "@/components/ui/icons";
import { PadGlyph } from "@/components/ui/prompts";
import { useInputMode } from "./input-mode";
import { useUnits } from "@/lib/settings/ui-prefs";
import { DISTANCE_LABEL, distanceIn } from "@/lib/settings/units";

const TIPS = [
  "Esc pauses: the Garage, corner practice and AI races are all there.",
  "Brake in a straight line, then trail off the pedal as you turn into the apex.",
  "Press C to cycle cameras: cockpit, T-cam, chase and trackside TV.",
  "The racing line turns red where you need to brake. Press R to hide it once you know the circuit.",
  "On a controller, the steering assist keeps the front tyres at their grip limit.",
  "Use the boost on the straights; the battery recharges under braking.",
  "Switch between open-wheelers, GT3s and road cars from the Car menu.",
];

/** A tip for a circuit high enough for the thin air to matter (to the nearest 50 m) */
const altitudeTip = (m: number) =>
  `This circuit sits ${(Math.round(m / 50) * 50).toLocaleString("en-US")} m above sea level: thinner air means less downforce and less drag than you expect.`;

const LIGHTS = 5;

/** One line of status: what is arriving now, with its size where it is known */
function statusLine(tasks: readonly AssetTask[]): string {
  const now = tasks.find((t) => t.status === "loading") ?? tasks.find((t) => t.status === "pending");
  if (!now) return "Everything is in";
  if (now.id === "shaders") return now.status === "loading" ? "Preparing the shaders" : "Waiting to prepare the shaders";
  if (now.status === "pending") return `${now.label}: queued`;
  return now.totalBytes > 0
    ? `${now.label}: ${formatMegabytes(now.loadedBytes)} of ${formatMegabytes(now.totalBytes)} MB`
    : `${now.label}: loading`;
}

/** Shown once loaded; touch screens are told to tap */
const ContinuePrompt: React.FC = () => {
  const { family } = useInputMode();
  return (
    <div className="flex flex-col items-end gap-2 text-right">
      <span className="fh-title fh-pulse text-[clamp(24px,4vh,44px)]">
        <span className="pointer-coarse:hidden">Press any key to enter the track</span>
        <span className="hidden pointer-coarse:inline">Tap to enter the track</span>
      </span>
      <span className="inline-flex flex-wrap items-center justify-end gap-1.5 text-[clamp(12px,1.5vh,15px)] font-semibold text-white/80">
        <span className="pointer-coarse:hidden">A key, a click,</span>
        <span className="hidden pointer-coarse:inline">A tap, a key,</span>
        <PadGlyph button="a" family={family} />
        or any wheel button
      </span>
    </div>
  );
};

/** One start-light column (two lamps) inside the pill */
const LightColumn: React.FC<{ lit: boolean; ready: boolean }> = ({ lit, ready }) => {
  // Real start lights: red lamps, out for the go (green here, once everything is in)
  const lamp = `size-4.5 rounded-full transition-[background-color,box-shadow] duration-300 sm:size-5.5 phone:size-4.5 ${
    ready
      ? "bg-lc-gain shadow-[0_0_14px_var(--color-lc-gain)]"
      : lit
        ? "bg-lc-crimson shadow-[0_0_16px_var(--color-lc-crimson)]"
        : "bg-lc-titanium inset-shadow-sm inset-shadow-lc-void"
  }`;
  return (
    <span className="flex flex-col gap-1.5 rounded-full bg-lc-void p-1.5">
      <span className={lamp} />
      <span className={lamp} />
    </span>
  );
};

/**
 * Full-screen LibreCorsa loading screen: the circuit draws itself in Corsa Volt as the assets arrive and the
 * five start lights fill; once everything is ready the lights go out and any key / click / controller button continues.
 */
export const LoadingScreen: React.FC<{
  track: BuiltTrackData;
  ready: boolean;
  /** Called synchronously inside the user gesture (audio unlock) */
  onStart: () => void;
  /** Called once the fade-out has finished */
  onDone: () => void;
}> = ({ track, ready, onStart, onDone }) => {
  const progress = useAssetProgress();
  const units = useUnits();
  const tips = useMemo(() => (BASE_ALTITUDE_M >= 1000 ? [altitudeTip(BASE_ALTITUDE_M), ...TIPS] : TIPS), []);
  const [tip, setTip] = useState(0);
  const [leaving, setLeaving] = useState(false);
  const leavingRef = useRef(false);
  // The fade's end; cleared only on unmount (the listeners' effect can re-run mid-fade and must not drop it)
  const doneTimer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (doneTimer.current !== null) window.clearTimeout(doneTimer.current);
    },
    []
  );
  const shown = ready ? 1 : progress.progress;
  const trackInfo = getTrackInfo(track.id ?? DEFAULT_TRACK_ID);

  const circuit = useMemo(() => {
    // A hill climb draws its run, from the start line to the finish, not the loop its data closes
    const finishS = track.pointToPoint?.finishS;
    const samples = finishS === undefined ? track.samples : track.samples.filter((s) => s.s <= finishS);
    let minX = Infinity;
    let maxX = -Infinity;
    let minZ = Infinity;
    let maxZ = -Infinity;
    for (const s of samples) {
      minX = Math.min(minX, s.position.x);
      maxX = Math.max(maxX, s.position.x);
      minZ = Math.min(minZ, s.position.z);
      maxZ = Math.max(maxZ, s.position.z);
    }
    const size = Math.max(maxX - minX, maxZ - minZ);
    const ox = (size - (maxX - minX)) / 2;
    const oz = (size - (maxZ - minZ)) / 2;
    const pts = samples
      .filter((_, i) => i % 3 === 0)
      .map((s) => [((s.position.x - minX + ox) / size) * 100, ((s.position.z - minZ + oz) / size) * 100] as const);
    const d = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(2)} ${y.toFixed(2)}`).join(" ");
    return { d: finishS === undefined ? `${d} Z` : d, pts };
  }, [track]);
  const outline = circuit.d;
  // Start / finish marker across the first segment, and the comet at the drawing's leading edge
  const sf = useMemo(() => {
    const [a, b] = [circuit.pts[0], circuit.pts[1] ?? circuit.pts[0]];
    if (!a) return null;
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const nx = -(b[1] - a[1]) / len;
    const ny = (b[0] - a[0]) / len;
    // Label on the side of the line that faces away from the circuit's centre
    const out = (a[0] - 50) * nx + (a[1] - 50) * ny >= 0 ? 1 : -1;
    return { x: a[0], y: a[1], nx, ny, out };
  }, [circuit]);
  const comet = circuit.pts.length
    ? circuit.pts[Math.min(circuit.pts.length - 1, Math.floor(shown * circuit.pts.length))]
    : null;

  useEffect(() => {
    setTip(Math.floor(Math.random() * tips.length));
    const id = window.setInterval(() => setTip((t) => (t + 1) % tips.length), 5200);
    return () => window.clearInterval(id);
  }, [tips]);

  // The press that leaves: one only, and the screen always goes, whatever the start (audio unlock) does
  const start = useCallback(() => {
    if (!ready || leavingRef.current) return;
    leavingRef.current = true;
    try {
      onStart();
    } catch (err) {
      console.warn("Loading screen start failed; leaving it anyway", err);
    }
    // A phone or tablet tab goes full screen on this tap, after the audio unlock: a fullscreen request uses up the
    // tap's user activation, and starting the sound does not, so both get it in this order. From the pad poll there
    // is no activation, and the browser just says no (it never throws)
    enterFullscreenOnTouch();
    setLeaving(true);
    doneTimer.current = window.setTimeout(onDone, 520);
  }, [ready, onStart, onDone]);

  useEffect(() => {
    if (!ready) return;
    const onKey = (e: KeyboardEvent) => {
      // Only the key that starts is used up: during the fade the menu underneath already takes keys
      if (e.repeat || leavingRef.current) return;
      e.preventDefault();
      start();
    };
    const onPointer = (e: PointerEvent) => {
      if ((e.type === "pointerdown") === (e.pointerType === "mouse")) start();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onPointer);
    window.addEventListener("pointerup", onPointer);
    // A real press on some pad: not a release while another pad holds a button, nor a pad connecting with one held
    let raf = 0;
    const pressed = padPressTracker();
    const poll = () => {
      raf = requestAnimationFrame(poll);
      if (pressed(connectedPads())) start();
    };
    raf = requestAnimationFrame(poll);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("pointerup", onPointer);
      cancelAnimationFrame(raf);
    };
  }, [ready, start]);

  const litLights = ready ? 0 : Math.min(LIGHTS, Math.floor(shown * LIGHTS + 0.001));
  const lengthKm = (track.pointToPoint?.finishS ?? track.totalLengthM) / 1000;

  const tipText = tips[tip % tips.length];
  // The car on this screen: the team whose livery the player picked (player settings), else none
  const [heroTeam, setHeroTeam] = useState<FieldTeam | null>(null);
  // Horizon pass: the livery raced, for the Blender studio render of the car in it
  const [heroLivery, setHeroLivery] = useState<string | null>(null);
  useEffect(() => {
    try {
      const id = loadPlayerSettings().liveryId ?? "";
      setHeroTeam(FIELD_TEAMS.find((t) => `team-${t.slug}` === id) ?? null);
      setHeroLivery(id || null);
    } catch {
      // No saved settings: no car on this screen
    }
  }, []);
  const studio = liveryArt(heroLivery ?? (heroTeam ? teamLiveryId(heroTeam.slug) : "librecorsa"), "side");
  const teamLook = heroTeam ? lookForTeam(heroTeam) : null;
  const photo = useBrandFile(heroTeam ? [`photos/${heroTeam.slug}.jpg`, `photos/${heroTeam.slug}.webp`, "photos/loading.jpg", "photos/loading.webp"] : ["photos/loading.jpg", "photos/loading.webp"]);
  return (
    <div
      className={`lc-ui-zoom f1-stage pointer-events-auto fixed inset-0 z-50 flex flex-col overflow-hidden text-lc-chalk transition-opacity duration-500 ${
        leaving ? "opacity-0" : "opacity-100"
      }`}
    >
      {/* The one thing a player waits for here, read out once: the track is ready (not the percentage, which climbs) */}
      <span className="sr-only" aria-live="polite">
        {ready ? "Ready. Press any key, click, tap or press a controller button to enter the track." : ""}
      </span>

      {/* The circuit drawing itself, large on the right, where the circuit's picture sits on a console loading screen */}
      {/* Parc Fermé design pass 3: the player's car in its team livery (the static team render), on a glow in the team colour */}
      {/* The owner's own photo (public/brand/photos/, listed in the brand manifest) fills the screen when there is one */}
      {/* Horizon pass: the studio render of the car fills the screen behind, blurred like FH5's menus, unless the owner's photo is there */}
      {/* Horizon pass: else the Blender studio car in the livery raced, side on, full screen */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        aria-hidden
        src={photo ?? studio ?? withBasePath("/menu-art/whatif-side.webp")}
        alt=""
        className={`fh-load-photo pointer-events-none ${photo ? "opacity-70" : studio ? "opacity-80" : "opacity-45 blur-md"}`}
      />
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-linear-to-t from-black/85 via-black/25 to-black/45" />
      {photo ? <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-r from-black/85 via-black/40 to-transparent" /> : null}
      {!photo && !studio && teamLook && heroTeam ? (
        <div aria-hidden className="pointer-events-none absolute right-[2%] bottom-[8%] left-[34%] h-[58%] max-lg:left-[4%] max-lg:opacity-60">
          <div className="f1-glow absolute inset-x-[6%] bottom-0 h-2/3" style={{ ["--team-glow" as string]: teamLook.primary }} />
          <TeamCar team={heroTeam} eager className="relative mx-auto h-full w-auto max-w-full object-contain drop-shadow-[0_30px_40px_rgba(0,0,0,0.75)]" />
        </div>
      ) : null}
      <div className="pointer-events-none absolute top-[10%] right-[4%] h-[34%] w-[30%] flex items-center justify-center max-lg:hidden">
        <svg viewBox="-8 -8 116 116" className="h-full max-h-[70vh] w-auto overflow-visible" role="img" aria-label={`${trackInfo.name} drawing itself as it loads`}>
          <path d={outline} fill="none" stroke="var(--color-lc-carbon)" strokeWidth="5.6" strokeLinejoin="round" />
          <path d={outline} fill="none" stroke="var(--color-lc-keyline)" strokeWidth="1.6" strokeLinejoin="round" />
          <path
            d={outline}
            pathLength={1}
            fill="none"
            stroke="var(--color-lc-volt)"
            strokeWidth="1.6"
            strokeLinejoin="round"
            strokeLinecap="round"
            strokeDasharray="1 1"
            strokeDashoffset={1 - shown}
            style={{ transition: "stroke-dashoffset 300ms ease-out" }}
          />
          {!ready && comet ? <circle cx={comet[0]} cy={comet[1]} r="1.6" fill="var(--color-lc-chalk)" className="lc-breathe" /> : null}
          {sf ? (
            <line x1={sf.x - sf.nx * 3.4} y1={sf.y - sf.ny * 3.4} x2={sf.x + sf.nx * 3.4} y2={sf.y + sf.ny * 3.4} stroke="var(--color-lc-chalk)" strokeWidth="1.1" strokeLinecap="round" />
          ) : null}
        </svg>
      </div>

      {/* Top left: LOADING... in a pill with its spinner, the percentage, and the start lights */}
      <div className="absolute top-[max(1.5rem,env(safe-area-inset-top))] left-[max(1.5rem,env(safe-area-inset-left))] flex flex-wrap items-center gap-3">
        <span className="fh-chip h-10">
          <span aria-hidden className="fh-chip-mark" data-tone={ready ? "teal" : undefined}>
            {ready ? "GO" : "..."}
          </span>
          {ready ? "Ready" : "Loading"}
          <span className="lc-mono text-white/70">{Math.round(shown * 100)}%</span>
        </span>
        <div
          role="img"
          aria-label={ready ? "Start lights out: ready" : `Start lights: ${litLights} of ${LIGHTS}`}
          className="flex gap-1.5 rounded-full border border-white/15 bg-black/60 px-2 py-1.5 max-sm:hidden"
        >
          {Array.from({ length: LIGHTS }, (_, i) => (
            <LightColumn key={i} lit={i < litLights} ready={ready} />
          ))}
        </div>
      </div>
      <div className="absolute top-[max(1.5rem,env(safe-area-inset-top))] right-[max(1.5rem,env(safe-area-inset-right))]">
        <span className="fh-brand">
          <span aria-hidden className="fh-brand-mark" />
          Parc Fermé
        </span>
      </div>

      {/* Bottom left: a tip, a thin rule, the circuit's name big, and the mode and the conditions */}
      <div className="absolute bottom-[max(2.5rem,env(safe-area-inset-bottom))] left-[max(1.5rem,env(safe-area-inset-left))] flex max-w-[min(46rem,92%)] flex-col gap-3">
        <div>
          <span className="fh-label">Grand Prix</span>
          <h1 className="fh-title pt-2 text-[clamp(40px,8.5vh,100px)]">{trackInfo.name}</h1>
          <p className="m-0 pt-1 text-[clamp(16px,1.8vw,24px)] font-bold tracking-wide uppercase">
            Drive <span aria-hidden className="mx-2 text-fh-pink">|</span> Dry
            <span className="lc-mono ml-4 text-[13px] font-normal tracking-normal text-lc-slate normal-case">
              {distanceIn(lengthKm, units.speed).toFixed(2)} {DISTANCE_LABEL[units.speed]}, {TURN_METADATA.length} turns
            </span>
          </p>
        </div>
        {teamLook && heroTeam ? (
          <div className="fh-panel flex items-center gap-3 border-l-4 py-1.5 pr-4 pl-3" style={{ borderLeftColor: teamLook.primary }}>
            <span className="fh-label">Your car</span>
            <span className="text-[14px] font-bold uppercase">{teamLook.name}</span>
            <span className="text-[13px] text-lc-fog">{heroTeam.drivers.map((d) => lookForDriver(d).name).join(", ")}</span>
          </div>
        ) : null}
        <div key={tip} className={`fh-panel fh-fade-in max-w-[40rem] ${ready ? "max-sm:hidden" : ""}`}>
          <h2 className="fh-panel-head fh-panel-head--plum m-0">Tip</h2>
          <p className="m-0 px-3 py-2.5 text-[clamp(13px,1.7vh,17px)] leading-snug">{tipText}</p>
        </div>
        {progress.anyFailed ? (
          <p className="m-0 flex items-start gap-2 text-[13px] leading-snug text-lc-caution">
            <Icon name="warning" className="mt-px" />
            Some assets did not load; I am using the built-in geometry instead.
          </p>
        ) : null}
        <span className="sr-only">
          <Meter label={statusLine(progress.tasks)} value={shown} tone="info" stacked />
        </span>
      </div>

      {/* Bottom right: the prompt, as on every screen */}
      <div className="absolute right-[max(1.5rem,env(safe-area-inset-right))] bottom-[max(2.5rem,env(safe-area-inset-bottom))] flex w-[min(24rem,40vw)] flex-col items-end gap-3 max-sm:left-[max(1.5rem,env(safe-area-inset-left))] max-sm:w-auto">
        {ready ? (
          <ContinuePrompt />
        ) : (
          <span className="flex items-center gap-3">
            <span className="text-right">
              <span className="block font-[family-name:var(--font-tile)] text-[clamp(18px,2.8vh,30px)] font-extrabold uppercase">Loading</span>
              <span className="block max-w-[20rem] truncate text-[clamp(11px,1.4vh,14px)] text-white/70">{statusLine(progress.tasks)}</span>
            </span>
            <span aria-hidden className="fh-ring" />
          </span>
        )}
        <div aria-hidden className="fh-bar w-full">
          <span style={{ width: `${Math.round(shown * 100)}%` }} />
        </div>
      </div>
    </div>
  );
};

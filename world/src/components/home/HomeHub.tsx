// Modified by Parc Fermé (rebrand, design): UI name, links, credits, the arcade showroom (top bar, mode tiles, RACE button), the Teams carousel, the hero render and the Horizon pass shell (status chips, LB / RB tab strip, blurred world, prompt dock) only, no change to the simulation; see world/UPSTREAM.md.
"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { currentInputMode, useInputMode } from "@/components/menu/input-mode";
import { focusables, focusOnHover, useFocusNav } from "@/components/menu/useFocusNav";
import { LayoutChoice } from "@/components/LayoutChoice";
import { SourceChip } from "@/components/SourceChip";
import { Button, EmptyState, MediaTile, Segmented, Select, Tabs } from "@/components/ui";
import { Icon } from "@/components/ui/icons";
import { LibreCorsaLogo } from "@/components/ui/LibreCorsaLogo";
import { KeyCap, PadGlyph, PromptBar, type Prompt } from "@/components/ui/prompts";
import { CURSOR_TILE, cx, MOTION } from "@/components/ui/styles";
import { liveryArt, teamLiveryId } from "@/data/livery-renders";
import { withBasePath } from "@/lib/base-path";
import { useSavedInterfaceSettings, useUnits } from "@/lib/settings/ui-prefs";
import { DISTANCE_LABEL, distanceIn, SPEED_LABEL, speedIn } from "@/lib/settings/units";
import { ISSUES_URL, SITE_DESCRIPTION, SITE_TITLE } from "@/lib/site";
import { day, GRADE_NOTES, type HomeData, type HomeLayout, type HomeVenue, type WhatsNewDay } from "./home-data";
import { CarThumb, GradeBadge, GradeLegend, OutlineThumb } from "./home-ui";
import { LapMap } from "./LapMap";
import { HomeLapTimes } from "./HomeLapTimes";
import { PLAY_HREF, rememberPicks, storedPicks } from "./play";
import { TEXT_LINK } from "./SitePage";
import { CircuitSelect } from "./CircuitSelect";
import { GarageShowroom } from "./GarageShowroom";
import { HubGrid } from "./HubGrid";
import { BootLoader } from "./BootLoader";
import { QuickRace } from "./QuickRace";
import { TeamCar, TeamsPanel } from "./TeamsPanel";
import { FIELD_TEAMS, teamBySlug } from "@/data/field";
import { lookForTeam } from "@/data/team-looks";
import { loadPlayerSettings, savePlayerSettings } from "@/lib/settings/player-settings";

/*
 * The home page, laid out like a console racer's home hub. Sections across the top (Q / E, or a controller's
 * bumpers), big picture tiles underneath: Drive takes most of the screen, the circuit's lap runs in its own tile, the
 * car and the press sit beside it. Circuits and Cars are walls of picture tiles to pick from, each marked sim grade or
 * 3D model; Drive stays in the corner of every section and opens the game (/play) on the picks.
 *
 * A controller or the keyboard drives it like the game's own menus (useFocusNav): the D-pad, stick or arrows move a
 * volt cursor between tiles and cards, A / Enter picks, B / Esc goes back to Home, LB / RB or Q / E switch sections
 * and Start drives.
 */

/** The sections. "whats-new" has no tab of its own: it is the second page of Data, beside Lap times. */
type Tab = "home" | "quick" | "circuits" | "teams" | "cars" | "laps" | "whats-new" | "about";
/**
 * The tabs and where each leads. Home is the tile grid; Quick Race is the old Home (the picks, and Race); Race Weekend
 * is the circuit wall; Garage is the car wall; Data holds Lap times and What's new.
 */
const TABS: { id: Exclude<Tab, "whats-new">; label: string }[] = [
  { id: "home", label: "Home" },
  { id: "quick", label: "Quick Race" },
  { id: "circuits", label: "Race Weekend" },
  { id: "teams", label: "Teams" },
  { id: "cars", label: "Garage" },
  { id: "laps", label: "Data" },
  { id: "about", label: "About" },
];
/** Sections drawn as one edge-to-edge scene between the header and the action dock (no gutter) */
const FULL_SCREEN: ReadonlySet<Tab> = new Set<Tab>(["home", "teams", "quick", "cars"]);

/** The tab that lights for a section (What's new lives under Data) */
const tabOf = (t: Tab): Exclude<Tab, "whats-new"> => (t === "whats-new" ? "laps" : t);

/** The team picked on the Teams page (a slug), remembered in this browser; the home hero wears its car */
const TEAM_KEY = "parcferme.team";

/** The What's new feed the visitor last opened (its fingerprint), so a new or updated day lights the tab again */
const WHATS_NEW_SEEN_KEY = "librecorsa.whatsNewSeen";

/** A short fingerprint of the patch notes: any new or updated day changes it */
function whatsNewFingerprint(days: readonly WhatsNewDay[]): string {
  if (days.length === 0) return "";
  const input = days.map((d) => `${d.date}:${d.lastSha}`).join("\n");
  let hash = 0x811c9dc5;
  for (let i = 0; i < input.length; i++) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

/** The cyan dot after "What's new" while it holds notes the visitor has not opened (colour is not alone: it is named) */
const UNREAD_DOT = (
  <>
    <span aria-hidden className="relative inline-flex size-2 shrink-0">
      <span className="lc-ping absolute inset-0 rounded-full bg-lc-cyan motion-reduce:hidden" />
      <span className="relative size-2 rounded-full bg-lc-cyan" />
    </span>
    <span className="sr-only"> (unread updates)</span>
  </>
);

const GUTTER =
  "pl-[max(1.25rem,env(safe-area-inset-left))] pr-[max(1.25rem,env(safe-area-inset-right))] sm:pl-[max(2rem,env(safe-area-inset-left))] sm:pr-[max(2rem,env(safe-area-inset-right))]";
/**
 * A tile of the Home section: the card surface, its edge lighting under the pointer, the volt edge and halo under the
 * cursor (the kit's tile cursor)
 */
const TILE = cx(
  "group relative overflow-hidden rounded-lc-card border-[1.5px] border-lc-line bg-lc-carbon text-left text-lc-chalk no-underline hover:border-lc-keyline",
  MOTION,
  CURSOR_TILE,
);
/** A tile's way on ("Change circuit") */
const MORE = "inline-flex items-center gap-1 text-[13px] font-semibold text-lc-fog transition-colors duration-200 group-hover:text-lc-chalk group-focus:text-lc-chalk";
/** The titles of the smaller Home tiles */
const TILE_TITLE = "lc-disp text-[22px] leading-[1.05]";
/** The page's panel id, which the tabs control and the skip link lands on */
const PANEL_ID = "home-panel";

/** The Circuits filters: one pick each, narrowing the wall together */
type VenueFilterKey = "type" | "country" | "modder";
const VENUE_FILTERS: readonly { key: VenueFilterKey; all: string; label: string; of: (v: HomeVenue) => readonly string[] }[] = [
  { key: "type", all: "All types", label: "Type", of: (v) => v.types },
  { key: "country", all: "All locations", label: "Location", of: (v) => [v.country] },
  { key: "modder", all: "All modders", label: "Modder", of: (v) => v.modders },
];
const NO_VENUE_FILTERS: Record<VenueFilterKey, string> = { type: "", country: "", modder: "" };

export const HomeHub: React.FC<{ data: HomeData }> = ({ data }) => {
  const [tab, setTab] = useState<Tab>("home");
  // The red team until another is picked (the accent colour)
  const [teamSlug, setTeamSlug] = useState((FIELD_TEAMS.find((t) => t.slug === "scuderia-rosso") ?? FIELD_TEAMS[0]).slug);
  const team = teamBySlug(teamSlug) ?? FIELD_TEAMS[0];
  useEffect(() => {
    try {
      const saved = localStorage.getItem(TEAM_KEY);
      if (teamBySlug(saved)) setTeamSlug(saved as string);
    } catch {
      // Storage unavailable: the first team's car
    }
  }, []);
  // The car's livery for the race (player settings' liveryId): a team pick dresses the car in that team's livery; the
  // Garage's Livery tab can pick another
  const [liveryId, setLiveryId] = useState<string | null>(null);
  useEffect(() => {
    try {
      setLiveryId(loadPlayerSettings().liveryId);
    } catch {
      // No saved settings: the team's livery
    }
  }, []);
  const pickLivery = useCallback((id: string) => {
    setLiveryId(id);
    try {
      savePlayerSettings({ ...loadPlayerSettings(), liveryId: id });
    } catch {
      // Storage unavailable: the pick lasts for this visit
    }
  }, []);
  const pickTeam = useCallback(
    (slug: string) => {
      setTeamSlug(slug);
      try {
        localStorage.setItem(TEAM_KEY, slug);
      } catch {
        // Storage unavailable: the pick lasts for this visit
      }
      pickLivery(`team-${slug}`);
    },
    [pickLivery]
  );
  const [layoutId, setLayoutId] = useState(data.defaultTrackId);
  const [carId, setCarId] = useState(data.defaultCarId);
  const { mode, family } = useInputMode();
  const pad = mode === "pad";
  useSavedInterfaceSettings();
  const units = useUnits();
  const rootRef = useRef<HTMLDivElement | null>(null);
  const driveRef = useRef<HTMLAnchorElement | null>(null);
  /** Enter with nothing focused, or the controller's Start: races from Quick Race (its START RACE), else opens Quick Race */
  const startOrSetup = useRef<() => void>(() => {});
  /** Set when a section is opened from the controller or keys: the cursor moves into it once it has rendered */
  const focusOnOpen = useRef(false);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const speedRef = useRef<HTMLSpanElement | null>(null);
  /** The Lap times board is on screen (the prompt bar then names its page keys) */
  const [boardShown, setBoardShown] = useState(false);
  /** Every layout for the board's circuit picker, named with its layout where a venue has more than one */
  const boardCircuits = useMemo(
    () =>
      data.venues
        .flatMap((v) => v.layouts.map((l) => ({ id: l.id, label: v.layouts.length > 1 ? `${v.name} · ${l.layout}` : v.name })))
        .sort((a, b) => a.label.localeCompare(b.label)),
    [data.venues],
  );

  /** What's new holds notes this visitor has not opened yet */
  const [unseenUpdates, setUnseenUpdates] = useState(false);
  const whatsNewToken = useMemo(() => whatsNewFingerprint(data.whatsNew), [data.whatsNew]);
  useEffect(() => {
    if (!whatsNewToken) return;
    try {
      setUnseenUpdates(localStorage.getItem(WHATS_NEW_SEEN_KEY) !== whatsNewToken);
    } catch {
      setUnseenUpdates(true);
    }
  }, [whatsNewToken]);
  // Opening the section marks this feed read
  useEffect(() => {
    if (tab !== "whats-new" || !whatsNewToken) return;
    setUnseenUpdates(false);
    try {
      localStorage.setItem(WHATS_NEW_SEEN_KEY, whatsNewToken);
    } catch {
      // Storage unavailable: the dot stays off for this visit
    }
  }, [tab, whatsNewToken]);

  // A returning player's last circuit and car (the page is built with the defaults)
  useEffect(() => {
    const { trackId, carId: stored } = storedPicks();
    if (trackId && data.venues.some((v) => v.layouts.some((l) => l.id === trackId))) setLayoutId(trackId);
    if (stored && data.cars.some((c) => c.id === stored)) setCarId(stored);
  }, [data.venues, data.cars]);

  const [venueFilters, setVenueFilters] = useState(NO_VENUE_FILTERS);
  /** The venues the filters leave, `except` one of them (for that filter's own options and their counts) */
  const venuesWith = (except?: VenueFilterKey) =>
    data.venues.filter((v) => VENUE_FILTERS.every((f) => f.key === except || !venueFilters[f.key] || f.of(v).includes(venueFilters[f.key])));
  const shownVenues = venuesWith();
  const venuesFiltered = VENUE_FILTERS.some((f) => venueFilters[f.key]);

  const venue = data.venues.find((v) => v.layouts.some((l) => l.id === layoutId)) ?? data.venues[0];
  const layout = venue.layouts.find((l) => l.id === layoutId) ?? venue.layouts[0];
  const car = data.cars.find((c) => c.id === carId) ?? data.cars[0];
  const picks = { trackId: layout.id, carId: car.id };
  const tabs = useMemo(() => TABS.map((t) => (t.id === "laps" && unseenUpdates ? { ...t, badge: UNREAD_DOT } : t)), [unseenUpdates]);
  /** A layout's length and corners, in the player's units */
  const lengthOf = (l: HomeLayout) =>
    `${distanceIn(l.lengthM / 1000, units.speed).toFixed(2)} ${DISTANCE_LABEL[units.speed]}, ${l.turns} turns`;

  const go = useCallback((next: Tab, moveCursor = false) => {
    focusOnOpen.current = moveCursor && currentInputMode() !== "pointer";
    setTab(next);
    panelRef.current?.scrollTo({ top: 0 });
  }, []);
  const cycle = useCallback(
    (by: 1 | -1) => {
      const at = TABS.findIndex((t) => t.id === tabOf(tab));
      go(TABS[(at + by + TABS.length) % TABS.length].id, true);
    },
    [tab, go]
  );

  // A section opened from the controller or keys starts on what is in use there (Drive, the circuit, the car)
  useEffect(() => {
    if (!focusOnOpen.current) return;
    focusOnOpen.current = false;
    const panel = panelRef.current;
    if (!panel) return;
    const items = focusables(panel);
    const el = items.find((x) => x.hasAttribute("data-nav-default")) ?? items[0];
    if (!el) return;
    (el.focus as (o?: object) => void)({ preventScroll: true, focusVisible: true });
    el.scrollIntoView({ block: "nearest" });
  }, [tab]);

  // Enter with nothing focused is Drive (with a control focused, Enter presses that control)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Enter" || e.metaKey || e.ctrlKey || e.altKey) return;
      if (document.activeElement && document.activeElement !== document.body) return;
      e.preventDefault();
      startOrSetup.current();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  startOrSetup.current = () => (tab === "quick" ? driveRef.current?.click() : go("quick", true));

  useFocusNav(rootRef, {
    onPrevTab: () => cycle(-1),
    onNextTab: () => cycle(1),
    onStart: () => startOrSetup.current(),
    onBack: () => {
      if (tab !== "home") go("home", true);
    },
    // Nothing is focused until the controller or the keys are used: a mouse visitor sees no cursor
    autoFocus: false,
  });

  /** The two pages of Data: the online lap board and the change notes */
  const dataSwitch = (
    <div className="flex flex-col gap-3 pb-4">
      <span className="fh-label">Data</span>
      <Segmented
        aria-label="Data pages"
        size="sm"
        value={tab === "whats-new" ? "whats-new" : "laps"}
        onChange={(id) => go(id as Tab)}
        options={[
          { id: "laps", label: "Lap times" },
          { id: "whats-new", label: <>What&apos;s new{unseenUpdates ? UNREAD_DOT : null}</> },
        ]}
      />
      {tab === "laps" && !boardShown ? (
        <div className="fh-panel max-w-[640px]">
          <div className="fh-panel-head fh-panel-head--plum">Lap times</div>
          <p className="fh-callout m-0">The lap board is online: it fills in when this copy is connected to the online service.</p>
          <p className="m-0 px-3 py-3 text-[clamp(12px,1.55vh,15px)] leading-relaxed text-lc-fog">
            Your own laps are still saved in the game. Open them from Lap times on the game&apos;s main menu.
          </p>
        </div>
      ) : null}
    </div>
  );

  /** The prompts along the bottom: the controller's buttons once one is used, else the keys */
  // The lap times' pages turn with the triggers (Z / C) while the board is on the Lap times section
  const pagePrompt: Prompt[] = tab === "laps" && boardShown ? [{ action: "pages", label: "Lap times page" }] : [];
  const prompts: Prompt[] = pad
    ? [
        { action: "move", label: "Move" },
        { action: "select", label: "Select" },
        ...(tab !== "home" ? [{ action: "back", label: "Back" } as const] : []),
        { action: "tabs", label: "Switch section" },
        ...pagePrompt,
        { action: "start", label: "Race" },
      ]
    : [
        { action: "select", label: "Select" },
        { action: "back", label: "Back" },
        { action: "tabs", label: "Switch section" },
        ...pagePrompt,
      ];

  return (
    <>
      {/* The boot loading screen, once per session (Horizon pass) */}
      <BootLoader />
      <div className="sr-only focus-within:not-sr-only focus-within:fixed focus-within:top-3 focus-within:left-3 focus-within:z-(--z-lc-notice)">
        <Button href={`#${PANEL_ID}`} native variant="secondary" size="sm">
          Skip to content
        </Button>
      </div>
      <div
        ref={rootRef}
        className="fh-stage relative flex h-dvh flex-col text-lc-chalk"
        // The blurred world behind the menus: the Blender studio car in the livery on show (the Garage: the one raced;
        // elsewhere the team's), over the plain studio render when a livery has no render
        style={{
          ["--fh-bg" as string]: [
            liveryArt(tab === "cars" ? (liveryId ?? teamLiveryId(team.slug)) : teamLiveryId(team.slug), "blur"),
            withBasePath(tab === "cars" ? "/menu-art/whatif-side-blur.webp" : "/menu-art/whatif-front-blur.webp"),
          ]
            .filter(Boolean)
            .map((u) => `url(${u})`)
            .join(", "),
        }}
      >
        {/* Read by screen readers and search engines */}
        <h1 className="sr-only">{SITE_TITLE}</h1>
        <p className="sr-only">{SITE_DESCRIPTION}</p>

        {/* One shell on every section (Horizon pass): the status chips, the LB / RB tab strip, the section, the prompt dock */}
        <header className={`relative z-20 flex shrink-0 flex-col gap-[1.4vh] pt-[max(1.6vh,env(safe-area-inset-top))] ${GUTTER}`}>
          <div className="fh-status flex-wrap">
            <span className="fh-brand mr-2">
              <span aria-hidden className="fh-brand-mark" />
              Parc Fermé
            </span>
            <button
              type="button"
              onClick={() => go("teams", true)}
              onPointerEnter={focusOnHover}
              aria-label={`Team: ${lookForTeam(team).name}. Change team`}
              className="fh-chip"
            >
              <span aria-hidden className="fh-chip-mark">
                <span className="size-[1.2vh] min-h-2.5 min-w-2.5 rounded-full" style={{ background: lookForTeam(team).primary, boxShadow: "0 0 0 2px white" }} />
              </span>
              {lookForTeam(team).short}
            </button>
            <button type="button" onClick={() => go("cars", true)} onPointerEnter={focusOnHover} aria-label={`Car: ${car.title}. Open the Garage`} className="fh-chip max-md:hidden">
              <span aria-hidden className="fh-chip-mark" data-tone="sun">
                F1
              </span>
              {car.title}
            </button>
            <button
              type="button"
              onClick={() => go("circuits", true)}
              onPointerEnter={focusOnHover}
              aria-label={`Circuit: ${venue.name}, ${layout.layout}. Open Race Weekend`}
              className="fh-chip max-lg:hidden"
            >
              <span aria-hidden className="fh-chip-mark" data-tone="teal">
                <Icon name="trackCircuit" size="sm" />
              </span>
              {venue.name}, {layout.layout}
            </button>
            <span className="fh-chip ml-auto max-sm:hidden">
              <Icon name="time" size="sm" />
              2026 season
            </span>
          </div>
          <div role="tablist" aria-label="Sections" className="fh-tabs self-center max-md:self-stretch max-md:overflow-x-auto">
            <button type="button" tabIndex={-1} aria-label="Previous section" onClick={() => cycle(-1)} className="fh-bumper">
              {pad ? "LB" : "Q"}
            </button>
            {tabs.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={tabOf(tab) === t.id}
                aria-controls={PANEL_ID}
                onClick={(e) => {
                  go(t.id);
                  if (e.detail > 0) e.currentTarget.blur();
                }}
                onPointerEnter={focusOnHover}
                className="fh-tab"
              >
                {"badge" in t && t.badge ? (
                  <span className="fh-tab-badge">
                    New<span className="sr-only"> (unread updates)</span>
                  </span>
                ) : null}
                {t.label}
              </button>
            ))}
            <button type="button" tabIndex={-1} aria-label="Next section" onClick={() => cycle(1)} className="fh-bumper">
              {pad ? "RB" : "E"}
            </button>
          </div>
        </header>

        <main className="relative flex min-h-0 flex-1 flex-col">
          {/* pt-2: room for the cursor's ring round the top row, which the scrolling box would clip */}
          <div
            ref={panelRef}
            id={PANEL_ID}
            role="tabpanel"
            aria-label={TABS.find((t) => t.id === tabOf(tab))?.label}
            tabIndex={-1}
            data-nav-scroll
            className={`min-h-0 flex-1 overflow-y-auto overscroll-contain outline-none ${FULL_SCREEN.has(tab) ? "" : `pt-2 pb-[max(1.5rem,env(safe-area-inset-bottom))] max-lg:pb-24 ${GUTTER}`}`}
          >
            {/* Each section slides in along the 12 degree slant (180 ms; not at all under reduced motion) */}
            <div key={tab === "whats-new" ? "laps" : tab} className="lc-slant-in h-full">
            {tab === "home" ? (
              <HubGrid
                liveryId={liveryId}
                team={team}
                carTitle={car.title}
                circuit={`${venue.name}, ${layout.layout}`}
                outline={layout.outline}
                onOpen={(to) => go(to, true)}
                playHref={PLAY_HREF}
                onDrive={() => rememberPicks(picks)}
              />
            ) : null}

            {tab === "quick" ? (
              <QuickRace
                team={team}
                stats={`${lengthOf(layout)}.`}
                outline={layout.outline}
                picked={picks}
                picks={[
                  {
                    id: "team",
                    label: "Team",
                    value: lookForTeam(team).name,
                    help: "Your team: its car and livery are the ones shown on Home, Teams and the Garage. Enter opens Teams.",
                    step: (by) => pickTeam(FIELD_TEAMS[(FIELD_TEAMS.findIndex((t) => t.slug === team.slug) + by + FIELD_TEAMS.length) % FIELD_TEAMS.length].slug),
                    open: () => go("teams", true),
                  },
                  {
                    id: "circuit",
                    label: "Circuit",
                    value: `${venue.name}, ${layout.layout}`,
                    help: "Where you race. Enter opens Race Weekend, the full list of circuits and layouts.",
                    step: (by) => setLayoutId(boardCircuits[(boardCircuits.findIndex((c) => c.id === layout.id) + by + boardCircuits.length) % boardCircuits.length].id),
                    open: () => go("circuits", true),
                  },
                  {
                    id: "car",
                    label: "Car",
                    value: car.title,
                    help: "The car you drive. Enter opens the Garage, the full list of cars.",
                    step: (by) => setCarId(data.cars[(data.cars.findIndex((c) => c.id === car.id) + by + data.cars.length) % data.cars.length].id),
                    open: () => go("cars", true),
                  },
                ]}
              />
            ) : null}

            {/* The online board of every car, loaded when the section is opened; it starts on the hub's circuit */}
            {tab === "laps" || tab === "whats-new" ? dataSwitch : null}
            {tab === "teams" ? <TeamsPanel picked={teamSlug} onPick={pickTeam} /> : null}
            {tab === "laps" ? (
              <HomeLapTimes circuits={boardCircuits} circuit={layout.id} carTags={data.boardCars} scrollRoot={panelRef} onShown={setBoardShown} />
            ) : null}

            {/* Day-by-day patch notes, newest first */}
            {tab === "whats-new" ? (
              <div className="flex max-w-[880px] flex-col">
                <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 pb-4">
                  <p className="lc-body m-0 text-lc-slate">Notes on what changes in Parc Fermé.</p>
                  <a href={`${data.repoUrl}/commits/main`} target="_blank" rel="noopener" onPointerEnter={focusOnHover} className={`inline-flex items-center gap-1 ${TEXT_LINK}`}>
                    Full commit log on GitHub
                    <Icon name="externalLink" />
                  </a>
                </div>
                {data.whatsNew.length === 0 ? (
                  <EmptyState icon={<Icon name="info" size="lg" />}>No change notes yet.</EmptyState>
                ) : (
                  <ol className="m-0 flex list-none flex-col p-0">
                    {data.whatsNew.map((entry, index) => (
                      <li key={entry.date} className="grid gap-x-8 gap-y-2 border-t border-lc-line py-5 last:border-b sm:grid-cols-[150px_minmax(0,1fr)]">
                        <div className="flex items-baseline justify-between gap-3 sm:flex-col sm:items-start sm:justify-start sm:gap-1.5">
                          <span className="lc-data text-[14px] text-lc-chalk">{day(entry.date)}</span>
                          <a
                            href={
                              entry.commits === 1
                                ? `${data.repoUrl}/commit/${entry.lastSha.slice(0, 7)}`
                                : `${data.repoUrl}/commits/main/?since=${entry.date}&until=${entry.date}`
                            }
                            target="_blank"
                            rel="noopener"
                            onPointerEnter={focusOnHover}
                            data-nav-default={index === 0 ? "" : undefined}
                            className="inline-flex items-center gap-1 rounded-full text-[12px] text-lc-slate no-underline transition-colors duration-200 hover:text-lc-chalk focus-visible:text-lc-chalk"
                          >
                            <span className="lc-data">
                              {entry.commits} {entry.commits === 1 ? "commit" : "commits"}
                            </span>
                            <Icon name="externalLink" size="sm" />
                          </a>
                        </div>
                        <div className="flex min-w-0 flex-col gap-2">
                          <h2 className="lc-title m-0 text-[17px] leading-snug text-lc-chalk">{entry.title}</h2>
                          <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
                            {entry.items.map((item) => (
                              <li key={item} className="relative pl-4 text-[14px] leading-relaxed text-lc-fog">
                                <span aria-hidden className="absolute top-[9px] left-0 size-1 rounded-full bg-lc-slate" />
                                {item}
                              </li>
                            ))}
                          </ul>
                        </div>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            ) : null}

            {tab === "circuits" ? (
              <CircuitSelect
                items={shownVenues.flatMap((v) =>
                  v.layouts.map((l) => ({ id: l.id, venueName: v.name, layout: l.layout, country: v.country, lengthM: l.lengthM, turns: l.turns, grade: l.grade, outline: l.outline, source: v.source })),
                )}
                selectedId={layout.id}
                onSelect={setLayoutId}
                lengthText={(m) => `${distanceIn(m / 1000, units.speed).toFixed(2)} ${DISTANCE_LABEL[units.speed]}`}
                toolbar={
                  <>
                <div role="group" aria-label="Filter circuits" className="flex flex-wrap items-center gap-2">
                  {VENUE_FILTERS.map((f) => {
                    const pool = venuesWith(f.key);
                    const all = [...new Set(data.venues.flatMap((v) => f.of(v)))].sort((a, b) => a.localeCompare(b));
                    // A filter with one option narrows nothing
                    if (all.length < 2) return null;
                    const picked = venueFilters[f.key];
                    const countOf = (o: string) => pool.filter((v) => f.of(v).includes(o)).length;
                    // Only what the other filters leave a circuit for (and the pick itself)
                    const options = all.filter((o) => o === picked || countOf(o) > 0);
                    return (
                      <Select
                        key={f.key}
                        aria-label={f.label}
                        value={picked}
                        onChange={(v) => setVenueFilters((cur) => ({ ...cur, [f.key]: v }))}
                        options={[{ id: "", label: f.all }, ...options.map((o) => ({ id: o, label: `${o} (${countOf(o)})` }))]}
                      />
                    );
                  })}
                  {venuesFiltered ? (
                    <Button variant="ghost" size="sm" icon={<Icon name="reset" />} onClick={() => setVenueFilters(NO_VENUE_FILTERS)}>
                      Clear filters
                    </Button>
                  ) : null}
                  {/* Mounted from the start, so the first change of filter is announced */}
                  <p role="status" className="lc-data m-0 ml-auto text-[12px] font-medium text-lc-slate">
                    {venuesFiltered ? `${shownVenues.length} of ${data.venues.length} circuits` : ""}
                  </p>
                </div>
                {shownVenues.length ? null : (
                  <EmptyState
                    icon={<Icon name="filter" />}
                    action={
                      <Button size="sm" onClick={() => setVenueFilters(NO_VENUE_FILTERS)}>
                        Clear filters
                      </Button>
                    }
                  >
                    No circuit matches these filters.
                  </EmptyState>
                )}
                    <GradeLegend of="circuits" shown={data.venues.flatMap((v) => v.layouts.map((l) => l.grade))} />
                  </>
                }
              />
            ) : null}

            {tab === "cars" ? (
              <GarageShowroom
                cars={data.cars}
                selectedId={car.id}
                onSelect={setCarId}
                team={team}
                legend={<GradeLegend of="cars" shown={data.cars.map((c) => c.grade)} />}
                liveryId={liveryId}
                onPickLivery={pickLivery}
              />
            ) : null}

            {tab === "about" ? (
              <div className="flex max-w-[1100px] flex-col gap-4 pt-1">
                <span className="fh-label">About</span>
                <h2 className="fh-title">Parc Fermé</h2>
                <p className="m-0 max-w-[46ch] text-[clamp(16px,2.3vh,24px)] leading-[1.4] font-medium text-lc-chalk">
                  Parc Fermé is a mini F1 strategy team of AI agents built around a lap-level race simulator. This is its World: a
                  simulated 2026 grid on the RISE Motordrome. Every result it produces is modelled.
                </p>
                <nav aria-label="About links" className="grid w-fit grid-cols-2 gap-1 sm:grid-cols-4">
                  {(
                    [
                      ["About and credits", withBasePath("/about"), "credits", "paper"],
                      ["Privacy", withBasePath("/privacy"), "privacy", "plum"],
                      ["GitHub", data.repoUrl, "source", "teal"],
                      ["Report an issue", ISSUES_URL, "feedback", "paper"],
                    ] as const
                  ).map(([label, href, icon, tone]) => (
                    <a
                      key={label}
                      href={href}
                      onPointerEnter={focusOnHover}
                      className={`fh-tile h-[calc(var(--u)*0.62)] w-[calc(var(--u)*0.62)] no-underline ${tone === "plum" ? "fh-tile--plum" : tone === "teal" ? "fh-tile--teal" : ""}`}
                    >
                      <span aria-hidden className="fh-tile-icon">
                        <Icon name={icon} />
                      </span>
                      <span className="fh-tile-name text-[calc(var(--u)*0.07)]">{label}</span>
                    </a>
                  ))}
                </nav>
              </div>
            ) : null}
            </div>
          </div>
        </main>

        {/* The prompt bar: the controller's buttons once one is used (on any screen), else the keys */}
        <footer
          className={`relative z-20 flex shrink-0 items-center justify-end gap-4 pt-3 pb-[max(0.875rem,env(safe-area-inset-bottom))] ${GUTTER} f1-dock fh-dock`}
        >
          {/* FH5: the button prompts sit bottom-left; Back is one of them, and clickable */}
          <div className={`mr-auto ${pad ? "" : "max-lg:hidden pointer-coarse:hidden"}`}>
            <PromptBar prompts={prompts} rule={false} />
          </div>
          {tab !== "home" ? (
            <button
              type="button"
              onClick={() => go("home", true)}
              onPointerEnter={focusOnHover}
              className="fh-chip h-10 cursor-pointer outline-none hover:bg-white/20 focus-visible:shadow-[inset_0_0_0_2px_var(--color-fh-pink)]"
            >
              <KeyCap>Esc</KeyCap> Back
            </button>
          ) : null}
          <a
            ref={driveRef}
            href={PLAY_HREF}
            onClick={() => rememberPicks(picks)}
            onPointerEnter={focusOnHover}
            className={`f1-go ml-4 no-underline ${tab === "quick" ? "" : "hidden"}`}
          >
            Start race
          </a>
        </footer>
      </div>
    </>
  );
};

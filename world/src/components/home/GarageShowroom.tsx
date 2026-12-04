// New in Parc Fermé (design): the Garage of the home hub (Horizon pass: FH5 garage panels and picker tiles): live studio car, data tabs and the team liveries. It picks the car and the livery the race car wears; it never touches the simulation.
"use client";

import React, { useState } from "react";
import { SourceChip } from "@/components/SourceChip";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { cx } from "@/components/ui/styles";
import type { FieldTeam } from "@/data/field";
import { carKeyFigures, carSpecTabs, TAG_LABEL } from "@/lib/cars/car-spec";
import { CarData } from "./CarData";
import { GRADE_NOTES, type HomeCar } from "./home-data";
import { CarThumb, GradeBadge } from "./home-ui";
import { liveryArt } from "@/data/livery-renders";
import { TeamCar } from "./TeamsPanel";
import { GarageViewer, type GarageHotspot, type GarageView, type HotspotScreen } from "./GarageViewer";
import type { SpecZone } from "@/lib/cars/car-spec";
import { FIELD_TEAMS } from "@/data/field";
import { TEAM_LIVERIES, liveryForTeam, lookForTeam } from "@/data/team-looks";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "data", label: "Car data" },
  { id: "livery", label: "Livery" },
] as const;
type GarageTab = (typeof TABS)[number]["id"];

/** The parts labelled on the car (Need for Speed Unbound's body-parts screen), each opening its page of the car's data */
const PARTS: (GarageHotspot & { label: string; zone: SpecZone })[] = [
  { id: "front-wing", label: "Front wing", pos: [0.62, 0.24, 2.4], whatifPos: [0.7, 0.18, 2.4], zone: "aero" },
  { id: "nose", label: "Nose & chassis", pos: [0, 0.56, 1.75], whatifPos: [0, 0.4, 2.2], zone: "chassis" },
  { id: "suspension", label: "Front suspension", pos: [0.28, 0.66, 1.2], whatifPos: [0.22, 0.64, 1.3], zone: "suspension" },
  { id: "tyres", label: "Tyres", pos: [0.95, 0.42, 1.52], whatifPos: [1.0, 0.3, 1.78], zone: "tyres" },
  { id: "sidepod", label: "Power unit", pos: [0.8, 0.62, 0.15], whatifPos: [0.62, 0.42, -0.3], zone: "power" },
  { id: "gearbox", label: "Gearbox", pos: [0.22, 0.42, -1.55], whatifPos: [0.15, 0.32, -1.6], zone: "transmission" },
  { id: "brakes", label: "Brakes", pos: [0.95, 0.32, -1.88], whatifPos: [0.82, 0.3, -1.81], zone: "brakes" },
  { id: "rear-wing", label: "Rear wing", pos: [0, 1.02, -2.4], whatifPos: [0, 0.92, -2.4], zone: "aero" },
];

const VIEW_BUTTONS: { id: GarageView; label: string }[] = [
  { id: "three-quarter", label: "3/4" },
  { id: "front", label: "Front" },
  { id: "side", label: "Side" },
  { id: "rear", label: "Rear" },
  { id: "top", label: "Top" },
];

/**
 * The Garage, after the owner's F1 24 reference: a red-underlined tab strip, the car large in a live studio (the 2026
 * prototype; other cars show their picture), key figures in a panel, and a livery row of the six team looks. Picking a
 * livery saves it as the car's livery for the race.
 */
export const GarageShowroom: React.FC<{
  cars: readonly HomeCar[];
  selectedId: string;
  onSelect: (id: string) => void;
  team: FieldTeam;
  legend: React.ReactNode;
  /** The saved livery id (`team-<slug>` or a built-in one); null wears the team's */
  liveryId?: string | null;
  onPickLivery?: (id: string) => void;
}> = ({ cars, selectedId, onSelect, team, legend, liveryId = null, onPickLivery }) => {
  const cur = cars.find((c) => c.id === selectedId) ?? cars[0];
  const [tab, setTab] = useState<GarageTab>("overview");
  const [camView, setCamView] = useState<GarageView>("three-quarter");
  const [live, setLive] = useState(true);
  const [spots, setSpots] = useState<HotspotScreen>({});
  const [part, setPart] = useState<string | null>(null);
  const specTabs = carSpecTabs(cur.id);
  const figures = carKeyFigures(cur.id);
  const isPrototype = specTabs !== null;
  const livery = TEAM_LIVERIES.find((l) => l.id === liveryId) ?? liveryForTeam(team);
  const liveryTeam = FIELD_TEAMS.find((t) => `team-${t.slug}` === livery.id) ?? team;
  const look = lookForTeam(liveryTeam);
  const tabs = TABS.filter((t) => isPrototype || t.id === "overview");
  const showData = tab === "data" && specTabs !== null;
  const tabStrip = (
    <div role="tablist" aria-label="Garage views" className="flex gap-1">
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={tab === t.id}
          onClick={() => setTab(t.id)}
          onPointerEnter={focusOnHover}
          className="nfs-tab"
        >
          {t.label}
        </button>
      ))}
    </div>
  );
  return (
    <section aria-label={`Garage: ${cur.title}`} className="f1-garage nfs-grain flex h-full min-h-[600px] w-full flex-col">
      {!showData ? (
        <div aria-hidden className="nfs-ghost">
          {tab === "livery" ? "Livery  livery  livery" : "Garage  parts  garage"}
        </div>
      ) : null}
      {showData && specTabs ? (
        <div className="relative z-10 flex h-full flex-col gap-4 px-[4.5%] pt-[3%] pb-[6%]">
          <div className="flex items-end justify-between gap-4">
            <h2 className="fh-title">Garage</h2>
            {tabStrip}
          </div>
          <CarData title={cur.title} tabs={specTabs} color={look.primary} />
        </div>
      ) : (
        <>
          {isPrototype && live ? (
            <GarageViewer
              livery={livery}
              view={camView}
              glow={look.primary}
              className="absolute inset-0"
              onFallback={() => setLive(false)}
              hotspots={tab === "overview" ? PARTS : undefined}
              onProject={setSpots}
            />
          ) : (
            <div aria-hidden className="pointer-events-none absolute top-[14%] right-[3%] left-[30%] flex h-[60%] items-center justify-center">
              {cur.thumb ? (
                <CarThumb key={cur.id} src={cur.thumb} eager className="h-full w-auto object-contain" />
              ) : (
                <TeamCar key={liveryTeam.slug} team={liveryTeam} eager className="h-full w-auto object-contain" />
              )}
            </div>
          )}
          <div className="pointer-events-none absolute top-[4%] right-[4%] z-10 [&>*]:pointer-events-auto">{tabStrip}</div>
          <div className="pointer-events-none absolute top-[4%] left-[4.5%] z-10 flex w-[min(340px,30%)] flex-col gap-2">
            <span className="nfs-crumb">… Garage / {tab === "livery" ? "Livery" : tab === "data" ? "Car data" : "Overview"}</span>
            <h2 className="fh-title">{tab === "livery" ? look.short : cur.title}</h2>
            <span className="text-[12px] font-semibold tracking-wide text-lc-fog uppercase">
              {tab === "livery" ? `${look.name} livery` : `${cur.classTitle}, ${cur.year}`}
            </span>
            {figures && tab === "overview" ? (
              <div className="fh-panel pointer-events-auto mt-2 flex flex-col">
                <span className="fh-panel-head">Car performance</span>
                <dl aria-label="Car performance" className="m-0 flex flex-col px-3 py-1.5">
                {figures.map((k) => (
                  <div key={k.label} className="flex items-baseline justify-between gap-3 border-b border-white/8 py-1.5 text-[clamp(12px,1.5vh,15px)] last:border-0">
                    <dt className="font-semibold tracking-wide text-white/65 uppercase">{k.label}</dt>
                    <dd className="m-0 flex items-baseline gap-2 font-bold text-lc-chalk tabular-nums">
                      {k.value}
                      <span className="text-[11px] font-bold tracking-wider text-lc-slate uppercase">{TAG_LABEL[k.tag]}</span>
                    </dd>
                  </div>
                ))}
                </dl>
              </div>
            ) : null}
            <span className="pointer-events-auto mt-2 flex flex-wrap items-center gap-2">
              <GradeBadge grade={cur.grade} size="sm" title={GRADE_NOTES.cars[cur.grade]} />
              <SourceChip source={cur.source} />
            </span>
          </div>
          {isPrototype && live && tab === "overview" ? (
            <div role="group" aria-label="Car parts" className="pointer-events-none absolute inset-0 z-[5]">
              {PARTS.map((p) => {
                const at = spots[p.id];
                if (!at?.shown) return null;
                return (
                  <button
                    key={p.id}
                    type="button"
                    aria-pressed={part === p.id}
                    onClick={() => setPart(part === p.id ? null : p.id)}
                    onPointerEnter={focusOnHover}
                    className="nfs-spot pointer-events-auto"
                    style={{ left: at.x, top: at.y }}
                  >
                    <span>{p.label}</span>
                  </button>
                );
              })}
            </div>
          ) : null}
          {(() => {
            const sel = PARTS.find((p) => p.id === part);
            const rows = sel ? specTabs?.find((t) => t.id === sel.zone)?.rows.slice(0, 6) : undefined;
            // The part markers are on Overview only, and so is the card they open
            if (!sel || !rows || tab !== "overview") return null;
            return (
              <div className="nfs-card absolute right-[3%] bottom-[3%] z-10 w-[min(26rem,30%)] p-4">
                <div className="nfs-crumb text-[clamp(15px,2.2vh,24px)]">{sel.label}</div>
                <dl className="m-0 mt-2 flex flex-col gap-1.5">
                  {rows.map((r) => (
                    <div key={r.id} className="flex items-baseline justify-between gap-3 border-b border-white/8 pb-1 text-[clamp(12px,1.6vh,17px)]">
                      <dt className="text-lc-fog">{r.label}</dt>
                      <dd className="m-0 flex items-baseline gap-2 font-bold text-lc-chalk tabular-nums">
                        {r.value}
                        <span className="text-[11px] font-bold tracking-wider text-lc-slate uppercase">{TAG_LABEL[r.tag]}</span>
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>
            );
          })()}
          {isPrototype && live ? (
            <div role="group" aria-label="Camera" className="absolute bottom-[11%] left-[4.5%] z-10 flex items-center gap-1">
              {VIEW_BUTTONS.map((v) => (
                <button
                  key={v.id}
                  type="button"
                  aria-pressed={camView === v.id}
                  onClick={() => setCamView(v.id)}
                  onPointerEnter={focusOnHover}
                  className={cx(
                    "cursor-pointer px-3.5 py-1.5 text-[clamp(12px,1.5vh,15px)] font-bold uppercase outline-none focus-visible:ring-2 focus-visible:ring-white",
                    camView === v.id ? "bg-fh-pink text-white" : "bg-fh-paper/95 text-fh-plum-ink hover:bg-white",
                  )}
                >
                  {v.label}
                </button>
              ))}
              <span className="fh-chip ml-3 text-[12px]">Drag to rotate, scroll to zoom</span>
            </div>
          ) : null}
          {tab === "livery" ? (
            <div className="absolute right-[3%] bottom-[4%] z-10">
              <div role="group" aria-label="Liveries" className="flex items-center gap-1">
                {FIELD_TEAMS.map((t) => {
                  const tl = lookForTeam(t);
                  const id = `team-${t.slug}`;
                  return (
                    <button
                      key={id}
                      type="button"
                      aria-pressed={id === livery.id}
                      aria-label={`${tl.short} livery`}
                      onClick={() => onPickLivery?.(id)}
                      onPointerEnter={focusOnHover}
                      className="fh-pick fh-pick--wide"
                    >
                      {/* The Blender studio car in this livery */}
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img aria-hidden src={liveryArt(id, "thumb") ?? ""} alt="" loading="lazy" className="fh-pick-photo" />
                      <span className="fh-pick-label">{tl.short}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : cars.length > 1 ? (
            <div role="group" aria-label="Cars" className="absolute right-[4%] bottom-[11%] z-10 flex gap-1.5">
              {cars.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={c.id === cur.id}
                  aria-label={`${c.title}, ${c.classTitle} ${c.year}`}
                  data-selected={c.id === cur.id ? "" : undefined}
                  onClick={() => onSelect(c.id)}
                  onPointerEnter={focusOnHover}
                  className="f1-crest h-12 w-36 min-w-0 truncate px-2 text-[12px] font-bold text-lc-chalk uppercase"
                >
                  {c.title}
                </button>
              ))}
            </div>
          ) : null}
          <div className="sr-only">{legend}</div>
        </>
      )}
    </section>
  );
};

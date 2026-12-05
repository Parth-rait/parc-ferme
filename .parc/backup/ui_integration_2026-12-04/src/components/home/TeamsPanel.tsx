// New in Parc Fermé (design): the Teams page of the home hub, an F1 24-style team select. It shows the field; it never changes what the game races.
"use client";

import React, { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { withBasePath } from "@/lib/base-path";
import { BrandMark } from "@/components/ui/BrandMark";
import { MagnifyDock } from "@/components/ui/MagnifyDock";
import { lookForDriver, lookForTeam } from "@/data/team-looks";
import {
  CAR_SCALE,
  FIELD_TEAMS,
  PACE_SCALE,
  carFraction,
  consistencyFraction,
  paceFraction,
  teamBySlug,
  type FieldDriver,
  type FieldTeam,
} from "@/data/field";

/** A team's car render, drawn in its colour */
export const TeamCar: React.FC<{ team: FieldTeam; className?: string; eager?: boolean; style?: React.CSSProperties }> = ({
  team,
  className,
  eager,
  style,
}) => (
  // eslint-disable-next-line @next/next/no-img-element
  <img
    src={withBasePath(`/teams/${team.slug}.webp`)}
    alt=""
    width={1200}
    height={600}
    loading={eager ? "eager" : "lazy"}
    decoding="async"
    className={className}
    style={style}
    onError={(e) => {
      e.currentTarget.style.visibility = "hidden";
    }}
  />
);

const CELLS = 12;

/**
 * A stat bar: slanted cells filled from the left, the last filled cell red. One datum per row: the label, the bar, the
 * figure (tabular). The figure is the assumed model input itself, so every bar sits under an ASSUMED tag.
 */
const StatBar: React.FC<{ label: string; fraction: number; figure: string; valueText: string; min: number; max: number; now: number }> = ({
  label,
  fraction,
  figure,
  valueText,
  min,
  max,
  now,
}) => {
  const on = Math.round(fraction * CELLS);
  return (
    <div className="grid grid-cols-[5.25rem_minmax(0,1fr)_5.5ch] items-center gap-x-3">
      <span className="text-[12px] font-semibold tracking-wide text-lc-slate uppercase">{label}</span>
      <div role="meter" aria-label={label} aria-valuemin={min} aria-valuemax={max} aria-valuenow={now} aria-valuetext={valueText} className="flex gap-[3px] px-1">
        {Array.from({ length: CELLS }, (_, i) => (
          <span key={i} className="lc-stat-cell" data-on={i < on ? "" : undefined} data-end={on > 0 && i === on - 1 ? "" : undefined} />
        ))}
      </div>
      <span className="lc-mono text-right text-[13px] text-lc-chalk">{figure}</span>
    </div>
  );
};

const signed = (v: number): string => `${v < 0 ? "-" : "+"}${Math.abs(v).toFixed(2)}`;

/** A driver row: number, real name (display map), and the two ASSUMED bars */
const DriverBlock: React.FC<{ driver: FieldDriver; color: string }> = ({ driver, color }) => {
  const look = lookForDriver(driver);
  return (
    <li className="grid grid-cols-[3.2rem_minmax(0,1fr)] items-center gap-x-3 border-l-4 bg-black/30 py-2 pr-3 pl-3" style={{ borderColor: color }}>
      <span aria-hidden className="f1-title row-span-3 text-[30px]">
        {look.number}
      </span>
      <span className="min-w-0 truncate pb-0.5 text-[14px] font-bold text-lc-chalk uppercase">
        {look.name} <span className="text-lc-slate">{look.code}</span>
      </span>
      <StatBar
        label="Pace"
        fraction={paceFraction(driver.pace)}
        figure={driver.pace.toFixed(4)}
        valueText={`${driver.pace.toFixed(4)}, assumed, on a ${PACE_SCALE.min.toFixed(3)} to ${PACE_SCALE.max.toFixed(3)} scale`}
        min={PACE_SCALE.min}
        max={PACE_SCALE.max}
        now={driver.pace}
      />
      <StatBar
        label="Consistency"
        fraction={consistencyFraction(driver.consistencyBias)}
        figure={signed(driver.consistencyBias)}
        valueText={`${signed(driver.consistencyBias)}, assumed, on a minus 0.10 to plus 0.10 scale, 0 in the middle`}
        min={-0.1}
        max={0.1}
        now={driver.consistencyBias}
      />
    </li>
  );
};

/** A colour scaled toward black (a tile that is not selected is a darker shade of its team colour) */
export const shade = (hex: string, k: number): string =>
  `#${[1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * k).toString(16).padStart(2, "0")).join("")}`;

/** Black or white ink, whichever reads on a team's colour */
// ui-allow: hex-in-style black or white ink, chosen from the team colour (data)
export const inkOn = (hex: string): "#0b0b0c" | "#ffffff" => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  const l = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  // ui-allow: hex-in-style black or white ink, chosen from the team colour (data)
  return (l + 0.05) / 0.05 > 1.05 / (l + 0.05) ? "#0b0b0c" : "#ffffff";
};

/**
 * TEAM SELECT, after the owner's F1 24 reference: a red tag, the team name huge in italics, an info column (car, drivers,
 * ASSUMED stats), the car centre stage on a glow in the team colour, and a row of crest tiles along the bottom with the
 * viewed one filled red. Arrows / a click move the view; Enter or a click picks the team the hub shows.
 */
export const TeamsPanel: React.FC<{ picked: string; onPick: (slug: string) => void }> = ({ picked, onPick }) => {
  const [viewing, setViewing] = useState(picked);
  const team = teamBySlug(viewing) ?? FIELD_TEAMS[0];
  const look = lookForTeam(team);
  const isPicked = team.slug === picked;
  const at = FIELD_TEAMS.findIndex((t) => t.slug === team.slug);
  const step = (by: number) => setViewing(FIELD_TEAMS[(at + by + FIELD_TEAMS.length) % FIELD_TEAMS.length].slug);
  return (
    <section aria-label={`Team select: ${look.name}`} className="f1-garage h-full min-h-[600px] w-full">
      {/* The car, its glow and its reflection */}
      <div aria-hidden className="pointer-events-none absolute top-[12%] right-[3%] left-[34%] flex h-[58%] items-end justify-center">
        <div className="f1-glow absolute inset-x-[10%] bottom-[-4%] h-[60%]" style={{ ["--team-glow" as string]: look.primary }} />
        <div className="relative h-full">
          <TeamCar key={team.slug} team={team} eager className="relative h-full w-auto max-w-none object-contain drop-shadow-[0_24px_30px_rgba(0,0,0,0.8)]" />
          <TeamCar team={team} className="f1-reflect absolute top-[90%] left-0 h-full w-auto max-w-none object-contain" />
        </div>
      </div>
      <div className="absolute top-[5%] right-[4%] z-10">
        <BrandMark file={look.crest} text={look.short} color={look.primary} accent={look.accent} className="h-14 max-w-[9rem] text-[22px]" />
      </div>

      {/* Left: tag, team, info and the ASSUMED stats */}
      <div className="absolute top-[5%] left-[4.5%] z-10 flex w-[min(400px,36%)] flex-col gap-3">
        <span className="f1-tag self-start">Team select</span>
        <h2 className="f1-title m-0 text-[clamp(26px,2.9vw,44px)] whitespace-nowrap">{look.name}</h2>
        <dl className="m-0 grid grid-cols-[5.5rem_1fr] gap-x-3 gap-y-1 text-[13px]">
          <dt className="font-bold text-lc-slate uppercase">Chassis</dt>
          <dd className="m-0 font-semibold text-lc-chalk">2026 prototype</dd>
          <dt className="font-bold text-lc-slate uppercase">Drivers</dt>
          <dd className="m-0 font-semibold text-lc-chalk">{team.drivers.map((d) => lookForDriver(d).name).join(", ")}</dd>
          <dt className="font-bold text-lc-slate uppercase">Status</dt>
          <dd className="m-0 font-semibold text-lc-chalk">{isPicked ? "Your team" : "Enter to pick"}</dd>
        </dl>
        <div className="mt-1 flex items-center gap-2 text-[12px] text-lc-slate">
          <span className="font-bold tracking-wide uppercase">Performance</span>
          <Badge tone="warn" size="sm">
            ASSUMED
          </Badge>
        </div>
        {team.carLevel !== undefined && (
          <StatBar
            label="Car level"
            fraction={carFraction(team.carLevel)}
            figure={team.carLevel.toFixed(4)}
            valueText={`${team.carLevel.toFixed(4)}, assumed, on a ${CAR_SCALE.min.toFixed(3)} to ${CAR_SCALE.max.toFixed(3)} scale`}
            min={CAR_SCALE.min}
            max={CAR_SCALE.max}
            now={team.carLevel}
          />
        )}
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {team.drivers.map((d) => (
            <DriverBlock key={d.code} driver={d} color={look.primary} />
          ))}
        </ul>
      </div>

      {/* Bottom: the team row as a magnifying dock, the viewed team ringed in red */}
      <div className="absolute bottom-[7%] left-1/2 z-10 flex -translate-x-1/2 items-center gap-3">
        <button type="button" aria-label="Previous team" onClick={() => step(-1)} className="pf-dock-item h-11 w-11 text-[22px] font-black text-lc-chalk">
          ‹
        </button>
        <MagnifyDock
          aria-label="Teams"
          base={64}
          magnified={104}
          items={FIELD_TEAMS.map((t) => {
            const tl = lookForTeam(t);
            return {
              id: t.slug,
              label: `${tl.name}${t.slug === picked ? " (your team)" : ""}`,
              active: t.slug === viewing,
              onSelect: () => {
                setViewing(t.slug);
                onPick(t.slug);
              },
              face: <BrandMark file={tl.crest} text={tl.short.slice(0, 3).toUpperCase()} color={tl.primary} accent={tl.accent} className="max-h-[60%] max-w-[80%] text-[15px]" />,
            };
          })}
        />
        <button type="button" aria-label="Next team" onClick={() => step(1)} className="pf-dock-item h-11 w-11 text-[22px] font-black text-lc-chalk">
          ›
        </button>
      </div>
    </section>
  );
};

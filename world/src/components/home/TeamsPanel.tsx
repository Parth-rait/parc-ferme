// New in Parc Fermé (design): the Teams page of the home hub, a team select in the Horizon pass's language (yellow label, frosted panels, picker tiles). It shows the field; it never changes what the game races.
// The car is the Blender studio car in the team's livery (src/data/livery-renders.ts), on a turntable the player can drag.
"use client";

import React, { useState } from "react";
import { Badge } from "@/components/ui/Badge";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { withBasePath } from "@/lib/base-path";
import { BrandMark } from "@/components/ui/BrandMark";
import { Icon } from "@/components/ui/icons";
import { lookForDriver, lookForTeam } from "@/data/team-looks";
import { liveryArt, teamLiveryId, turnFrame } from "@/data/livery-renders";
import { LiveryModelSpin } from "./LiveryModelSpin";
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

/**
 * A team's car: the Blender studio car in the team's livery, front three-quarter on a clear background (the
 * turntable's first frame); the game's own team render if that picture is missing
 */
export const TeamCar: React.FC<{ team: FieldTeam; className?: string; eager?: boolean; style?: React.CSSProperties }> = ({
  team,
  className,
  eager,
  style,
}) => (
  // eslint-disable-next-line @next/next/no-img-element
  <img
    src={turnFrame(teamLiveryId(team.slug), 0)}
    alt=""
    width={960}
    height={418}
    loading={eager ? "eager" : "lazy"}
    decoding="async"
    className={className}
    style={style}
    onError={(e) => {
      const img = e.currentTarget;
      const fallback = withBasePath(`/teams/${team.slug}.webp`);
      if (!img.src.endsWith(fallback)) img.src = fallback;
      else img.style.visibility = "hidden";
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
    <li className="fh-panel grid grid-cols-[3.4rem_minmax(0,1fr)] items-center gap-x-3 border-l-4 py-2 pr-3 pl-3" style={{ borderColor: color }}>
      <span aria-hidden className="fh-title row-span-3 text-[38px]">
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
      {/* The car, on a glow in the team colour: the Blender car in the team's livery as a live 3D model, drag to turn it */}
      <div className="absolute top-[8%] right-[2%] left-[34%] flex h-[60%] items-center justify-center">
        <div aria-hidden className="f1-glow pointer-events-none absolute inset-x-[8%] bottom-[2%] h-[70%] opacity-80" style={{ ["--team-glow" as string]: look.primary }} />
        <LiveryModelSpin
          key={team.slug}
          liveryId={teamLiveryId(team.slug)}
          label={`The ${look.name} car, turning`}
          className="fh-fade-in h-full w-full"
        />
        <span className="fh-chip pointer-events-none absolute right-[4%] bottom-[-2%]">
          <Icon name="moveHorizontal" />
          Drag to turn
        </span>
      </div>
      <div className="absolute top-[4%] right-[3%] z-10 flex items-center gap-3">
        <BrandMark file={look.crest} text={look.short} color={look.primary} accent={look.accent} className="h-14 max-w-[9rem] text-[22px]" />
      </div>

      {/* Left: label, team, info panel and the ASSUMED stats */}
      <div className="absolute top-[3%] left-[3%] z-10 flex w-[min(420px,34%)] flex-col gap-2.5">
        <span className="fh-label">Team select</span>
        <h2 className="fh-title text-[clamp(30px,5vh,58px)]">{look.name}</h2>
        <div className="fh-panel">
          <div className="fh-panel-head">
            Team
            <span className={isPicked ? "bg-fh-pink px-2 text-white" : "opacity-70"}>{isPicked ? "Your team" : "Enter to pick"}</span>
          </div>
          <dl className="fh-dl">
            <dt>Chassis</dt>
            <dd>2026 prototype</dd>
            <dt>Drivers</dt>
            <dd>{team.drivers.map((d) => lookForDriver(d).name).join(", ")}</dd>
          </dl>
        </div>
        <div className="fh-panel">
          <div className="fh-panel-head fh-panel-head--plum">
            Performance
            <Badge tone="warn" size="sm">
              ASSUMED
            </Badge>
          </div>
          {team.carLevel !== undefined && (
            <div className="px-3 py-2">
              <StatBar
                label="Car level"
                fraction={carFraction(team.carLevel)}
                figure={team.carLevel.toFixed(4)}
                valueText={`${team.carLevel.toFixed(4)}, assumed, on a ${CAR_SCALE.min.toFixed(3)} to ${CAR_SCALE.max.toFixed(3)} scale`}
                min={CAR_SCALE.min}
                max={CAR_SCALE.max}
                now={team.carLevel}
              />
            </div>
          )}
        </div>
        <ul className="m-0 flex list-none flex-col gap-1 p-0">
          {team.drivers.map((d) => (
            <DriverBlock key={d.code} driver={d} color={look.primary} />
          ))}
        </ul>
      </div>

      {/* Bottom: the teams as picker tiles, the viewed one pink-edged; a click views and picks */}
      <div role="group" aria-label="Teams" className="absolute bottom-[5%] left-1/2 z-10 flex -translate-x-1/2 items-center gap-1">
        <button type="button" aria-label="Previous team" onClick={() => step(-1)} onPointerEnter={focusOnHover} className="fh-bumper h-[calc(var(--u)*0.42)]">
          <Icon name="previous" />
        </button>
        {FIELD_TEAMS.map((t) => {
          const tl = lookForTeam(t);
          return (
            <button
              key={t.slug}
              type="button"
              aria-pressed={t.slug === viewing}
              aria-label={`${tl.name}${t.slug === picked ? " (your team)" : ""}`}
              onClick={() => {
                setViewing(t.slug);
                onPick(t.slug);
              }}
              onPointerEnter={focusOnHover}
              className="fh-pick fh-pick--wide"
            >
              {/* The team's car (the Blender studio car in its livery) behind its mark */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img aria-hidden src={liveryArt(teamLiveryId(t.slug), "thumb") ?? ""} alt="" loading="lazy" className="fh-pick-photo opacity-70" />
              <span aria-hidden className="absolute inset-x-0 top-0 h-1.5" style={{ background: tl.primary }} />
              <BrandMark file={tl.crest} text={tl.short.slice(0, 3).toUpperCase()} color={tl.primary} accent={tl.accent} className="relative mb-[14%] max-h-[40%] max-w-[60%] text-[15px]" />
              <span className="fh-pick-label">{tl.short}</span>
              {t.slug === picked ? <span className="fh-new top-1 right-1 px-1 text-[11px]">You</span> : null}
            </button>
          );
        })}
        <button type="button" aria-label="Next team" onClick={() => step(1)} onPointerEnter={focusOnHover} className="fh-bumper h-[calc(var(--u)*0.42)]">
          <Icon name="next" />
        </button>
      </div>
    </section>
  );
};

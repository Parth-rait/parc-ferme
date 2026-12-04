// New in Parc Fermé (design): Home as a Forza Horizon 5 style tile grid (Horizon pass, 3 Dec 2026), on FH5's own
// pause-menu proportions: a u-square column on each side of a 2u hero, 4 px apart, list strips under the right tile.
// The hero is Quick Race in the player's team car (the Blender studio car in the team livery); Drive goes straight to the
// game on the current picks; the Garage tile shows the car in the livery the player races. Navigation only.
"use client";

import React from "react";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { Icon, type IconName } from "@/components/ui/icons";
import type { FieldTeam } from "@/data/field";
import { lookForTeam } from "@/data/team-looks";
import { liveryArt, teamLiveryId } from "@/data/livery-renders";
import type { LapOutline } from "@/lib/home/lap-outline";
import { OutlineThumb } from "./home-ui";

export type HubTarget = "quick" | "circuits" | "teams" | "cars" | "laps" | "about";

/** A square tile: round icon, condensed name, one line under it */
const Tile: React.FC<{
  name: string;
  sub?: string;
  icon: IconName;
  tone?: "paper" | "plum" | "teal";
  onClick: () => void;
  isNew?: boolean;
  /** A picture filling the tile behind its name */
  photo?: string | null;
  children?: React.ReactNode;
}> = ({ name, sub, icon, tone = "paper", onClick, isNew, photo, children }) => (
  <button
    type="button"
    onClick={onClick}
    onPointerEnter={focusOnHover}
    className={`fh-tile ${tone === "plum" ? "fh-tile--plum" : tone === "teal" ? "fh-tile--teal" : ""} ${photo ? "fh-tile--photo" : ""}`}
  >
    {photo ? (
      <>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img aria-hidden src={photo} alt="" className="fh-tile-photo" />
        <span aria-hidden className="fh-tile-scrim" />
      </>
    ) : null}
    {isNew ? <span className="fh-new">New</span> : null}
    <span aria-hidden className="fh-tile-icon">
      <Icon name={icon} />
    </span>
    <span className="fh-tile-name">{name}</span>
    {sub ? <span className="fh-tile-sub line-clamp-2">{sub}</span> : null}
    {children}
  </button>
);

/** A list strip under the right-hand tile (FH5's 308 x 74 entries) */
const Strip: React.FC<{ name: string; icon: IconName; onClick?: () => void; href?: string; tone?: "paper" | "pink" }> = ({
  name,
  icon,
  onClick,
  href,
  tone = "paper",
}) => {
  const cls = `fh-tile fh-strip ${tone === "pink" ? "fh-tile--pink" : ""}`;
  const inner = (
    <>
      <Icon name={icon} />
      <span className="fh-tile-name">{name}</span>
    </>
  );
  return href ? (
    <a href={href} onClick={onClick} onPointerEnter={focusOnHover} className={`${cls} no-underline`}>
      {inner}
    </a>
  ) : (
    <button type="button" onClick={onClick} onPointerEnter={focusOnHover} className={cls}>
      {inner}
    </button>
  );
};

export const HubGrid: React.FC<{
  team: FieldTeam;
  carTitle: string;
  circuit: string;
  outline: LapOutline | null;
  onOpen: (to: HubTarget) => void;
  /** The game on the current picks (/play), and the call that saves them before it opens */
  playHref: string;
  onDrive: () => void;
  /** The livery the player races (player settings), for the Garage tile's picture */
  liveryId?: string | null;
}> = ({ team, carTitle, circuit, outline, onOpen, playHref, onDrive, liveryId }) => {
  const look = lookForTeam(team);
  const hero = liveryArt(teamLiveryId(team.slug), "front");
  return (
    <div className="flex h-full min-h-[480px] w-full items-center justify-center px-4 py-[2vh]">
      <nav aria-label="Main menu" className="fh-grid fh-fade-in">
        {/* Left column */}
        <div className="fh-col row-span-2 grid-rows-2">
          <Tile name="Race Weekend" sub="Circuits and layouts" icon="trackCircuit" onClick={() => onOpen("circuits")}>
            <OutlineThumb outline={outline} className="mt-[calc(var(--u)*0.02)] h-[calc(var(--u)*0.2)] w-[calc(var(--u)*0.42)] opacity-70" />
          </Tile>
          <Tile name="Teams" sub={look.name} icon="helmet" tone="teal" onClick={() => onOpen("teams")} />
        </div>

        {/* The hero: Quick Race in the player's team car */}
        <button
          type="button"
          onClick={() => onOpen("quick")}
          onPointerEnter={focusOnHover}
          data-nav-default=""
          aria-label={`Quick Race: ${look.name} at ${circuit}`}
          className="fh-tile fh-tile--photo row-span-2"
        >
          {/* The Blender studio car in the team's livery, with the team colour washing in from below */}
          {hero ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img key={team.slug} aria-hidden src={hero} alt="" className="fh-tile-photo fh-fade-in object-[94%_50%]" />
            </>
          ) : null}
          <span
            aria-hidden
            className="pointer-events-none absolute inset-0"
            style={{ background: `linear-gradient(to top, ${look.primary}b3 0%, transparent 42%)` }}
          />
          <span aria-hidden className="fh-tile-scrim" />
          <span className="fh-new">Your team</span>
          <span className="flex flex-col items-end gap-[calc(var(--u)*0.03)]">
            <span className="fh-tile-name fh-tile-name--xl">
              <span className="fh-tile-name--accent">Quick</span>
              <br />
              Race
            </span>
            <span className="fh-tile-sub">
              {look.name}, {circuit}
            </span>
          </span>
        </button>

        {/* Right column: the Garage, then the list strips */}
        <div className="fh-col row-span-2 grid-rows-2">
          <Tile
            name="Garage"
            sub={carTitle}
            icon="garage"
            tone="plum"
            photo={liveryArt(liveryId ?? teamLiveryId(team.slug), "thumb")}
            onClick={() => onOpen("cars")}
          />
          <div className="fh-col grid-rows-3">
            <Strip name="Drive now" icon="drive" href={playHref} onClick={onDrive} tone="pink" />
            <Strip name="Data" icon="data" onClick={() => onOpen("laps")} />
            <Strip name="About" icon="info" onClick={() => onOpen("about")} />
          </div>
        </div>
      </nav>
    </div>
  );
};

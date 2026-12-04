// New in Parc Fermé (design): Home, laid out after the owner's F1 23 reference (F1_Racing_Interface_Collage.png): the
// featured red card (Quick Race, with the team and circuit under it), the icon rows below it with hairlines between,
// a thumbnail card at the bottom, and the hero car on the right in the selected team's livery. Navigation only.
"use client";

import React, { useState } from "react";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { Icon, type IconName } from "@/components/ui/icons";
import type { FieldTeam } from "@/data/field";
import { lookForTeam } from "@/data/team-looks";
import type { LapOutline } from "@/lib/home/lap-outline";
import { OutlineThumb } from "./home-ui";
import { TeamCar } from "./TeamsPanel";

export type HubTarget = "quick" | "circuits" | "teams" | "cars" | "laps" | "about";

const ROWS: { id: HubTarget; label: string; icon: IconName }[] = [
  { id: "circuits", label: "Race Weekend", icon: "trackCircuit" },
  { id: "teams", label: "Teams", icon: "helmet" },
  { id: "cars", label: "Garage", icon: "garage" },
  { id: "laps", label: "Data", icon: "data" },
  { id: "about", label: "About", icon: "info" },
];

export const HubGrid: React.FC<{
  team: FieldTeam;
  carTitle: string;
  circuit: string;
  outline: LapOutline | null;
  onOpen: (to: HubTarget) => void;
}> = ({ team, carTitle, circuit, outline, onOpen }) => {
  const look = lookForTeam(team);
  const [sel, setSel] = useState<HubTarget>("quick");
  return (
    <div className="f1-home h-full min-h-[480px] w-full">
      {/* The car on the right, on its glow and reflection */}
      <div aria-hidden className="pointer-events-none absolute top-1/2 right-[1%] z-[1] w-[58%] -translate-y-[40%]">
        <div className="f1-glow absolute inset-x-[5%] bottom-[-6%] h-[70%]" style={{ ["--team-glow" as string]: look.primary }} />
        <TeamCar key={team.slug} team={team} eager className="relative h-auto w-full drop-shadow-[0_24px_30px_rgba(0,0,0,0.8)]" />
        <TeamCar team={team} className="f1-reflect absolute top-[92%] left-0 h-auto w-full" />
      </div>

      <nav aria-label="Main menu" className="absolute top-[6%] left-[3%] z-10 flex w-[37%] flex-col">
        <button
          type="button"
          onClick={() => onOpen("quick")}
          onPointerEnter={(e) => {
            setSel("quick");
            focusOnHover(e);
          }}
          onFocus={() => setSel("quick")}
          data-nav-default=""
          className="f1-feature"
        >
          <span aria-hidden className="f1-ibox h-[clamp(40px,7vh,76px)] w-[clamp(40px,7vh,76px)] border-white/50">
            <Icon name="chequered" />
          </span>
          <span className="flex min-w-0 flex-col">
            <span className="text-[clamp(24px,4.4vh,50px)] leading-[1.05] font-bold tracking-wide uppercase">Quick Race</span>
            <span className="truncate text-[clamp(14px,2.3vh,26px)] font-semibold text-white/95">{look.name}</span>
            <span className="truncate text-[clamp(13px,2.1vh,24px)] text-white/80">{circuit}</span>
          </span>
        </button>
        <ul className="m-0 mt-2 list-none p-0">
          {ROWS.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                onClick={() => onOpen(r.id)}
                onPointerEnter={(e) => {
                  setSel(r.id);
                  focusOnHover(e);
                }}
                onFocus={() => setSel(r.id)}
                data-selected={sel === r.id ? "" : undefined}
                className="f1-item"
              >
                <span aria-hidden className="f1-ibox">
                  <Icon name={r.icon} />
                </span>
                {r.label}
              </button>
            </li>
          ))}
        </ul>
      </nav>

      {/* Bottom left: the thumbnail card */}
      <button
        type="button"
        onClick={() => onOpen("circuits")}
        onPointerEnter={focusOnHover}
        className="absolute bottom-[5%] left-[3%] z-10 flex w-[37%] cursor-pointer items-center gap-[1.2vw] rounded border border-white/10 bg-black/55 p-[1vh] text-left outline-none hover:border-white/40 focus-visible:border-white"
      >
        <span className="flex h-[11vh] w-[19vh] shrink-0 items-center justify-center rounded-sm bg-gradient-to-br from-white/15 to-white/0">
          <OutlineThumb outline={outline} className="h-[8vh] w-[15vh] text-lc-chalk" />
        </span>
        <span className="flex min-w-0 flex-col">
          <span className="text-[clamp(16px,3vh,34px)] leading-tight font-bold tracking-wide text-lc-chalk uppercase">Next session</span>
          <span className="truncate text-[clamp(13px,2.1vh,24px)] text-lc-fog">{circuit}</span>
          <span className="truncate text-[clamp(12px,1.9vh,22px)] text-lc-slate">
            {carTitle}, {look.short} livery
          </span>
        </span>
      </button>
    </div>
  );
};

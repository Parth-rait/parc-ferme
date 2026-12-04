// New in Parc Fermé (design): the circuit select screen of the home hub (Race Weekend), in the Horizon pass's event-select look. Look and navigation only.
"use client";

import React from "react";
import { SourceChip } from "@/components/SourceChip";
import { focusOnHover } from "@/components/menu/useFocusNav";
import type { ModelSource } from "@/lib/model-source";
import type { LapOutline } from "@/lib/home/lap-outline";
import { GRADE_NOTES, type HomeGrade } from "./home-data";
import { GradeBadge, OutlineThumb } from "./home-ui";

export interface CircuitItem {
  id: string;
  venueName: string;
  layout: string;
  country: string;
  lengthM: number;
  turns: number;
  grade: HomeGrade;
  outline: LapOutline | null;
  source: ModelSource | null;
}

/**
 * Circuit select: DRY / WET (WET is unsupported in version one), a rule, the circuit's name big with its layout under
 * it, an info card (the map on a faint grid, Turns, Circuit length, Lap record), the circuit's outline large behind,
 * and a row of circuit tiles along the bottom, the selected one with the white border.
 */
export const CircuitSelect: React.FC<{
  items: readonly CircuitItem[];
  selectedId: string;
  onSelect: (id: string) => void;
  /** The existing filters and the grade legend, kept above the tiles */
  toolbar: React.ReactNode;
  lengthText: (m: number) => string;
}> = ({ items, selectedId, onSelect, toolbar, lengthText }) => {
  const cur = items.find((i) => i.id === selectedId) ?? items[0];
  return (
    <div className="flex flex-col gap-3 pt-1">
      <section aria-label="Circuit select" className="relative min-h-[clamp(320px,46vh,560px)] overflow-hidden">
        {cur?.outline ? (
          <div aria-hidden className="absolute inset-y-4 right-4 left-[42%] text-lc-chalk opacity-40">
            <OutlineThumb key={cur.id} outline={cur.outline} className="fh-fade-in h-full w-full" />
          </div>
        ) : null}
        {cur ? (
          <div className="relative z-10 flex max-w-[min(32rem,92%)] flex-col gap-2.5">
            <span className="fh-label">Race weekend</span>
            <div>
              <h2 className="fh-title">{cur.venueName}</h2>
              <p className="m-0 pt-1 text-[clamp(14px,2vh,20px)] font-bold tracking-wide text-white/80 uppercase">{cur.layout}</p>
            </div>
            <div role="group" aria-label="Conditions" className="fh-tabs justify-start">
              <span className="fh-tab" aria-selected="true" aria-current="true">
                Dry
              </span>
              <span role="img" aria-label="Wet: unsupported in version one" title="Unsupported in v1" className="fh-tab cursor-not-allowed opacity-45">
                Wet
              </span>
            </div>
            <div className="fh-panel flex flex-col" aria-label={`${cur.venueName}, ${cur.layout}`}>
              <div className="fh-panel-head">
                Circuit
                <span className="flex items-center gap-2">
                  <GradeBadge grade={cur.grade} size="sm" title={GRADE_NOTES.circuits[cur.grade]} />
                  {cur.source ? <SourceChip source={cur.source} /> : null}
                </span>
              </div>
              <div
                aria-hidden
                className="relative h-[clamp(120px,17vh,200px)] overflow-hidden"
                style={{ backgroundImage: "linear-gradient(rgb(255 255 255 / 0.05) 1px,transparent 1px),linear-gradient(90deg,rgb(255 255 255 / 0.05) 1px,transparent 1px)", backgroundSize: "18px 18px" }}
              >
                <OutlineThumb outline={cur.outline} className="h-full w-full p-3 text-lc-chalk" />
              </div>
              <dl className="fh-dl border-t border-white/10">
                {[
                  ["Turns", String(cur.turns)],
                  ["Circuit length", lengthText(cur.lengthM)],
                  ["Country", cur.country || "—"],
                  ["Lap record", "—"],
                ].map(([k, v]) => (
                  <React.Fragment key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </React.Fragment>
                ))}
              </dl>
            </div>
          </div>
        ) : null}
      </section>

      <div className="flex flex-wrap items-center gap-2">{toolbar}</div>

      <div role="group" aria-label="Circuits" className="grid auto-cols-[calc(var(--u)*0.78)] grid-flow-col gap-1 overflow-x-auto px-1 pt-2 pb-3 [scrollbar-width:none]">
        {items.map((c) => {
          const on = c.id === cur?.id;
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={on}
              aria-label={`${c.venueName}, ${c.layout}`}
              data-selected={on ? "" : undefined}
              data-current={on ? "" : undefined}
              data-nav-default={on ? "" : undefined}
              onClick={() => onSelect(c.id)}
              onFocus={() => onSelect(c.id)}
              onPointerEnter={focusOnHover}
              className={`fh-tile h-[calc(var(--u)*0.5)] items-start justify-start text-left ${on ? "" : "fh-tile--glass"}`}
            >
              <span className="fh-tile-name w-full truncate text-[calc(var(--u)*0.075)]">{c.venueName}</span>
              <span className="fh-tile-sub w-full truncate">{c.layout}</span>
              <OutlineThumb outline={c.outline} className="mt-1 min-h-0 w-full flex-1" />
            </button>
          );
        })}
      </div>
    </div>
  );
};

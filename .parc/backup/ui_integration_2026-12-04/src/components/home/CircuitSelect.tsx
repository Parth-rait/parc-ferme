// New in Parc Fermé (design): the circuit select screen of the home hub (Race Weekend). Look and navigation only.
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
    <div className="flex flex-col gap-3">
      <section aria-label="Circuit select" className="lc-facets relative min-h-[clamp(320px,44vh,520px)] overflow-hidden rounded-xl border border-white/10">
        {cur?.outline ? (
          <div aria-hidden className="absolute inset-y-6 right-6 left-[44%] text-lc-chalk opacity-30">
            <OutlineThumb outline={cur.outline} className="h-full w-full" />
          </div>
        ) : null}
        <div className="absolute inset-0 bg-linear-to-r from-black/70 via-black/30 to-transparent" aria-hidden />
        {cur ? (
          <div className="relative z-10 flex max-w-[min(34rem,92%)] flex-col gap-3 p-6">
            <div role="group" aria-label="Conditions" className="flex items-center gap-2">
              <span className="lc-whitebar inline-flex h-9 items-center px-4 text-[15px] font-extrabold tracking-wide uppercase" aria-current="true">
                Dry
              </span>
              <span
                role="img"
                aria-label="Wet: unsupported in version one"
                title="Unsupported in v1"
                className="inline-flex h-9 cursor-not-allowed items-center px-3 text-[15px] font-extrabold tracking-wide text-lc-dim uppercase"
              >
                Wet
              </span>
            </div>
            <span aria-hidden className="lc-rule" />
            <div>
              <h2 className="lc-tile-title m-0 text-[clamp(26px,3.2vw,46px)] text-lc-chalk">{cur.venueName}</h2>
              <p className="lc-body m-0 pt-1 text-[16px] tracking-wide text-lc-fog uppercase">{cur.layout}</p>
            </div>
            <div className="lc-panel flex flex-col gap-3 border-l-2 border-l-lc-volt p-4" aria-label={`${cur.venueName}, ${cur.layout}`}>
              <div aria-hidden className="relative h-36 overflow-hidden rounded-md bg-black/40" style={{ backgroundImage: "linear-gradient(#ffffff0d 1px,transparent 1px),linear-gradient(90deg,#ffffff0d 1px,transparent 1px)", backgroundSize: "18px 18px" }}>
                <OutlineThumb outline={cur.outline} className="h-full w-full text-lc-chalk" />
              </div>
              <dl className="m-0 flex flex-col text-[14px]">
                {[
                  ["Turns", String(cur.turns)],
                  ["Circuit length", lengthText(cur.lengthM)],
                  ["Lap record", "—"],
                ].map(([k, v]) => (
                  <div key={k} className="flex items-baseline justify-between border-b border-white/10 py-1.5 last:border-0">
                    <dt className="text-lc-slate">{k}</dt>
                    <dd className="lc-mono m-0 text-lc-chalk">{v}</dd>
                  </div>
                ))}
              </dl>
              <div className="flex flex-wrap items-center gap-2">
                <GradeBadge grade={cur.grade} size="sm" title={GRADE_NOTES.circuits[cur.grade]} />
                {cur.source ? <SourceChip source={cur.source} /> : null}
              </div>
            </div>
          </div>
        ) : null}
      </section>

      <div className="flex flex-wrap items-center gap-2">{toolbar}</div>

      <div role="group" aria-label="Circuits" className="grid auto-cols-[minmax(10.5rem,1fr)] grid-flow-col gap-3 overflow-x-auto px-1 pt-2 pb-3 [scrollbar-width:none] lg:auto-cols-[minmax(13rem,16rem)]">
        {items.map((c) => {
          const on = c.id === cur?.id;
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={on}
              aria-label={`${c.venueName}, ${c.layout}`}
              data-selected={on ? "" : undefined}
              data-nav-default={on ? "" : undefined}
              onClick={() => onSelect(c.id)}
              onFocus={() => onSelect(c.id)}
              onPointerEnter={focusOnHover}
              className="lc-tile flex h-[7.5rem] cursor-pointer flex-col p-3 text-left text-lc-chalk outline-none focus-visible:outline-none"
            >
              <span className="lc-title truncate text-[14px] tracking-wide">{c.venueName}</span>
              <span className="truncate text-[11px] font-semibold tracking-wide text-lc-slate uppercase">{c.layout}</span>
              <OutlineThumb outline={c.outline} className="mt-1 min-h-0 flex-1 text-lc-chalk" />
            </button>
          );
        })}
      </div>
    </div>
  );
};

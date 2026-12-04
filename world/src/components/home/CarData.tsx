// New in Parc Fermé (design): the Car data screen of the Garage, laid out like a console racer's car setup screen: tabs
// across the top, a list of rows with the selected one a white bar, a description under it and the car in profile on the
// right. It is read-only: it shows the model inputs of the car (lib/cars/car-spec.ts) and changes nothing.
"use client";

import React, { useId, useState } from "react";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { cx } from "@/components/ui/styles";
import { TAG_LABEL, TAG_NOTE, type SpecRow, type SpecTab, type SpecZone } from "@/lib/cars/car-spec";

type Part = "wings" | "body" | "unit" | "wheels";
const ACTIVE_PARTS: Record<SpecZone, Part[]> = {
  chassis: ["body"],
  power: ["unit"],
  transmission: ["unit"],
  aero: ["wings"],
  suspension: ["wheels"],
  brakes: ["wheels"],
  tyres: ["wheels"],
};

/**
 * A generic open-wheel car in profile, drawn from plain shapes in the team colour. The part the tab is about stays lit
 * and the rest dims, as the car does beside a setup list.
 */
const CarProfile: React.FC<{ zone: SpecZone; color: string }> = ({ zone, color }) => {
  const on = ACTIVE_PARTS[zone];
  const o = (p: Part) => (on.includes(p) ? 1 : 0.26);
  const tr = "opacity 220ms var(--lc-ease)";
  return (
    <svg viewBox="0 0 380 150" role="img" aria-label="The car in profile" className="h-auto w-full">
      <line x1="10" y1="122" x2="370" y2="122" stroke="rgb(255 255 255 / 0.18)" strokeWidth="1" />
      <g style={{ opacity: o("body"), transition: tr }}>
        <path d="M44 104 L62 80 L124 72 L152 58 L194 54 L220 68 L266 84 L338 96 L344 102 L304 106 L120 106 Z" fill={color} stroke="rgb(255 255 255 / 0.5)" strokeWidth="1.5" strokeLinejoin="round" />
        <path d="M150 60 Q176 38 202 58" fill="none" stroke="rgb(255 255 255 / 0.7)" strokeWidth="3" strokeLinecap="round" />
        <path d="M168 66 Q178 54 190 64 Z" fill="#0b0b0c" />
      </g>
      <g style={{ opacity: o("unit"), transition: tr }}>
        <path d="M86 84 L128 76 L150 84 L150 104 L90 104 Z" fill="rgb(255 255 255 / 0.18)" stroke="rgb(255 255 255 / 0.7)" strokeWidth="1.5" strokeLinejoin="round" />
        <circle cx="108" cy="92" r="4" fill="rgb(255 255 255 / 0.7)" />
      </g>
      <g style={{ opacity: o("wings"), transition: tr }}>
        <rect x="26" y="44" width="38" height="6" rx="1.5" fill="#f5f5f5" />
        <rect x="26" y="38" width="38" height="4" rx="1.5" fill="rgb(255 255 255 / 0.55)" />
        <line x1="46" y1="50" x2="52" y2="82" stroke="rgb(255 255 255 / 0.6)" strokeWidth="2" />
        <rect x="296" y="108" width="62" height="6" rx="1.5" fill="#f5f5f5" />
        <rect x="350" y="102" width="4" height="14" rx="1" fill="rgb(255 255 255 / 0.55)" />
      </g>
      <g style={{ opacity: o("wheels"), transition: tr }}>
        <circle cx="96" cy="96" r="26" fill="#111214" stroke="rgb(255 255 255 / 0.65)" strokeWidth="2" />
        <circle cx="96" cy="96" r="13" fill="none" stroke="rgb(255 255 255 / 0.7)" strokeWidth="2" />
        <circle cx="96" cy="96" r="3" fill="rgb(255 255 255 / 0.7)" />
        <circle cx="282" cy="98" r="24" fill="#111214" stroke="rgb(255 255 255 / 0.65)" strokeWidth="2" />
        <circle cx="282" cy="98" r="12" fill="none" stroke="rgb(255 255 255 / 0.7)" strokeWidth="2" />
        <circle cx="282" cy="98" r="3" fill="rgb(255 255 255 / 0.7)" />
      </g>
    </svg>
  );
};

const Bar: React.FC<{ fraction: number }> = ({ fraction }) => (
  <span aria-hidden className="relative block h-[6px] w-full rounded-[2px] bg-current/20">
    <span className="absolute inset-y-0 left-0 rounded-[2px] bg-current" style={{ width: `${Math.round(fraction * 100)}%` }} />
    <span className="absolute -top-[3px] h-[12px] w-[3px] rounded-[1px] bg-current" style={{ left: `calc(${Math.round(fraction * 100)}% - 1.5px)` }} />
  </span>
);

const Row: React.FC<{ row: SpecRow; selected: boolean; onSelect: () => void; describedBy: string }> = ({ row, selected, onSelect, describedBy }) => (
  <button
    type="button"
    aria-pressed={selected}
    aria-describedby={selected ? describedBy : undefined}
    data-selected={selected ? "" : undefined}
    data-nav-default={selected ? "" : undefined}
    onClick={onSelect}
    onFocus={onSelect}
    onPointerEnter={focusOnHover}
    className={cx(
      "grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 rounded-lg px-4 py-2.5 text-left outline-none focus-visible:outline-none",
      selected ? "lc-whitebar" : "text-lc-fog hover:bg-white/5",
    )}
  >
    <span className="truncate text-[14px] font-semibold tracking-wide">{row.label}</span>
    <span className="flex items-center justify-end gap-3">
      <span className="text-[14px] font-bold tabular-nums">{row.value}</span>
      <span className="w-[4.25rem] rounded-[3px] border border-current px-1.5 py-px text-center text-[10px] font-bold tracking-wider uppercase opacity-70">{TAG_LABEL[row.tag]}</span>
    </span>
    {row.fraction !== undefined ? (
      <span className="col-span-2 flex items-center gap-3">
        <Bar fraction={row.fraction} />
        {row.range ? <span className="shrink-0 text-[11px] font-semibold tabular-nums opacity-70">{row.range}</span> : null}
      </span>
    ) : null}
  </button>
);

export const CarData: React.FC<{ title: string; tabs: SpecTab[]; color: string }> = ({ title, tabs, color }) => {
  const [tabIndex, setTabIndex] = useState(0);
  const [rowId, setRowId] = useState<string | null>(null);
  const uid = useId();
  const tab = tabs[tabIndex] ?? tabs[0];
  const row = tab.rows.find((r) => r.id === rowId) ?? tab.rows[0];
  const descId = `${uid}-desc`;
  const go = (i: number) => {
    setTabIndex((i + tabs.length) % tabs.length);
    setRowId(null);
  };
  return (
    <section aria-label={`${title}, car data`} className="lc-facets lc-facets-tint relative overflow-hidden rounded-xl border border-white/10 p-5" style={{ "--lc-team": color } as React.CSSProperties}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-2">
          <span className="lc-label">Car data</span>
          <span aria-hidden className="lc-rule w-[min(430px,100%)]" />
          <h2 className="lc-tile-title m-0 text-[clamp(26px,3.2vw,44px)] text-lc-chalk">{title}</h2>
        </div>
        <p className="m-0 max-w-[26rem] text-right text-[12px] text-lc-slate">
          Read only. These are the model inputs of the World's car, not measurements of a real one.
        </p>
      </div>

      <div role="tablist" aria-label="Car data sections" className="mt-4 flex flex-wrap gap-1.5">
        {tabs.map((t, i) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${uid}-tab-${t.id}`}
            aria-selected={i === tabIndex}
            aria-controls={`${uid}-panel`}
            tabIndex={i === tabIndex ? 0 : -1}
            onClick={() => go(i)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") {
                e.preventDefault();
                go(tabIndex + 1);
              } else if (e.key === "ArrowLeft") {
                e.preventDefault();
                go(tabIndex - 1);
              }
            }}
            className={cx(
              "lc-label cursor-pointer rounded-md px-3.5 py-1.5 text-[13px] outline-none focus-visible:outline-none",
              i === tabIndex ? "lc-whitebar" : "text-lc-slate hover:text-lc-chalk",
            )}
          >
            {t.title}
          </button>
        ))}
      </div>

      <div id={`${uid}-panel`} role="tabpanel" aria-labelledby={`${uid}-tab-${tab.id}`} className="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="lc-panel flex flex-col gap-1 p-2">
          {tab.rows.map((r) => (
            <Row key={r.id} row={r} selected={r.id === row.id} onSelect={() => setRowId(r.id)} describedBy={descId} />
          ))}
        </div>
        <div className="flex flex-col justify-between gap-4">
          <div className="lc-panel p-4">
            <CarProfile zone={tab.id} color={color} />
          </div>
          <div id={descId} aria-live="polite" className="lc-desc rounded-r-md px-4 py-3">
            <p className="m-0 text-[13px] leading-snug text-lc-fog">{row.note}</p>
            <p className="m-0 mt-2 text-[11px] font-semibold tracking-wide text-lc-slate uppercase">
              {TAG_LABEL[row.tag]}: {TAG_NOTE[row.tag]}
            </p>
          </div>
        </div>
      </div>
    </section>
  );
};

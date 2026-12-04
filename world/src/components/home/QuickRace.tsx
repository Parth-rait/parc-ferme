// New in Parc Fermé (design): the Quick Race screen of the home hub (session setup), laid out as Forza Horizon 5's tune screen (Horizon pass); START RACE is the action dock's (HomeHub). The first rows step the hub's picks;
// the race rows read and write the game's own saved race setup, so the game starts on what is set here.
"use client";

import React, { useEffect, useState } from "react";
import { focusOnHover } from "@/components/menu/useFocusNav";
import { Icon } from "@/components/ui/icons";
import type { FieldTeam } from "@/data/field";
import { lookForTeam } from "@/data/team-looks";
import type { LapOutline } from "@/lib/home/lap-outline";
import { OutlineThumb } from "./home-ui";
import { loadPlayerSettings, savePlayerSettings } from "@/lib/settings/player-settings";
import { DEFAULT_RACE_SETUP, RACE_LAP_OPTIONS, RACE_OPPONENT_OPTIONS, RACE_START_LABELS, type RaceSetup } from "@/lib/sim/race-setup";
import { AI_SKILL_DEFAULT, aiSkillLabel } from "@/lib/sim/ai-tuning";

export interface PickRow {
  id: string;
  label: string;
  value: string;
  help: string;
  step: (by: 1 | -1) => void;
  open: () => void;
}

const DAMAGE_LABEL = { off: "Off", reduced: "Reduced", full: "Full" } as const;
const DAMAGE_ORDER = ["off", "reduced", "full"] as const;
const START_ORDER = ["standing", "rolling"] as const;

/** The next value of a list, wrapping */
const cycle = <T,>(list: readonly T[], cur: T, by: 1 | -1): T => list[(Math.max(0, list.indexOf(cur)) + by + list.length) % list.length];

/** One option row: a label on the left, "‹ value ›" on the right. The selected row (the cursor) is the white bar. */
const Row: React.FC<{
  label: string;
  value: React.ReactNode;
  onStep?: (by: 1 | -1) => void;
  onOpen?: () => void;
  onFocusRow: () => void;
  disabled?: boolean;
  navDefault?: boolean;
  bar?: React.ReactNode;
}> = ({ label, value, onStep, onOpen, onFocusRow, disabled, navDefault, bar }) => {
  const btn = "inline-flex size-8 cursor-pointer items-center justify-center rounded-full outline-none focus-visible:outline-none";
  return (
    <li data-setting-row="" className="f1-qrow grid min-h-11 grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] items-center gap-x-3 px-3 py-1">
      <span className={`text-[13px] font-bold tracking-wide uppercase ${disabled ? "opacity-50" : ""}`}>{label}</span>
      <span className="flex min-w-0 items-center gap-1">
        {onStep && !disabled ? (
          <button type="button" aria-label={`Previous ${label}`} onClick={() => onStep(-1)} onFocus={onFocusRow} onPointerEnter={focusOnHover} className={btn}>
            <Icon name="previous" size="sm" />
          </button>
        ) : (
          <span className="size-8" />
        )}
        {bar}
        <button
          type="button"
          onClick={onOpen ?? (onStep ? () => onStep(1) : undefined)}
          onFocus={onFocusRow}
          onPointerEnter={focusOnHover}
          disabled={disabled}
          data-nav-default={navDefault ? "" : undefined}
          className={`min-w-0 flex-1 cursor-pointer truncate text-center text-[14px] font-semibold outline-none focus-visible:outline-none ${disabled ? "cursor-not-allowed text-lc-dim" : ""}`}
        >
          {value}
        </button>
        {onStep && !disabled ? (
          <button type="button" aria-label={`Next ${label}`} onClick={() => onStep(1)} onFocus={onFocusRow} onPointerEnter={focusOnHover} className={btn}>
            <Icon name="next" size="sm" />
          </button>
        ) : null}
      </span>
    </li>
  );
};

/** A group of rows: the F1 24 list has no group headings, only the rows (the title stays for screen readers) */
const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <>
    <li className="sr-only">{title}</li>
    {children}
  </>
);

export const QuickRace: React.FC<{
  team: FieldTeam;
  picks: PickRow[];
  picked: { trackId: string; carId: string };
  stats: string;
  /** The circuit's outline for the track card */
  outline?: LapOutline | null;
}> = ({ team, picks, stats, outline = null }) => {
  const [race, setRace] = useState<RaceSetup>(DEFAULT_RACE_SETUP);
  const [skill, setSkill] = useState(AI_SKILL_DEFAULT);
  const [help, setHelp] = useState(picks[0]?.help ?? "");
  useEffect(() => {
    try {
      const s = loadPlayerSettings();
      setRace(s.race);
      setSkill(s.aiSkill);
    } catch {
      // No saved setup: the defaults
    }
  }, []);
  const save = (nextRace: RaceSetup, nextSkill: number) => {
    setRace(nextRace);
    setSkill(nextSkill);
    try {
      savePlayerSettings({ ...loadPlayerSettings(), race: nextRace, aiSkill: nextSkill });
    } catch {
      // Storage unavailable: the choice lasts for this visit
    }
  };
  const patch = (p: Partial<RaceSetup>) => save({ ...race, ...p }, skill);
  const on = (text: string) => () => setHelp(text);
  const cells = 10;
  const look = lookForTeam(team);
  const circuitName = picks.find((p) => p.id === "circuit")?.value ?? "";
  return (
    <div className="f1-garage flex min-h-full w-full flex-col gap-3 px-[3%] pt-[1.5%] pb-[2%]">
      <span className="fh-label">Quick race</span>
      <h2 className="fh-title">{circuitName}</h2>
      <div className="grid items-start gap-1 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.9fr)_minmax(0,0.8fr)]">
      <section aria-label="Race setup" className="fh-panel flex flex-col">
        <div className="fh-panel-head">
          Event settings
          <span className="opacity-60">Left and right to change</span>
        </div>
        <ul className="m-0 flex list-none flex-col p-0">
          <Section title="Grid">
            {picks.map((r, i) => (
              <Row key={r.id} label={r.label} value={r.value} onStep={r.step} onOpen={r.open} onFocusRow={on(r.help)} navDefault={i === 0} />
            ))}
          </Section>
          <Section title="Race">
            <Row
              label="Laps"
              value={`${race.laps}`}
              onStep={(by) => patch({ laps: cycle(RACE_LAP_OPTIONS, RACE_LAP_OPTIONS.includes(race.laps as (typeof RACE_LAP_OPTIONS)[number]) ? (race.laps as (typeof RACE_LAP_OPTIONS)[number]) : RACE_LAP_OPTIONS[1], by) })}
              onFocusRow={on("How many laps the race runs.")}
            />
            <Row
              label="AI cars"
              value={`${race.opponents}`}
              onStep={(by) => patch({ opponents: cycle(RACE_OPPONENT_OPTIONS, RACE_OPPONENT_OPTIONS.includes(race.opponents as (typeof RACE_OPPONENT_OPTIONS)[number]) ? (race.opponents as (typeof RACE_OPPONENT_OPTIONS)[number]) : RACE_OPPONENT_OPTIONS[1], by) })}
              onFocusRow={on("How many AI cars start with you.")}
            />
            <Row label="Start" value={RACE_START_LABELS[race.start]} onStep={(by) => patch({ start: cycle(START_ORDER, race.start, by) })} onFocusRow={on("A standing start from the grid, or a rolling one.")} />
          </Section>
          <Section title="AI driver level">
            <Row
              label="AI driver level"
              value={`${skill} (${aiSkillLabel(skill)})`}
              onStep={(by) => save(race, Math.min(100, Math.max(0, skill + by * 5)))}
              onFocusRow={on("How hard the AI drivers push, from 0 to 100.")}
              bar={
                <span aria-hidden className="flex w-24 shrink-0 gap-[3px]">
                  {Array.from({ length: cells }, (_, i) => (
                    <span key={i} className="lc-stat-cell" data-on={i < Math.round((skill / 100) * cells) ? "" : undefined} />
                  ))}
                </span>
              }
            />
          </Section>
          <Section title="Damage">
            <Row label="Damage" value={DAMAGE_LABEL[race.damage]} onStep={(by) => patch({ damage: cycle(DAMAGE_ORDER, race.damage, by) })} onFocusRow={on("How much contact damages the car.")} />
          </Section>
          <Section title="Conditions">
            <Row label="Weather" value="Dry" onFocusRow={on("Dry only: wet running is unsupported in this version.")} disabled />
          </Section>
        </ul>
      </section>
      <section aria-label="Circuit" className="fh-panel flex flex-col">
        <div className="fh-panel-head">Circuit</div>
        <div className="relative flex min-h-[clamp(200px,32vh,380px)] items-center justify-center p-4">
          <OutlineThumb outline={outline} className="h-full max-h-[30vh] w-full text-lc-chalk" />
        </div>
        <dl className="fh-dl border-t border-white/10">
          <dt>Length</dt>
          <dd>{stats.replace(/\.$/, "")}</dd>
          <dt>Race</dt>
          <dd>
            {race.laps} laps, {race.opponents} AI
          </dd>
          <dt>Start</dt>
          <dd>{RACE_START_LABELS[race.start]}</dd>
        </dl>
      </section>
      <section aria-label="Session summary" className="flex flex-col gap-1">
        <div className="fh-panel">
          <div className="fh-panel-head fh-panel-head--plum">Description</div>
          <p className="fh-callout m-0" role="status">
            {help}
          </p>
          <p className="m-0 px-3 py-3 text-[clamp(12px,1.55vh,15px)] leading-relaxed text-lc-fog">
            Every row reads and writes the game&apos;s saved race setup, so the race starts on what you set here.
          </p>
        </div>
        <div className="fh-panel border-l-4" style={{ borderLeftColor: look.primary }}>
          <div className="fh-panel-head">Your team</div>
          <div className="px-3 py-2.5">
            <div className="fh-title text-[clamp(20px,3vh,32px)]">{look.name}</div>
            <div className="pt-1 text-[clamp(12px,1.5vh,15px)] text-lc-fog">
              {aiSkillLabel(skill)} AI, {RACE_START_LABELS[race.start].toLowerCase()} start, damage {DAMAGE_LABEL[race.damage].toLowerCase()}, dry
            </div>
          </div>
        </div>
      </section>
      </div>
    </div>
  );
};

// Modified by Parc Fermé (design): the Horizon pass's look for the drive setup (FH5 step list, labels, tiles and dock,
// with the Blender studio car in the chosen livery); the steps, keys, settings and what each button does are unchanged.
"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useFocusNav } from "./useFocusNav";
import { isMenuNavSuspended } from "./useMenuNav";
import { useInputMode } from "./input-mode";
import { DeviceStep } from "./steps/DeviceStep";
import { KeyboardStep } from "./steps/KeyboardStep";
import { ControllerStep } from "./steps/ControllerStep";
import { WheelStep } from "./steps/WheelStep";
import { AssistsStep } from "./steps/AssistsStep";
import { CarStep } from "./steps/CarStep";
import type { SetupStepProps } from "./steps/types";
import { isTouchDevice } from "@/lib/input/touch-input";
import { LiveryTurntable } from "@/components/home/LiveryTurntable";
import { hasLiveryRender } from "@/data/livery-renders";
import { Button, SettingsDetailProvider } from "@/components/ui";
import { Icon } from "@/components/ui/icons";
import { KeyCap, PadGlyph, PromptBar } from "@/components/ui/prompts";
import { cx } from "@/components/ui/styles";
import { SettingsEnvProvider, type SettingsEnv } from "@/components/settings/env";

export type WizardStepId = "device" | "setup" | "assists" | "car";
/** The first visit, or the same setup run again from Settings > Controls > Device */
export type WizardMode = "first-run" | "again";

const STEPS: readonly WizardStepId[] = ["device", "setup", "assists", "car"];

const SETUP_TITLES = { keyboard: "Keyboard", controller: "Controller", wheel: "Wheel and pedals" } as const;

const STEP_INFO: Record<Exclude<WizardStepId, "setup">, { title: string; detail: string }> = {
  device: { title: "How do you drive?", detail: "Pick your input. It can be changed any time in Settings." },
  assists: { title: "Driving assists", detail: "Pick a starting point. Every assist is in Settings, under Driving." },
  car: { title: "Your car", detail: "Choose a car and livery, then head for the grid." },
};

export interface FirstRunWizardProps extends SetupStepProps {
  mode: WizardMode;
  /** The current car's steering lock (road-wheel degrees), for the countersteer sliders */
  steerLockDeg?: number;
  /** Finished (first run: start driving; again: return) */
  onFinish: () => void;
  /** Left via Back on the first step */
  onExit: () => void;
  /** Skip the rest with defaults (first run only) */
  onSkip?: () => void;
  onStepChange?: (step: WizardStepId) => void;
}

/**
 * First-run setup (device, its setup, assists, car), also run again from Settings. Docked left so the car stays
 * visible on the right. Its rows are the Settings screen's own, shown at the Simple level.
 */
export const FirstRunWizard: React.FC<FirstRunWizardProps> = (props) => {
  const { mode, onFinish, onExit, onSkip, onStepChange } = props;
  // A touch screen offers its own controls first; driving by touch has no key setup to go through
  const [touchFirst] = useState(isTouchDevice);
  const [touchPicked, setTouchPicked] = useState(touchFirst);
  const steps = touchFirst && touchPicked ? STEPS.filter((s) => s !== "setup") : STEPS;
  const [rawStepIndex, setStepIndex] = useState(0);
  // Clamped: the list can get shorter while open (touch picked), and must not run past its end
  const stepIndex = Math.min(rawStepIndex, steps.length - 1);
  const step = steps[stepIndex];
  const last = stepIndex === steps.length - 1;
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  /** The player chose a device on the first step: auto-detect must not override it when they come back to it */
  const devicePickedRef = useRef(mode === "again");
  const { mode: inputMode, family } = useInputMode();
  const pad = inputMode === "pad";

  const env: SettingsEnv = useMemo(
    () => ({
      settings: props.settings,
      update: props.onChangeSettings,
      rumble: props.gamepadRumble,
      onToggleRumble: props.onToggleGamepadRumble,
      steerLockDeg: props.steerLockDeg,
      carId: props.carId,
      vehicleModel: props.vehicleModel,
    }),
    [props.settings, props.onChangeSettings, props.gamepadRumble, props.onToggleGamepadRumble, props.steerLockDeg, props.carId, props.vehicleModel],
  );

  useEffect(() => {
    onStepChange?.(step);
    bodyRef.current?.scrollTo({ top: 0 });
    // A new step starts on its marked first row (or its first control), never on a reset
    requestAnimationFrame(() => {
      const body = bodyRef.current;
      if (!body) return;
      const el =
        body.querySelector<HTMLElement>("[data-nav-default]") ??
        body.querySelector<HTMLElement>("button:not([disabled]):not([data-card-reset]):not([data-nav-skip]), input:not([disabled])");
      el?.focus({ preventScroll: true });
    });
  }, [step, onStepChange]);

  const next = () => (last ? onFinish() : setStepIndex(stepIndex + 1));
  const back = () => (stepIndex === 0 ? onExit() : setStepIndex(stepIndex - 1));

  // B / Esc back, Menu next, LB / RB (Q / E) step back / next; Enter continues unless a control has focus
  useFocusNav(rootRef, { onBack: back, onStart: next, onPrevTab: back, onNextTab: next, autoFocus: false });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // useFocusNav runs first and marks the keys it handled; like it, this stays out of a capture or calibration
      if (e.defaultPrevented || isMenuNavSuspended() || (e.code !== "Enter" && e.code !== "NumpadEnter")) return;
      // Controls that take Enter themselves (buttons, links, fields), as useFocusNav leaves them
      const el = document.activeElement;
      if (
        el instanceof HTMLButtonElement ||
        el instanceof HTMLAnchorElement ||
        el instanceof HTMLInputElement ||
        el instanceof HTMLTextAreaElement ||
        el instanceof HTMLSelectElement
      )
        return;
      e.preventDefault();
      next();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const device = props.settings.device;
  const info =
    step === "setup"
      ? {
          title: SETUP_TITLES[device],
          detail:
            device === "wheel"
              ? "Calibrate steering and pedals, and map your paddles."
              : device === "controller"
                ? "Check your inputs and pick how the steering feels."
                : "Every key can be changed: press a key's slot, then the new key.",
        }
      : STEP_INFO[step];

  const stepTitle = (s: WizardStepId) => (s === "setup" ? SETUP_TITLES[device] : STEP_INFO[s].title);
  // The main column's width follows the step: the wheel's two columns get the most room, the car the least
  const mainWidth =
    step === "setup" && device === "wheel"
      ? "max-w-[1240px]"
      : step === "car"
        ? "max-w-[640px]"
        : "max-w-[800px]";

  const livery = props.selectedLivery;
  const deviceName = touchFirst && touchPicked ? "Touch" : SETUP_TITLES[device];
  return (
    <div ref={rootRef} className="pf-wizard lc-ui-zoom pointer-events-auto fixed inset-0 z-40 flex">
      <span aria-hidden className="pf-wizard-wash" />
      <SettingsEnvProvider value={env}>
        <SettingsDetailProvider value="simple">
          <div className="relative flex h-full w-full flex-col pt-[max(1.5rem,env(safe-area-inset-top))] pr-[max(1.25rem,env(safe-area-inset-right))] pb-[max(1.25rem,env(safe-area-inset-bottom))] pl-[max(1.25rem,env(safe-area-inset-left))] sm:pr-[max(2.5rem,env(safe-area-inset-right))] sm:pl-[max(2.5rem,env(safe-area-inset-left))] short:pt-[max(0.75rem,env(safe-area-inset-top))] short:pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            {/* Top bar: the brand, and what this screen is */}
            <div className="flex items-center justify-between gap-4">
              <span className="fh-brand">
                <span aria-hidden className="fh-brand-mark" />
                Parc Fermé
              </span>
              <span className="fh-chip max-sm:hidden">
                <span aria-hidden className="fh-chip-mark" data-tone="sun" />
                {mode === "first-run" ? "Drive: quick setup" : "Controls setup"}
              </span>
            </div>

            <div className="mt-[2.4vh] flex min-h-0 flex-1 gap-[2.4vw] short:mt-2">
              {/* Step list (roomy screens): where the player is; a finished step can be clicked to go back to it */}
              <aside className="hidden w-[clamp(220px,16vw,300px)] shrink-0 flex-col not-compact:flex">
                <span className="fh-label mb-3">Setup</span>
                <nav aria-label="Setup steps" className="flex flex-col gap-1">
                  {steps.map((s, i) => {
                    const done = i < stepIndex;
                    const current = i === stepIndex;
                    const inner = (
                      <>
                        <span className="pf-step-num">{done ? <Icon name="check" label="Done" /> : i + 1}</span>
                        <span className="pf-step-name">{stepTitle(s)}</span>
                      </>
                    );
                    return done ? (
                      <button key={s} type="button" className="pf-step" data-state="done" onClick={() => setStepIndex(i)}>
                        {inner}
                      </button>
                    ) : (
                      <div key={s} aria-current={current ? "step" : undefined} className="pf-step" data-state={current ? "current" : "todo"}>
                        {inner}
                      </div>
                    );
                  })}
                </nav>
              </aside>

              <div className={cx("flex min-w-0 flex-1 flex-col", mainWidth)}>
                <span className="fh-label">
                  Step {stepIndex + 1} of {steps.length}
                </span>
                <h1 className="fh-title mt-2 text-[clamp(30px,5.4vh,60px)] short:mt-1">{info.title}</h1>
                <p className="m-0 mt-2 text-[clamp(14px,1.7vh,17px)] font-semibold text-white/80 short:hidden">{info.detail}</p>

                {/* Progress (phones and short windows, where the step list is hidden) */}
                <div className="mt-4 flex items-center gap-1.5 not-compact:hidden short:mt-2" aria-hidden>
                  {steps.map((s, i) => (
                    <span key={s} className={cx("h-1.5 flex-1", i < stepIndex ? "bg-white/70" : i === stepIndex ? "bg-fh-pink" : "bg-white/15")} />
                  ))}
                  <span className="lc-mono ml-1.5 shrink-0 text-[11px] text-white/70">
                    {stepIndex + 1} of {steps.length}
                  </span>
                </div>

                <div ref={bodyRef} className="pf-wizard-body -mx-1.5 mt-4 min-h-0 flex-1 overflow-y-auto px-1.5 pt-1 pb-2 not-compact:mt-6 short:mt-2">
                  {step === "device" ? (
                    <DeviceStep pickedRef={devicePickedRef} touch={touchFirst ? { picked: touchPicked, onPick: setTouchPicked } : null} />
                  ) : null}
                  {step === "setup" && device === "keyboard" ? <KeyboardStep /> : null}
                  {step === "setup" && device === "controller" ? <ControllerStep /> : null}
                  {step === "setup" && device === "wheel" ? <WheelStep /> : null}
                  {step === "assists" ? <AssistsStep /> : null}
                  {step === "car" ? <CarStep {...props} /> : null}
                </div>
              </div>

              {/* Wide screens: the car the player takes out, as FH5's event card shows it (the Blender studio car in the livery) */}
              {hasLiveryRender(livery.id) && !(step === "setup" && device === "wheel") ? (
                <aside aria-label="Your car" className="hidden w-[clamp(280px,22vw,400px)] shrink-0 flex-col justify-end min-[1280px]:flex">
                  <div className="fh-panel">
                    <div className="fh-panel-head">Your car</div>
                    <LiveryTurntable key={livery.id} liveryId={livery.id} label={`Your car in the ${livery.name} livery, turning`} className="h-[clamp(120px,17vh,190px)] w-full" />
                    <dl className="fh-dl pb-1">
                      <dt>Livery</dt>
                      <dd>{livery.name}</dd>
                      <dt>Team</dt>
                      <dd>{livery.team}</dd>
                      <dt>Input</dt>
                      <dd>{deviceName}</dd>
                    </dl>
                  </div>
                  <div className="fh-callout mt-1">{last ? "Lights out puts you on the grid." : "Pick a livery on the last step."}</div>
                </aside>
              ) : null}
            </div>

            <div className="fh-dock mt-4 flex flex-wrap items-center justify-between gap-3.5 pt-4 short:mt-2 short:pt-2">
              <div className="flex items-center gap-3">
                <Button variant="secondary" onClick={back} prompt={pad ? <PadGlyph button="b" family={family} /> : <KeyCap>Esc</KeyCap>}>
                  {stepIndex === 0 ? (mode === "first-run" ? "Main menu" : "Close") : "Back"}
                </Button>
                {onSkip && !last ? (
                  <Button variant="ghost" size="sm" onClick={onSkip}>
                    Skip and use defaults
                  </Button>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-5.5">
                <PromptBar
                  rule={false}
                  className="hidden sm:flex"
                  prompts={[
                    { action: "move", label: "Move" },
                    { action: "select", label: "Select" },
                    { action: "tabs", label: "Step" },
                  ]}
                />
                <Button variant="primary" onClick={next} prompt={pad ? <PadGlyph button="menu" family={family} /> : <KeyCap tone="ink">Enter</KeyCap>}>
                  {last ? (mode === "first-run" ? "Lights out" : "Done") : "Next"}
                </Button>
              </div>
            </div>
          </div>
        </SettingsDetailProvider>
      </SettingsEnvProvider>
    </div>
  );
};

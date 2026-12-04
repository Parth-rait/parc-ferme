import type { ComponentType } from "react";
import { CompareMode } from "./CompareMode";
import { FullRaceMode } from "./FullRaceMode";
import { ReplayMode } from "./ReplayMode";
import { WhatIfMode } from "./WhatIfMode";
import type { ModeId, ModeProps } from "./types";

/** One view per mode, registered here; the shell does not change when a mode does. */
export const MODE_VIEWS: Record<ModeId, ComponentType<ModeProps>> = {
  replay: ReplayMode,
  whatif: WhatIfMode,
  compare: CompareMode,
  fullrace: FullRaceMode,
};

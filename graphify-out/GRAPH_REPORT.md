# Graph Report - src  (2026-12-04)

## Corpus Check
- Large corpus: 437 files · ~693,818 words. Semantic extraction will be expensive (many Claude tokens). Consider running on a subfolder.

## Summary
- 6847 nodes · 19355 edges · 180 communities (170 shown, 10 thin omitted)
- Extraction: 98% EXTRACTED · 2% INFERRED · 0% AMBIGUOUS · INFERRED: 467 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Car Browser UI
- F12026 Car Scene
- Settings Assists
- 2026 Physics Core
- Shared UI Buttons
- Tyre and Badge Symbols
- Drive Session Core
- Wheel Force Feedback
- Drivetrain Runtime
- Car Setup Tuning
- Brake Physics
- Circuit Select Home
- Replay Controls
- DualSense Pairing
- Lap Plausibility
- Button Capture
- FFB Pairing Simulator
- Menu and Leaderboard
- Aero HUD Readouts
- DualSense Protocol
- Player Settings
- Lap Map HUD
- Official Results
- Car Aero and Dynamics
- Board Table
- AI Opponent Field
- Electronics and Assists
- HUD Mode State
- F12026 Car Config
- Home Page
- Prototype Suspension
- HID Device Helpers
- Race Schedule Net
- Vehicle Models
- Admin Fetch and Live
- Touch Controls
- LC26 Engine
- Flag Icons
- Broadcast Camera Rig
- App Error Pages
- Setup Wizard
- Sim Creation and Config
- Session and HID Wheel
- AI Track Data
- Corner Rig Render
- Kit Sections
- Assist Curve Setup
- About Page
- Car Skin and Locks
- Drive Session App
- Lobby Messages
- KTX2 Model Loader
- AI Car Control
- Nissan R33 Config
- Contact Guard
- Drawn Surface Rules
- LC26 Car Model
- F1 Telemetry HUD
- Car Materials
- GT3 Car Model
- Nissan R32 Config
- Setup Sheet
- Host and Wake Sim
- Golden Hour Environment
- Track Data Scenery
- FFB Device Layout
- Online Host and Guest
- 2026 Car Builder
- Turbo and Aero Data
- Multiplayer Panel
- Race Rules Panel
- AI Tuning Params
- F1 Car Rig
- DualSense Audio Haptics
- Tyre Settle Memo
- Wheel FFB Curve
- Menu Gate and Requests
- Car Data Panel
- Hosted Content Map
- Driver Figure
- Podium Shot
- Race Results
- Physical Sky
- Drawn Surfaces Apply
- Pad Button Map
- Gamepad Haptics
- Logo Geometry
- Suspension Kinematics
- Weather and Damage Sim
- FFB Toolbox
- Shift Cue
- Coverage List
- Conditions Panel
- Logitech Session
- Car State Shape
- Render Profiler
- Teams Panel
- Races Card
- Scenery Detail
- Track Limits
- Home Hub
- Profile Settings
- Weather Model
- Admin Build Days
- Route Handlers
- Seat Panel
- Car Audio Engine
- Damage Widget
- Lap Summary
- Ported Wheel Dash
- Race Control Setup
- Update Ready Reload
- Wire Protocol
- Admin Stats
- Keyboard Step
- Loop Grid
- Turn Save State
- KTX2 Loader
- Admin UI
- Kit Page
- Car Reflection Probe
- Kerb and Patch Height
- Ground Detail
- GT3 Dash Display
- Venue Model Loader
- AI Learning
- Tune and Axle
- Engine Audio Specs
- Race Incidents
- Car Grid Cells
- Ambient Weather
- Tyre Squeal FX
- Opponent Audio
- Delta Bar
- Keyboard Pedals
- Asset Progress
- Mirror and Planar UV
- Overtaking Rules
- GLTF Loader
- Course Limits
- Puddle Wetness
- Tyre Setup Ranges
- DualSense Haptics Session
- Asphalt Sheen
- Dash State
- Track Evolution
- Tyre Slide FX
- Admin Dashboard
- Surface Attach
- Tyre Subdivide
- Auto Gearbox
- Admin Charts
- Telemetry Out
- AI Car Incidents
- Lc26 Sound Bank
- Road Texture
- Force Writer
- Post FX
- Painter Banner
- Startup Monitor
- Contact Patch
- Track Colliders
- Track Collider Query
- Ghost Alignment
- Brand Images
- Name Filter
- Network Vehicle Packets
- Brand Design Assets
- Home Lap Times
- Shift Lights
- Conditions Compare
- Play Error Pages
- Driver Key
- Sim Worker
- Font License Docs
- Engine Bank Loader
- Admin Averages
- Golden Hour Env
- Convex Hull
- Brand Alt Text

## God Nodes (most connected - your core abstractions)
1. `Icon()` - 138 edges
2. `LibreCorsaSimulator()` - 136 edges
3. `F12026CarSim` - 120 edges
4. `F1Physics2026` - 119 edges
5. `Button()` - 109 edges
6. `Badge()` - 99 edges
7. `cx()` - 92 edges
8. `MultiplayerSyncManager` - 89 edges
9. `VehiclePhysics` - 85 edges
10. `CarTelemetry` - 82 edges

## Surprising Connections (you probably didn't know these)
- `manifest()` --calls--> `withBasePath()`  [EXTRACTED]
  app/manifest.ts → lib/base-path.ts
- `PlayPage()` --calls--> `TrackGate()`  [EXTRACTED]
  app/play/page.tsx → components/TrackGate.tsx
- `LibreCorsaSimulator()` --indirect_call--> `boardStatusOf()`  [INFERRED]
  components/LibreCorsaSimulator.tsx → lib/net/leaderboard.ts
- `LapSummaryProps` --references--> `LapSummaryData`  [EXTRACTED]
  components/hud/LapSummary.tsx → lib/sim/lap-types.ts
- `typesOf()` --indirect_call--> `circuitType()`  [INFERRED]
  components/menu/CircuitBrowser.tsx → lib/track-registry.ts

## Import Cycles
- 2-file cycle: `lib/input/webhid-ffb.ts -> lib/input/webhid-logitech-hidpp.ts -> lib/input/webhid-ffb.ts`
- 2-file cycle: `lib/input/webhid-ffb.ts -> lib/input/webhid-thrustmaster.ts -> lib/input/webhid-ffb.ts`

## Hyperedges (group relationships)
- **SIL OFL 1.1 font licenses in world/src/app/fonts** — world_src_app_fonts_ofl_bigshouldersdisplay, world_src_app_fonts_ofl_chakrapetch, world_src_app_fonts_ofl_geist, world_src_app_fonts_ofl_orbitron, world_src_app_fonts_ofl_saira, world_src_app_fonts_ofl_titilliumweb, world_src_app_fonts_ofl_bigshouldersdisplay_sil_open_font_license_1_1 [EXTRACTED 1.00]
- **OpenGraph brand lockup (logo, wordmark, claim, tagline)** — world_src_app_opengraph_image_logo, world_src_app_opengraph_image_wordmark, world_src_app_opengraph_image_500hz_claim, world_src_app_opengraph_image_tagline [INFERRED 0.75]

## Communities (180 total, 10 thin omitted)

### Community 0 - "Car Browser UI"
Cohesion: 0.04
Nodes (108): byName(), CarBrowser(), CarThumb(), physicsLabel(), QUALITIES, CarPhysicsSwitch(), CarPicker(), AERO_PRESETS (+100 more)

### Community 1 - "F12026 Car Scene"
Cohesion: 0.03
Nodes (32): BuiltCircuitScene, beyondLayoutEdge(), inLapStretch(), airDensityAt(), assistPresetDials(), autopilotDecel(), autopilotEdgeMarginM(), autopilotLateralRange() (+24 more)

### Community 2 - "Settings Assists"
Cohesion: 0.03
Nodes (102): ds(), steerLockRows, ASSIST_LEVELS, AssistLevel, assistLevel, assistSliders(), autoGearbox, boardWidget (+94 more)

### Community 3 - "2026 Physics Core"
Cohesion: 0.03
Nodes (100): AxleRuntime, _basis, _comp, _compVel, defaultTyreSetup(), _dF, ErsControllerKey, ErsControllerRuntime (+92 more)

### Community 4 - "Shared UI Buttons"
Cohesion: 0.05
Nodes (85): focusOnHover(), ButtonProps, ButtonSize, ButtonVariant, CommonProps, Dots(), IconButtonProps, NativeButton (+77 more)

### Community 5 - "Tyre and Badge Symbols"
Cohesion: 0.05
Nodes (85): BAR, COMPOUND_KINDS, CUSTOM, FAMILIES, FLAG_KINDS, Group(), ICON_NAMES, OWN_SYMBOLS (+77 more)

### Community 6 - "Drive Session Core"
Cohesion: 0.04
Nodes (51): approach(), DriveSession, animate(), buildAiField(), checkAssets(), compileForComposer(), createCar(), createCarRig() (+43 more)

### Community 7 - "Wheel Force Feedback"
Cohesion: 0.04
Nodes (93): allocateEffect(), bestEffort(), buildReport(), buildSetEffectReport(), put(), putRaw(), ChannelState, clamp() (+85 more)

### Community 8 - "Drivetrain Runtime"
Cohesion: 0.05
Nodes (16): DrivetrainRuntime, F1Physics2026, tyreRollingRadius(), AiControlOutput, AiVehicleParams, RacingLineDriver, wrapAngle(), startingFuelKg() (+8 more)

### Community 9 - "Car Setup Tuning"
Cohesion: 0.03
Nodes (74): BRAKE_DUCT_STEP, CHASSIS_LIMITS, chassisKey(), ChassisSetup, clampChassisSetup(), DEFAULT_CHASSIS_SETUP, FUEL_KG_PER_L, FUEL_LOAD (+66 more)

### Community 10 - "Brake Physics"
Cohesion: 0.03
Nodes (89): flatSpotVibrationNm(), BrakeCompoundKind, BrakeDiscState, BrakePadMuCurve, createBrakeDiscState(), evaluateBrakePadMuFactor(), padCurveAt(), resetBrakeDiscState() (+81 more)

### Community 11 - "Circuit Select Home"
Cohesion: 0.05
Nodes (69): CircuitItem, CircuitSelect(), GarageShowroom(), GarageTab, PARTS, TABS, VIEW_BUTTONS, GarageHotspot (+61 more)

### Community 12 - "Replay Controls"
Cohesion: 0.05
Nodes (69): shoulder(), ReplayBar(), SPEEDS, FirstRunWizard(), SETUP_TITLES, STEP_INFO, STEPS, InputMode (+61 more)

### Community 13 - "DualSense Pairing"
Cohesion: 0.06
Nodes (74): DualSensePairPrompt(), padButtonName(), padFamilyOf(), AssistsStep(), ControllerButtonsCard(), name(), ControllerFineTuningCard(), ControllerSetup() (+66 more)

### Community 14 - "Lap Plausibility"
Cohesion: 0.04
Nodes (47): OnlineBoardProps, ReplayState, MAX_LAP_GAP_M, MAX_SPEED_PATH_MISMATCH, MAX_TRACK_PATH_MISMATCH, SPEED_PATH_MARGIN_M, TRACK_PATH_MARGIN_M, cleanDriverName() (+39 more)

### Community 15 - "Button Capture"
Cohesion: 0.05
Nodes (73): CAPTURE_TIMEOUT_S, useButtonCapture(), AxisCalibrator(), CalTarget, ChoiceRotation(), connectHidWheel(), FfbBridgeStatus(), IDLE (+65 more)

### Community 16 - "FFB Pairing Simulator"
Cohesion: 0.05
Nodes (72): signalBoardLap(), FfbPairPrompt(), BOARD_CIRCUITS, challengeOf(), challengeTrackName(), IDLE_PODIUM, idlePodium(), LibreCorsaSimulator() (+64 more)

### Community 17 - "Menu and Leaderboard"
Cohesion: 0.06
Nodes (66): F1TelemetryHudProps, LeaderboardPanelProps, buildCornerMap(), cornerName(), CornersPanel(), DisplayPanelProps, Panel, PauseMenu() (+58 more)

### Community 18 - "Aero HUD Readouts"
Cohesion: 0.09
Nodes (69): aeroModeLabel(), AeroReadout, aeroReadout(), aidsActive(), atShiftPoint(), COMPOUND_COLORS, formatGap(), formatLapTime() (+61 more)

### Community 19 - "DualSense Protocol"
Cohesion: 0.06
Nodes (49): PadLike, batteryFrom(), buildCommonBlock(), buildOutputReport(), buttonsFrom(), byte01(), clampInt(), CommonBlockOptions (+41 more)

### Community 20 - "Player Settings"
Cohesion: 0.05
Nodes (75): AudioSettings, BOARD_WIDGET_MODES, COCKPIT_FOV_MAX_DEG, COCKPIT_FOV_MIN_DEG, COLOR_PALETTES, ColorPalette, DEFAULT_AUDIO_SETTINGS, DEFAULT_CONTENT_LIBRARY (+67 more)

### Community 21 - "Lap Map HUD"
Cohesion: 0.06
Nodes (68): LAP_SPEED_UP, LapMap(), brakeGlowColor(), formatPressureDeltaPsi(), formatPressurePsi(), formatTemp(), formatTempDelta(), HUD_BORDER (+60 more)

### Community 22 - "Official Results"
Cohesion: 0.05
Nodes (34): addFinish(), CarProgress, FinishCheck, finishProblem(), FinishReport, newResultBook(), RESULT_CLOSE_MS, ResultBook (+26 more)

### Community 23 - "Car Aero and Dynamics"
Cohesion: 0.05
Nodes (15): computeDynamicBrakeMigration(), AeroRideHeightMap, compoundData(), PerformanceModeName, PhysicsTyreCompound, ZoneData_DRSZone, inLapWindow(), rhTable() (+7 more)

### Community 24 - "Board Table"
Cohesion: 0.06
Nodes (56): BoardError(), BoardRow, BoardSkeleton(), BoardTable(), MyPlace(), Timed(), behind(), BoardCarTag (+48 more)

### Community 25 - "AI Opponent Field"
Cohesion: 0.05
Nodes (21): PredictedCar, AiOpponentField, followCapMs(), RaceEventsHook, brakingDistanceM(), hazardHalfWidthM(), hazardLine(), inYellowZone() (+13 more)

### Community 26 - "Electronics and Assists"
Cohesion: 0.04
Nodes (64): F12026_ELECTRONICS, F1_ASSIST_DIALS, LC26_CAR_CONFIG, createLc26Sim(), LC26_DATA_SIM_PROFILE, LC26_SIM_PROFILE, lc26TunedProfileCar(), AERO_PACKAGES (+56 more)

### Community 27 - "HUD Mode State"
Cohesion: 0.05
Nodes (51): raceState(), HudMode, HudModeContext, useHudMode(), useHudModeRef(), computeRelatives(), FuelStrategy, fuelStrategy() (+43 more)

### Community 28 - "F12026 Car Config"
Cohesion: 0.04
Nodes (64): AxleTyreData, AwdData, BrakesData, BumpStopSettingsUnits, C1_FRONT, C1_REAR, C1_TEMP, C2_FRONT (+56 more)

### Community 29 - "Home Page"
Cohesion: 0.06
Nodes (53): HomePage(), OUTLINES, thumbOf(), HudMap, SECTOR_COLORS, failedAt, listeners, notify() (+45 more)

### Community 30 - "Prototype Suspension"
Cohesion: 0.04
Nodes (54): AeroData, modBodyHeightM(), ModCornerData, ModCornerStops, modCornerStops(), AERO, CG_HEIGHT, COMPOUND_GRIP (+46 more)

### Community 31 - "HID Device Helpers"
Cohesion: 0.07
Nodes (10): deviceName(), errorMessage(), hexBytes(), HidApiLike, HidTrace, nativeHid(), pickFfbDevice(), tracedDevice() (+2 more)

### Community 32 - "Race Schedule Net"
Cohesion: 0.06
Nodes (53): pageBuild(), DEFAULT_RACE_SLOT_S, nextRaceSlot(), RACE_COUNTDOWN_MS, RACE_JOIN_CUTOFF_MS, raceRules(), RaceSlot, raceSlot() (+45 more)

### Community 33 - "Vehicle Models"
Cohesion: 0.05
Nodes (50): ReflectionQuality, Bucket, Section, ActiveSampleNode, BMW_M4_GT3_SOUND, EngineVoice, F1_2026_SOUND, F1_SAMPLE_LAYERS (+42 more)

### Community 34 - "Admin Fetch and Live"
Cohesion: 0.08
Nodes (55): AdminRead, readAdmin(), ALL_CARS, ASSIST_LABEL, BOARD_PAGE_SIZE, BoardCar, BoardFilter, boardFits() (+47 more)

### Community 35 - "Touch Controls"
Cohesion: 0.05
Nodes (50): HUD_VOID, Analog, ChromeButton(), clamp(), currentOrientationAngle(), edge(), GhostButton(), GhostButtonProps (+42 more)

### Community 36 - "LC26 Engine"
Cohesion: 0.06
Nodes (31): lc26OnRigidBody(), setLc26OnRigidBody(), vehicleModelSpec(), callable, _forward, MemberKind, MEMBERS, RemoteCar (+23 more)

### Community 37 - "Flag Icons"
Cohesion: 0.09
Nodes (52): CLOTH_CLASS, OneFlag(), PAIR, Abs, BrakeDisc, Damage, DrsClosed, DrsOpen (+44 more)

### Community 38 - "Broadcast Camera Rig"
Cohesion: 0.06
Nodes (30): BroadcastCameraOutput, CAM_FORWARD_FLIP, CAM_X_AXIS, CameraRig, CameraRigCar, clamp01(), clampAbs(), clampRange() (+22 more)

### Community 39 - "App Error Pages"
Cohesion: 0.06
Nodes (50): SiteError(), metadata, NotFound(), SiteNotice(), BrowserAction, BrowserCard, BrowserFilter, ContentBrowser() (+42 more)

### Community 40 - "Setup Wizard"
Cohesion: 0.05
Nodes (52): SeatPanelProps, FirstRunWizardProps, SetupStepProps, KeyBindings, PadSensitivity, Lc26CameraAnchor, ALL_CAMERA_MODES, CAMERA_CYCLE (+44 more)

### Community 41 - "Sim Creation and Config"
Cohesion: 0.04
Nodes (48): VehicleModel, CarPhysicsConfig, DamperSettingsUnits, SuspensionsData, TyreGeometry, AERO, buildGt3LoadCurve(), ENGINE (+40 more)

### Community 42 - "Session and HID Wheel"
Cohesion: 0.07
Nodes (39): describeSession(), FfbDeps, apertureParams(), autocentreParams(), be16(), constantForceParams(), describeLogitechHidppInterface(), describeLogitechHidppSession() (+31 more)

### Community 43 - "AI Track Data"
Cohesion: 0.08
Nodes (38): AI_TRACK_DS, AiTrack, aiTrackFor(), cache, PathGeometry, pathGeometry(), sampleGrid(), smoothCircular() (+30 more)

### Community 44 - "Corner Rig Render"
Cohesion: 0.06
Nodes (44): updateFromTelemetry(), updateFromTelemetry(), _carQInv, _carrier, carrierInSteer(), carrierInSteerOf, _carrierInv, _contact (+36 more)

### Community 45 - "Kit Sections"
Cohesion: 0.09
Nodes (46): allRows(), ButtonGroup(), CardDef, CATEGORIES, CategoryDef, ChoicesGroup(), CoreSection(), DEFAULTS (+38 more)

### Community 46 - "Assist Curve Setup"
Cohesion: 0.07
Nodes (39): AssistCurve(), presetRow(), KB_HIGH_SPEED_MS, KB_LOW_SPEED_MS, KB_STEER_RETURN_S, KB_STEER_RISE_S, keyboardRampScales(), KeyboardSteerProfile (+31 more)

### Community 47 - "About Page"
Cohesion: 0.08
Nodes (34): AboutPage(), Link(), metadata, BUILD_ID, chakraPetch, geist, geistMono, jsonLd (+26 more)

### Community 48 - "Car Skin and Locks"
Cohesion: 0.07
Nodes (28): carSkinBaseUrl(), CAR_WHEEL_LOCKS_DEG, LC26_MODEL_URL, addContactShadow(), FOOTPRINT, geometries, seatContactShadow(), ShadowKind (+20 more)

### Community 49 - "Drive Session App"
Cohesion: 0.05
Nodes (37): AppPhase, autoCompoundFor(), DEFAULT_AERO_PRESET, DriveAction, DriveKeys, DRIVER_KEYS, liveryFor(), replayPeerState() (+29 more)

### Community 50 - "Lobby Messages"
Cohesion: 0.10
Nodes (7): FinishMessage, ControlMessage, LobbySettings, RaceStartInfo, MultiplayerSyncManager, clearGrace(), lose()

### Community 51 - "KTX2 Model Loader"
Cohesion: 0.07
Nodes (41): KTX2_MODELS, Ktx2Model, ktx2ModelUrl(), applyAsphaltSheen(), fitVisualRoad(), inheritedTag(), roadReach(), setSceneryTime() (+33 more)

### Community 52 - "AI Car Control"
Cohesion: 0.06
Nodes (36): AiControlCarState, AiControlMode, AiControlOutput, aiControlTraits(), KNOCK_LATERAL_MS, KNOCK_WALL_MS, KNOCK_YAW_RADS, LearnedCorner (+28 more)

### Community 53 - "Nissan R33 Config"
Cohesion: 0.05
Nodes (40): AERO, AXLES, BASE_WHEEL_TORQUE, CG_HEIGHT, ENGINE, ERS, FRONT_BODY_HEIGHT, FRONT_STOPS (+32 more)

### Community 54 - "Contact Guard"
Cohesion: 0.05
Nodes (39): CLEAR_DIST_M, FLAG_AFTER_S, FLAG_OFF_AFTER_S, GHOST_AFTER_S, GuardBody, HazardState, PairGuard, RAM_HORIZON_S (+31 more)

### Community 55 - "Drawn Surface Rules"
Cohesion: 0.07
Nodes (36): DrawnSurfaceRule, asSurface(), closestPointOnTriXZ(), ColliderLayerData, ColliderLayerSource, conformTrackSurfaceColliders(), evalRoad(), createWallEndHit() (+28 more)

### Community 56 - "LC26 Car Model"
Cohesion: 0.06
Nodes (36): attachLc26Model(), setLivery(), setTireCompound(), update(), PHYSICS_TO_TELEMETRY, setFromMatrix(), steerFrame(), TemplateAssets (+28 more)

### Community 57 - "F1 Telemetry HUD"
Cohesion: 0.08
Nodes (32): F1TelemetryHud(), HUD_STYLES, PHONE_STYLE, touchCarState(), useDrsDetectionNotice(), BoardWidget, clampForce(), FfbMeter() (+24 more)

### Community 58 - "Car Materials"
Cohesion: 0.07
Nodes (35): applyBodyPaint(), CARBON_FRAGMENT_PATCHES, CARBON_MATERIALS, CARBON_VERTEX_PATCHES, configure(), conversions, liveryUniforms, PAINT_ZONE_MATERIALS (+27 more)

### Community 59 - "GT3 Car Model"
Cohesion: 0.08
Nodes (35): cameraAnchorsAt(), CAMERAS, CockpitExtras, createGt3CarRig(), DRIVER_CAMERAS, GT3_MODEL_WHEELS, GT3_PAINT_KEYS, GT3_STEER_CENTRE (+27 more)

### Community 60 - "Nissan R32 Config"
Cohesion: 0.05
Nodes (34): AERO, AxleGrip, BODY_CDA, CG_HEIGHT, COMPOUND_GRIP, ENGINE, ERS, FLAT (+26 more)

### Community 61 - "Setup Sheet"
Cohesion: 0.09
Nodes (33): F12026_CAR_CONFIG, BASELINES, camber(), cambers(), CarBaseline, chassisParam(), clampTo(), dampers() (+25 more)

### Community 62 - "Host and Wake Sim"
Cohesion: 0.06
Nodes (12): DriveSessionHost, WakeEmitterCar, COOL_DOWN_PACE, CoolDown, CoolDownMode, CoolDownState, NO_INPUTS, STOP_INPUTS (+4 more)

### Community 63 - "Golden Hour Environment"
Cohesion: 0.08
Nodes (31): applySkyLook(), _ca, _cb, colorCurve(), configureRenderer(), configureSkyUniforms(), createGoldenHourEnvironment(), applySkyChoice() (+23 more)

### Community 64 - "Track Data Scenery"
Cohesion: 0.07
Nodes (35): SceneryCutBox, brakingZoneLevel(), SurfaceTableOverrides, AiPlanCheck, findClosestTrackSample(), getActivePointToPoint(), getActiveTimedLengthM(), getActiveTrackData() (+27 more)

### Community 65 - "FFB Device Layout"
Cohesion: 0.10
Nodes (37): defaultFfbDeps, HidCollectionLike, PidFieldEntry, PidFieldLayout, PidSession, SessionBase, SetupResult, bestEffort() (+29 more)

### Community 66 - "Online Host and Guest"
Cohesion: 0.12
Nodes (7): onlineSocketUrl(), putBack(), fail(), notFound(), fail(), notFound(), sanitizeIceServers()

### Community 67 - "2026 Car Builder"
Cohesion: 0.08
Nodes (23): buildLoftedBodyGeometry(), buildRoundedF1TireGeometry(), createButtonCapTexture(), createCarbonWeaveTexture(), createF1Car2026(), syncDriverForearms(), updateFromTelemetry(), createFrontWingFlapTexture() (+15 more)

### Community 68 - "Turbo and Aero Data"
Cohesion: 0.08
Nodes (29): TurboData, aeroData(), at(), axle(), box(), buildLc26Config(), compound(), damper() (+21 more)

### Community 69 - "Multiplayer Panel"
Cohesion: 0.08
Nodes (25): CLASS_OPTIONS, COLLISION_OPTIONS, ConnectSection(), ManualSdp, MultiplayerPanel(), copyLink(), getInviteUrl(), renderLobby() (+17 more)

### Community 70 - "Race Rules Panel"
Cohesion: 0.09
Nodes (31): AGGRESSION_HINT, OPPONENT_OPTIONS, RaceRulesProps, RaceSetupPanelProps, AiFieldOptions, AiClassId, AiTuningLibrary, cornerOf() (+23 more)

### Community 71 - "AI Tuning Params"
Cohesion: 0.09
Nodes (29): AI_PARAM_RANGES, AI_SKILL_LEVELS, AI_TUNING_DEFAULTS, AI_TUNING_STEP_M, AiSectionOverride, AiSectionParams, AiSkillModifiers, aiSkillModifiers() (+21 more)

### Community 72 - "F1 Car Rig"
Cohesion: 0.08
Nodes (27): F1CarRig2026, PortedSkin, SimCarRig, Lc26ModelInstance, alignWheelAxles(), bodyDropOf(), bodyDrops, CAMERA_KEYS (+19 more)

### Community 73 - "DualSense Audio Haptics"
Cohesion: 0.11
Nodes (27): AudioHapticsStatus, dualSenseAudioHaptics, HapticParams, SILENT_HAPTICS, SinkAudioContext, WORKLET_SOURCE, DualSenseDriveOptions, DualSenseDriver (+19 more)

### Community 74 - "Tyre Settle Memo"
Cohesion: 0.11
Nodes (18): beginSettle(), Entry, f64, Hasher, identities, identity(), keyOf(), memo (+10 more)

### Community 75 - "Wheel FFB Curve"
Cohesion: 0.09
Nodes (30): CAR_WHEEL_LOCK_DEG, DEFAULT_WHEEL_SETTINGS, applyFfbCurve(), DIRECTION_TEST_S, directionTestForce(), FFB_BRIDGE_PORT, FfbConnection, FfbMeterState (+22 more)

### Community 76 - "Menu Gate and Requests"
Cohesion: 0.09
Nodes (31): Gate(), browserName(), COPY, FeedbackContext, FeedbackForm, feedbackIssueUrl(), FeedbackKind, FieldSelect() (+23 more)

### Community 77 - "Car Data Panel"
Cohesion: 0.12
Nodes (30): ACTIVE_PARTS, Bar(), CarData(), CarProfile(), Part, Row(), aero(), brakes() (+22 more)

### Community 78 - "Hosted Content Map"
Cohesion: 0.07
Nodes (22): HOSTED_CONTENT, REPO_CAR_IDS, REPO_TRACK_IDS, trackListed(), createPirelliSidewall(), loadSidewallTexture(), PIRELLI_COMPOUND_COLORS, PIRELLI_SIDEWALL_URL (+14 more)

### Community 79 - "Driver Figure"
Cohesion: 0.08
Nodes (30): _along, Arm, buildShapes(), belt(), onChest(), createDriverFigure(), arm(), mesh() (+22 more)

### Community 80 - "Podium Shot"
Cohesion: 0.08
Nodes (17): finishedRow(), groundHit, PODIUM_SHOT_S, PODIUM_WAIT_S, podiumCameraAt(), podiumCue(), PodiumDirector, PodiumFlow (+9 more)

### Community 81 - "Race Results"
Cohesion: 0.12
Nodes (28): BestLap(), circuitName(), formatRaceTime(), isYou(), JoinNextRace(), LastRaces(), NextRaceProps, ordinal() (+20 more)

### Community 82 - "Physical Sky"
Cohesion: 0.08
Nodes (20): allowReversedDepth(), CLOUD_WIND, CLOUDS_COMPOSITE_PATCHES, CLOUDS_REVERSED_DEPTH_PATCHES, createSkyMaterial(), createSkyQuad(), createSpatiotemporalNoise(), GROUND_ALBEDO (+12 more)

### Community 83 - "Drawn Surfaces Apply"
Cohesion: 0.08
Nodes (31): applyDrawnSurfaceRules(), Band, CASTROL_EDGE_PIT_EXIT, CASTROL_EDGE_ROAD, CASTROL_EDGE_SAUSAGES, DRAWN_SURFACE_RULES, drawnGround(), covers() (+23 more)

### Community 84 - "Pad Button Map"
Cohesion: 0.09
Nodes (29): PAD_BUTTON_NAMES, BODY, bound(), btn(), Chip(), FILL(), GLYPH, LAYOUT (+21 more)

### Community 85 - "Gamepad Haptics"
Cohesion: 0.14
Nodes (28): bodyHeaveG(), clamp01(), ConnectedPad, connectedPads(), createRumbleCues(), createRumbleMixState(), _cues, finiteOr() (+20 more)

### Community 86 - "Logo Geometry"
Cohesion: 0.06
Nodes (29): BADGE_PATH, BARS, CLEAR_SPACE_RATIO, EMBLEM, EMBLEM_GRADIENTS, EMBLEM_MONO, EMBLEM_MONO_SMALL, EMBLEM_SIZE (+21 more)

### Community 87 - "Suspension Kinematics"
Cohesion: 0.08
Nodes (29): mkAxle(), computeRollCentreHeight(), _armA, _armS, _axisA, AxleKinematicsState, buildDoubleWishboneHardpoints(), CornerKinematicsOutput (+21 more)

### Community 88 - "Weather and Damage Sim"
Cohesion: 0.08
Nodes (17): floorStallFactorForClearance(), AeroWakeState, CLEAN_AIR_WAKE_STATE, computeRelativeAirspeed(), DEFAULT_AERO_WAKE, evaluateAeroWakeDeficit(), evaluateRollAeroFactor(), RelativeAirspeed (+9 more)

### Community 89 - "FFB Toolbox"
Cohesion: 0.08
Nodes (24): clampEased(), COLLISION_BAND, COLLISION_EASE, COLLISION_FADE_S, COLLISION_HOLD_S, COLLISION_RELEASE_BLEND, COLLISION_SEED_SAMPLES, COLLISION_SLEW_TAU_S (+16 more)

### Community 90 - "Shift Cue"
Cohesion: 0.13
Nodes (8): ShiftCue, clockMs(), ffbStrengthFor(), finiteOr0(), revLedMask(), softLockForce(), unapplyFfbCurve(), WheelFfbClient

### Community 91 - "Coverage List"
Cohesion: 0.10
Nodes (27): counted(), CoverageList(), GroupFilter, GROUPS, langOf(), CARD, CARD_ICON, CARD_LINK (+19 more)

### Community 92 - "Conditions Panel"
Cohesion: 0.08
Nodes (27): clock(), ConditionsReadout, trackStateLabel(), WEATHER_ICONS, SIM_REALISM_LABELS, DEFAULT_TRACK_EVOLUTION_SAMPLE, GROOVE_DUST_DAMPING, NO_COLLISION (+19 more)

### Community 93 - "Logitech Session"
Cohesion: 0.08
Nodes (27): describeNonPid(), LogitechClassicSession, thrustmasterRefusal(), unsupportedMessage(), HIDPP_MAX_RANGE_DEG, HIDPP_MIN_RANGE_DEG, LG4FF_MAX_RANGE_DEG, LG4FF_MIN_RANGE_DEG (+19 more)

### Community 94 - "Car State Shape"
Cohesion: 0.10
Nodes (17): blankCarState(), blankTyre(), blankWheel(), captureCarState(), CarState, CarStateView, copyTyre(), PAGE_OWNED_TELEMETRY (+9 more)

### Community 95 - "Render Profiler"
Cohesion: 0.12
Nodes (19): durations, RenderProfiler(), PLAY_HREF, read(), rememberPicks(), storedPicks(), write(), TrackGate() (+11 more)

### Community 96 - "Teams Panel"
Cohesion: 0.10
Nodes (15): DriverBlock(), signed(), StatBar(), altitudeTip(), ContinuePrompt(), LightColumn(), LoadingScreen(), statusLine() (+7 more)

### Community 97 - "Races Card"
Cohesion: 0.17
Nodes (26): plural(), RaceResultsLines(), RacesCard(), RacesCardProps, useRaceResults(), useRaceWaiting(), WaitingLine(), count() (+18 more)

### Community 98 - "Scenery Detail"
Cohesion: 0.11
Nodes (25): applySceneryDetail(), FRAGMENT_PATCHES, hash2(), Patch, patched, prepareTreeGeometry(), find(), union() (+17 more)

### Community 99 - "Track Limits"
Cohesion: 0.11
Nodes (12): COURSE_CUT_MARGIN_S, COURSE_CUT_MIN_PENALTY_S, Excursion, FIRST_PENALTY_S, REPEAT_PENALTY_S, STRIKES_PER_PENALTY, TrackLimitsEvent, TrackLimitsFrame (+4 more)

### Community 100 - "Home Hub"
Cohesion: 0.14
Nodes (21): HomeHub(), lengthOf(), LayoutChoice(), ConditionsPanel(), steps(), temp(), RaceRules(), useRaceDistance() (+13 more)

### Community 101 - "Profile Settings"
Cohesion: 0.09
Nodes (22): autoUpload, telemetryOut, COLOR_NAMES, ColourRow(), set(), DRIVER_COLORS, DriverTab(), commitCode() (+14 more)

### Community 102 - "Weather Model"
Cohesion: 0.08
Nodes (25): CLOCK_MAX_H, CLOCK_MIN_H, DEFAULT_WEATHER_DURATION_S, DRY_WEATHER_SAMPLE, GOLDEN_HOUR_AZIMUTH_DEG, GOLDEN_HOUR_CLOCK_H, GOLDEN_HOUR_ELEVATION_DEG, InterpolatedNodeWeather (+17 more)

### Community 103 - "Admin Build Days"
Cohesion: 0.10
Nodes (18): idWords(), BuildDay, buildDays(), BuildOnDay, BuildUse, DEPLOY_SHARE, asIs(), CloudflareState (+10 more)

### Community 104 - "Route Handlers"
Cohesion: 0.11
Nodes (20): dynamic, GET(), buildIdFromEnv(), clamp(), DecodedState, decoder, decodeState(), half3() (+12 more)

### Community 105 - "Seat Panel"
Cohesion: 0.11
Nodes (20): formatValue(), HoldButton(), PAD, Row, RowKey, ROWS, SeatPanel(), RailRowProps (+12 more)

### Community 107 - "Damage Widget"
Cohesion: 0.13
Nodes (21): damageColor(), DamageWidget(), pct(), worstPart(), HUD_BRAKE, HUD_CAUTION, HUD_GLASS, HUD_INFO (+13 more)

### Community 108 - "Lap Summary"
Cohesion: 0.17
Nodes (22): CornerChart(), cornerDelta(), cornerName(), defaultCorner(), DriverNameLine(), LapCard(), LapSummary(), LapSummaryProps (+14 more)

### Community 109 - "Ported Wheel Dash"
Cohesion: 0.12
Nodes (15): PortedWheelDash, RevLed, RevLedTable, BLANK_SCREEN, buildDisplayGeometry(), clamp01(), formatLap(), ScreenInput (+7 more)

### Community 110 - "Race Control Setup"
Cohesion: 0.10
Nodes (8): classOf(), emptyStats(), launchReactionS(), hashString(), resolveAiTuning(), seededRng(), GapTimer, LapClock

### Community 111 - "Update Ready Reload"
Cohesion: 0.15
Nodes (22): typing(), useUpdateAutoReload(), autoReload(), AutoReloadInput, autoReloadNow(), autoReloadTriedFor(), BuildInfo, checkForUpdate() (+14 more)

### Community 112 - "Wire Protocol"
Cohesion: 0.20
Nodes (23): asCode(), asColor(), asPeerVehicle(), CAR_CLASSES, clampNum(), clampStr(), COLLISION_MODES, CollisionMode (+15 more)

### Community 113 - "Admin Stats"
Cohesion: 0.12
Nodes (20): Caution(), count(), everyDay(), hours(), ModeLegend(), modeName(), ModeSplitList(), perSession() (+12 more)

### Community 114 - "Keyboard Step"
Cohesion: 0.14
Nodes (21): ARROW_WORDS, FIXED_KEYS, FixedKeysCard(), KeyBindingsCard(), KeyboardSetup(), KeyboardStep(), keyWord(), keyboardFeel (+13 more)

### Community 115 - "Loop Grid"
Cohesion: 0.15
Nodes (4): lerpTable(), LoopGrid, LoopVoice, OpponentVoice

### Community 116 - "Turn Save State"
Cohesion: 0.12
Nodes (20): clearTurn(), saveTurn(), LobbyPlayer, LobbyState, PEER_ID_RE, STATE_SEND_HZ, AXIS_Y, BROKER_HEARTBEAT (+12 more)

### Community 117 - "KTX2 Loader"
Cohesion: 0.15
Nodes (20): acquireKtx2Loader(), Ktx2Mode, ktx2Mode(), ktx2Ready(), NO_TEXELS, probe(), releaseKtx2Loader(), castShadowExtra() (+12 more)

### Community 118 - "Admin UI"
Cohesion: 0.12
Nodes (20): AverageRow, Bar, bytes(), Card(), change(), INK, MODES, MONTHS (+12 more)

### Community 119 - "Kit Page"
Cohesion: 0.14
Nodes (18): KitPage(), metadata, SECTIONS, BACKGROUNDS, Caption(), FaviconPair(), LockupRow(), LogoSection() (+10 more)

### Community 120 - "Car Reflection Probe"
Cohesion: 0.11
Nodes (4): CarReflectionProbe, applyGraphicsQuality(), PostFx, setSceneryQuality()

### Community 121 - "Kerb and Patch Height"
Cohesion: 0.14
Nodes (16): at(), at(), WheelState, sampleProfile(), computeLookaheadVectors(), CURV_LOOK_AHEAD_DISTANCE, CURV_LOOK_AHEAD_VECTOR_SIZE, evaluateDynamicBrakingUrgency() (+8 more)

### Community 122 - "Ground Detail"
Cohesion: 0.17
Nodes (16): applyGroundDetail(), GroundDetailExtras, isGroundDetail(), leafShading(), AlphaKind, alphaKind(), alphaKinds, cleaned (+8 more)

### Community 123 - "GT3 Dash Display"
Cohesion: 0.10
Nodes (17): AidKind, BMW, BMW_BLOCKS, BMW_LED_COLUMN, BMW_LED_ROW, BMW_PAGE, BMW_SCREEN, Box (+9 more)

### Community 124 - "Venue Model Loader"
Cohesion: 0.15
Nodes (12): createVenueLoaders(), LayoutExtras, LoadProgress, loadVenueLayout(), mergeVenueLayout(), nameLikeOneFile(), visit(), refOf() (+4 more)

### Community 125 - "AI Learning"
Cohesion: 0.16
Nodes (11): AiSectionLearner, clampTo(), CornerFrame, CornerState, LEARN_BOUNDS, loadLearnedCorners(), saveLearnedCorners(), STEP (+3 more)

### Community 126 - "Tune and Axle"
Cohesion: 0.12
Nodes (17): axle(), BAR, COLD_SIDE, cornerDamper(), gripCurve(), HEAVE_RATE, LC26_TUNE, LC26_TUNED_CONFIG (+9 more)

### Community 127 - "Engine Audio Specs"
Cohesion: 0.13
Nodes (17): DrivelineSpec, EngineEntry, LC26_AUDIO_DIR, Lc26AudioInputs, Lc26View, LoadFilterSpec, LoopEntry, MguSpec (+9 more)

### Community 128 - "Race Incidents"
Cohesion: 0.16
Nodes (10): FieldIncident, AT_FAULT_COOLDOWN_S, COLLISION_PENALTY_S, COLLISION_RETIRED_PENALTY_S, ContactIncident, Investigation, judgeContact(), RaceControlMessage (+2 more)

### Community 129 - "Car Grid Cells"
Cohesion: 0.14
Nodes (7): buildCsrGrid(), forEachCell(), clearOffroadOverRoad(), onRoad(), votesOnRoad(), gridCell(), TrackWallQuery

### Community 130 - "Ambient Weather"
Cohesion: 0.18
Nodes (13): ambientDay(), ambientTempC(), dayHeat(), defaultWeatherNodesForPreset(), makeNode(), dynamicWeatherAt(), equilibriumWaterMm(), hash01() (+5 more)

### Community 131 - "Tyre Squeal FX"
Cohesion: 0.18
Nodes (9): BRAKE_PITCH, ContactAcousticsRig, ease(), GT_MODELS, num(), per60(), ramp(), setTarget() (+1 more)

### Community 132 - "Opponent Audio"
Cohesion: 0.16
Nodes (8): Lc26AudioManifest, HRTF_VOICES, loadSharedBank(), OPPONENT_VOICES, OpponentAudio, OpponentVoiceStats, pinkNoise(), SharedBank

### Community 133 - "Delta Bar"
Cohesion: 0.20
Nodes (13): Chevron(), DeltaBar(), Trend, useDeltaTrend(), formatDelta(), HUD_GAIN, HUD_SLATE, NO_TIME (+5 more)

### Community 134 - "Keyboard Pedals"
Cohesion: 0.26
Nodes (10): clamp(), clamp01(), KeyboardPedalAssist, lerp(), SlipLimitedPedal, TriggerCues, brakeSlipMargin(), clamp01() (+2 more)

### Community 135 - "Asset Progress"
Cohesion: 0.13
Nodes (14): assetProgress, AssetProgressSnapshot, AssetTask, AssetTaskId, AssetTaskStatus, buildSnapshot(), INITIAL, KNOWN_BYTES (+6 more)

### Community 136 - "Mirror and Planar UV"
Cohesion: 0.17
Nodes (9): planarUvGeometry(), buildMirrorGeometry(), buildPatchGeometry(), EYE_IN_MODEL, GlassPatch, MIRROR_MATERIALS, MirrorSlot, WingMirrorOptions (+1 more)

### Community 137 - "Overtaking Rules"
Cohesion: 0.17
Nodes (12): carOvertakingRules(), crossedForward(), DETECTION_GAP_S, DetectionState, DRS_ENABLED_AFTER_LEADER_LAPS, DRS_FIRST_SEASON, forwardStep(), OVERTAKE_EXTRA_DEPLOY_J (+4 more)

### Community 138 - "GLTF Loader"
Cohesion: 0.17
Nodes (10): createGltfLoader(), DecodeArgs, MeshoptDecoder, PROBE_SOURCE, startWorkers(), workerCount(), activeKtx2Loader(), ktx2ReleaseTexels() (+2 more)

### Community 139 - "Course Limits"
Cohesion: 0.17
Nodes (9): COURSE_CUT_SETTLE_S, COURSE_HOP_M, CourseCutWatch, isCourseHop(), LapStretches, LAYOUT_EDGE_SLACK_M, LAYOUT_KERB_M, LayoutEdgeSample (+1 more)

### Community 140 - "Puddle Wetness"
Cohesion: 0.19
Nodes (3): topographicalPuddleFactor(), WeatherState, wetnessFromWater()

### Community 141 - "Tyre Setup Ranges"
Cohesion: 0.20
Nodes (12): TyreSetupRanges, VEHICLE_MODELS, clampTo(), isFiniteNumber(), loadTyreSetup(), readCamber(), readPressures(), SliderLimits (+4 more)

### Community 143 - "Asphalt Sheen"
Cohesion: 0.17
Nodes (12): advanceAsphaltRain(), createRacingLineMask(), FRAGMENT_PATCHES, maskCache, Patch, RacingLineMask, racingLinePoints(), setAsphaltWetness() (+4 more)

### Community 144 - "Dash State"
Cohesion: 0.19
Nodes (4): DashState, LiveScreen, PageSpec, Surface

### Community 146 - "Tyre Slide FX"
Cohesion: 0.22
Nodes (12): LOCK_CONCENTRATION, MARK_HEAT_FULL_KW, MARK_HEAT_START_KW, MIN_LOAD_N, SLIDE_FULL, SLIDE_START, SMOKE_HEAT_FULL_KW, SMOKE_HEAT_START_KW (+4 more)

### Community 147 - "Admin Dashboard"
Cohesion: 0.21
Nodes (8): AdminStats(), Dashboard, submit(), GateState, loadDashboard(), PROBLEM, AdminPage(), metadata

### Community 148 - "Surface Attach"
Cohesion: 0.20
Nodes (5): bmwSurface(), evoSurface(), findMesh(), gt3MirrorPatches(), screenUvs()

### Community 149 - "Tyre Subdivide"
Cohesion: 0.33
Nodes (10): cache, cornerIndex(), outerRadius(), spanAngle(), splitTread(), midpoint(), radiusOf(), vertexCount() (+2 more)

### Community 150 - "Auto Gearbox"
Cohesion: 0.24
Nodes (8): autoShift(), AutoShiftInput, AutoShiftSchedule, createAutoShiftInput(), downshiftWanted(), MANUAL_OVERRIDE_S, ManualShiftOverride, wantsUpshift()

### Community 151 - "Admin Charts"
Cohesion: 0.31
Nodes (9): Axis(), BarChart(), Columns(), dayLabel(), SplitChart(), TableView(), TrendChart(), dayName() (+1 more)

### Community 152 - "Telemetry Out"
Cohesion: 0.24
Nodes (9): buildTelemetryPacket(), _cues, num(), Quad, quad(), round(), surfaces(), TelemetryOutExtra (+1 more)

### Community 154 - "Lc26 Sound Bank"
Cohesion: 0.24
Nodes (5): clamp01(), drivelineMix(), Lc26SoundBank, loadFilterHz(), mguMix()

### Community 155 - "Road Texture"
Cohesion: 0.20
Nodes (10): bandAmp, bandK, bandKx, bandKz, bandPhase, ROAD_TEXTURE_RMS_M, roadTextureHeightM(), RoadTextureSlope (+2 more)

### Community 157 - "Post FX"
Cohesion: 0.20
Nodes (3): createPostFx(), toneMapAndGrade(), DisplayGradeEffect

### Community 160 - "Contact Patch"
Cohesion: 0.22
Nodes (6): gentler(), _hits, queryContactPatch(), _xs, _zs, GroundHit

### Community 161 - "Track Colliders"
Cohesion: 0.29
Nodes (9): RoadFacing, TrackColliderBuffers, TrackWallBuffers, sendColliders(), cache, roadFacing(), TrackColliderData, trackColliderData() (+1 more)

### Community 163 - "Ghost Alignment"
Cohesion: 0.33
Nodes (9): alignGhostToTrack(), applyGroundTransform(), fitGroundTransform(), GHOST_OPACITY, GroundTransform, isNearIdentity(), offRoadShare(), pathAtFractions() (+1 more)

### Community 164 - "Brand Images"
Cohesion: 0.27
Nodes (10): LibreCorsa Twitter Card Image, LibreCorsa App Icon (LC logo), Open-wheel Race Car (rear view), LibreCorsa Brand Wordmark, Track Minimap with Sector Indicator, Open-source 500 Hz motorsport sim (subtitle), Start Light Gantry, Free, open-source racing sim in your browser (+2 more)

### Community 165 - "Name Filter"
Cohesion: 0.25
Nodes (7): ANYWHERE, ANYWHERE_RE, AS_WORD, AS_WORD_RE, LOOKALIKE, nameProblem(), readable()

### Community 166 - "Network Vehicle Packets"
Cohesion: 0.28
Nodes (3): stateInfoJson(), NetworkVehiclePacket, PeerSnapshotBuffer

### Community 167 - "Brand Design Assets"
Cohesion: 0.31
Nodes (9): OpenGraph preview image (LibreCorsa), Open-source 500 Hz motorsport sim claim, In-game timing HUD overlay (lap time, S1/S2/S3, best/last), LibreCorsa app logo (yellow L with timing dial), Track minimap with sector indicator and STRAIGHT label, Open-wheel race car seen from behind (chase camera), Free, open-source racing sim in your browser, 3D race track scene with grandstand, fence and start gantry (+1 more)

### Community 168 - "Home Lap Times"
Cohesion: 0.36
Nodes (6): afterLoad(), HAS_API, HomeLapTimes(), HomeLapTimesProps, LoadingCard(), OnlineBoard

### Community 170 - "Conditions Compare"
Cohesion: 0.32
Nodes (6): isNum(), sameConditions(), sameNodes(), sanitizeConditions(), sanitizeWeatherNode(), sanitizeWeatherSync()

### Community 171 - "Play Error Pages"
Cohesion: 0.48
Nodes (5): ErrorBoundary(), LightColumn(), Loading(), LibreCorsaLogo(), Meter()

### Community 172 - "Driver Key"
Cohesion: 0.52
Nodes (6): base64Url(), exportDriverKeyFile(), getOrCreateDriverKey(), importDriverKeyFile(), loadDriverKey(), saveDriverKey()

### Community 173 - "Sim Worker"
Cohesion: 0.38
Nodes (3): startSimWorker(), deliver(), fail()

### Community 174 - "Font License Docs"
Cohesion: 0.29
Nodes (7): Big Shoulders Display font license, SIL Open Font License 1.1, Chakra Petch font license, Geist font license, Orbitron font license, Saira font license, Titillium Web font license

### Community 175 - "Engine Bank Loader"
Cohesion: 0.47
Nodes (4): fetchBankFile(), fetchDecode(), runPool(), worker()

### Community 176 - "Admin Averages"
Cohesion: 0.40
Nodes (4): AverageList(), percent(), settingName(), ShareList()

### Community 178 - "Convex Hull"
Cohesion: 1.00
Nodes (3): convexHullIndices(), cross(), half()

### Community 179 - "Brand Alt Text"
Cohesion: 1.00
Nodes (3): OpenGraph image alt text, Parc Fermé: 2026 F1 race-strategy world, Twitter image alt text

## Knowledge Gaps
- **11 isolated node(s):** `Big Shoulders Display font license`, `Chakra Petch font license`, `Geist font license`, `Orbitron font license`, `Saira font license` (+6 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2074 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **10 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `CarTelemetry` connect `HUD Mode State` to `F12026 Car Scene`, `2026 Physics Core`, `Drivetrain Runtime`, `Car Setup Tuning`, `Lap Plausibility`, `Dash State`, `Menu and Leaderboard`, `Aero HUD Readouts`, `Lap Map HUD`, `Telemetry Out`, `Painter Banner`, `LC26 Engine`, `Broadcast Camera Rig`, `Setup Wizard`, `Shift Lights`, `Car Skin and Locks`, `Drive Session App`, `LC26 Car Model`, `F1 Telemetry HUD`, `GT3 Car Model`, `Host and Wake Sim`, `2026 Car Builder`, `F1 Car Rig`, `DualSense Audio Haptics`, `Wheel FFB Curve`, `Podium Shot`, `Gamepad Haptics`, `Shift Cue`, `Car State Shape`, `Damage Widget`, `Ported Wheel Dash`, `GT3 Dash Display`?**
  _High betweenness centrality (0.043) - this node is a cross-community bridge._
- **Are the 41 inferred relationships involving `LibreCorsaSimulator()` (e.g. with `idlePodium()` and `loadAllLocalLaps()`) actually correct?**
  _`LibreCorsaSimulator()` has 41 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Big Shoulders Display font license`, `Chakra Petch font license`, `Geist font license` to the rest of the system?**
  _11 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Car Browser UI` be split into smaller, more focused modules?**
  _Cohesion score 0.0392258064516129 - nodes in this community are weakly interconnected._
- **Why does `VehiclePhysics` connect `Car Aero and Dynamics` to `Contact Patch`, `F12026 Car Scene`, `2026 Physics Core`, `Drivetrain Runtime`, `Car Setup Tuning`, `Brake Physics`, `Sim Creation and Config`, `Auto Gearbox`, `Drawn Surface Rules`, `Weather and Damage Sim`?**
  _High betweenness centrality (0.036) - this node is a cross-community bridge._
- **Should `F12026 Car Scene` be split into smaller, more focused modules?**
  _Cohesion score 0.030483674298875493 - nodes in this community are weakly interconnected._
- **Why does `TireCompound` connect `HUD Mode State` to `Car Browser UI`, `F12026 Car Scene`, `2026 Physics Core`, `Drive Session Core`, `Drivetrain Runtime`, `Car Setup Tuning`, `Lap Plausibility`, `FFB Pairing Simulator`, `Menu and Leaderboard`, `Aero HUD Readouts`, `Lap Map HUD`, `Official Results`, `Electronics and Assists`, `Race Schedule Net`, `Setup Wizard`, `Corner Rig Render`, `Drive Session App`, `LC26 Car Model`, `F1 Telemetry HUD`, `Host and Wake Sim`, `2026 Car Builder`, `F1 Car Rig`, `Hosted Content Map`, `Weather and Damage Sim`, `Wire Protocol`?**
  _High betweenness centrality (0.032) - this node is a cross-community bridge._
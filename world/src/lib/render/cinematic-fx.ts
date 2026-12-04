// New in Parc Fermé (design): the race picture's finishing effects, on top of the inherited AgX chain. Pictures only:
// nothing here reads or writes the simulation (the speed it is given only sizes a blur).
//
//   LensEffect      before bloom, on the linear HDR frame: a clamped sharpen that gives back the detail MSAA and the
//                   render scale soften, a radial speed blur toward the screen edges that grows with speed (none in
//                   the middle of the picture, where the driver looks, and none under reduced motion), and a trace of
//                   lateral colour fringing at the very edges.
//   CinematicGrade  after AgX, replacing the plain contrast / saturation grade: a filmic S-curve (no clipped blacks or
//                   whites), saturation plus vibrance (muted colours gain the most, so liveries and kerbs pop without
//                   skin-hot reds), a cool-shadow / warm-highlight split tone, a soft vignette and a fine animated
//                   grain that also dithers away sky banding.
import * as THREE from "three";
import { BlendFunction, Effect, EffectAttribute } from "postprocessing";

export type FxQuality = "low" | "medium" | "high";

/** Per preset: how much each part of the look is used (Low keeps only the grade, the cheapest part) */
const PRESET: Record<FxQuality, { sharpen: number; blur: number; fringe: number; vignette: number; grain: number }> = {
  low: { sharpen: 0, blur: 0, fringe: 0, vignette: 0.16, grain: 0.006 },
  medium: { sharpen: 0.28, blur: 0.012, fringe: 0.00025, vignette: 0.2, grain: 0.008 },
  high: { sharpen: 0.36, blur: 0.016, fringe: 0.00035, vignette: 0.22, grain: 0.01 },
};

/** Speed (m/s) where the blur starts, and where it is full */
const BLUR_FROM_MS = 45;
const BLUR_FULL_MS = 95;

export class LensEffect extends Effect {
  constructor() {
    super(
      "LensEffect",
      /* glsl */ `
uniform float uSharpen;
uniform float uBlur;
uniform float uFringe;

void mainImage(const in vec4 inputColor, const in vec2 uv, out vec4 outputColor) {
  vec3 c = inputColor.rgb;

  // Sharpen against the four neighbours, clamped to their range so edges get no halo
  if (uSharpen > 0.0) {
    vec3 n = texture2D(inputBuffer, uv + vec2(0.0, texelSize.y)).rgb;
    vec3 s = texture2D(inputBuffer, uv - vec2(0.0, texelSize.y)).rgb;
    vec3 e = texture2D(inputBuffer, uv + vec2(texelSize.x, 0.0)).rgb;
    vec3 w = texture2D(inputBuffer, uv - vec2(texelSize.x, 0.0)).rgb;
    vec3 lo = min(c, min(min(n, s), min(e, w)));
    vec3 hi = max(c, max(max(n, s), max(e, w)));
    c = clamp(c + (c - (n + s + e + w) * 0.25) * uSharpen, lo, hi);
  }

  // Distance from the focus point (a little above the middle: the road ahead), aspect-corrected
  vec2 d = uv - vec2(0.5, 0.56);
  float r = length(d * vec2(aspect, 1.0));

  // Speed blur: streaks along the line to the focus point, only toward the edges
  float k = uBlur * smoothstep(0.38, 1.0, r);
  if (k > 0.0004) {
    vec3 acc = c;
    for (int i = 1; i <= 6; i++) {
      acc += texture2D(inputBuffer, uv - d * k * (float(i) / 6.0)).rgb;
    }
    c = acc / 7.0;
  }

  // Lateral colour fringing, only near the corners
  float f = uFringe * r * r;
  if (f > 0.00002) {
    c.r = mix(c.r, texture2D(inputBuffer, uv + d * f * 8.0).r, 0.7);
    c.b = mix(c.b, texture2D(inputBuffer, uv - d * f * 8.0).b, 0.7);
  }

  outputColor = vec4(c, inputColor.a);
}
`,
      {
        blendFunction: BlendFunction.NORMAL,
        attributes: EffectAttribute.CONVOLUTION,
        uniforms: new Map<string, THREE.Uniform>([
          ["uSharpen", new THREE.Uniform(0)],
          ["uBlur", new THREE.Uniform(0)],
          ["uFringe", new THREE.Uniform(0)],
        ]),
      }
    );
  }
}

/** Display-referred grade after AgX; alpha forced opaque and the result clamped (as the grade it replaces) */
export class CinematicGradeEffect extends Effect {
  constructor(contrast: number, saturation: number) {
    super(
      "CinematicGradeEffect",
      /* glsl */ `
uniform float uContrast;
uniform float uSaturation;
uniform float uVibrance;
uniform float uVignette;
uniform float uGrain;

float pfHash(vec2 p) {
  return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

void mainImage(const in vec4 inputColor, const in vec2 uv, out vec4 outputColor) {
  // grade in a perceptual (gamma 2.2) space so the curve pivots on mid-grey as seen, then back to linear
  vec3 c = pow(clamp(inputColor.rgb, 0.0, 1.0), vec3(1.0 / 2.2));

  // Filmic S-curve: steeper through the mid-tones, rolling into black and white instead of clipping
  c = mix(c, c * c * (3.0 - 2.0 * c), uContrast);

  // Saturation plus vibrance: the least saturated colours gain the most
  float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
  float sat = max(c.r, max(c.g, c.b)) - min(c.r, min(c.g, c.b));
  c = mix(vec3(l), c, 1.0 + uSaturation + uVibrance * (1.0 - sat));

  // Split tone: a little teal into the shadows, a little warmth into the highlights
  c += vec3(-0.010, 0.002, 0.016) * (1.0 - smoothstep(0.0, 0.45, l));
  c += vec3(0.016, 0.006, -0.012) * smoothstep(0.55, 1.0, l);

  // Soft oval vignette
  vec2 v = (uv - 0.5) * vec2(1.0, 0.86);
  c *= 1.0 - uVignette * smoothstep(0.22, 0.78, length(v) * 1.25);

  // Fine animated grain; also dithers the sky's gradients
  float g = pfHash(uv * resolution + fract(time * 7.13) * 97.0) - 0.5;
  c += g * uGrain;

  outputColor = vec4(pow(clamp(c, 0.0, 1.0), vec3(2.2)), 1.0);
}
`,
      {
        uniforms: new Map<string, THREE.Uniform>([
          ["uContrast", new THREE.Uniform(contrast)],
          ["uSaturation", new THREE.Uniform(saturation)],
          ["uVibrance", new THREE.Uniform(0.16)],
          ["uVignette", new THREE.Uniform(PRESET.high.vignette)],
          ["uGrain", new THREE.Uniform(PRESET.high.grain)],
        ]),
      }
    );
  }
}

/**
 * The effects and the state that drives them. Each effect pass gets its own effect instances (an effect belongs to
 * one pass); the setters update all of them.
 */
export class CinematicFx {
  private readonly lenses: LensEffect[] = [];
  private readonly grades: CinematicGradeEffect[] = [];
  private quality: FxQuality = "high";
  private speedMs = 0;
  private readonly reducedMotion =
    typeof window !== "undefined" && (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);

  constructor(
    private readonly contrast: number,
    private readonly saturation: number
  ) {}

  /** A lens effect for one pass (first in its pass: it reads the frame around each pixel) */
  lensEffect(): LensEffect {
    const e = new LensEffect();
    this.lenses.push(e);
    this.apply();
    return e;
  }

  /** A grade for one pass (last in its pass, after the tone mapping) */
  gradeEffect(): CinematicGradeEffect {
    const e = new CinematicGradeEffect(this.contrast, this.saturation);
    this.grades.push(e);
    this.apply();
    return e;
  }

  setQuality(quality: FxQuality): void {
    this.quality = quality;
    this.apply();
  }

  /** The player's speed this frame (m/s; 0 when not driving), eased so a gear change or a kerb does not pulse it */
  setSpeed(speedMs: number, dtSeconds: number): void {
    const target = Number.isFinite(speedMs) ? Math.max(0, speedMs) : 0;
    this.speedMs += (target - this.speedMs) * (1 - Math.exp(-Math.max(0, dtSeconds) * 4));
    this.apply();
  }

  private apply(): void {
    const p = PRESET[this.quality];
    const t = this.reducedMotion ? 0 : THREE.MathUtils.smoothstep(this.speedMs, BLUR_FROM_MS, BLUR_FULL_MS);
    for (const e of this.lenses) {
      e.uniforms.get("uSharpen")!.value = p.sharpen;
      e.uniforms.get("uBlur")!.value = p.blur * t;
      // The fringe grows a little with speed too
      e.uniforms.get("uFringe")!.value = p.fringe * (1 + t);
    }
    for (const e of this.grades) {
      e.uniforms.get("uVignette")!.value = p.vignette;
      e.uniforms.get("uGrain")!.value = p.grain;
    }
  }
}

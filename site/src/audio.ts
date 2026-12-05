// Ambient sound synthesised in the browser: no audio files, nothing borrowed. Off until the visitor asks for it.

type Voice = { name: string; build: (ac: AudioContext, out: GainNode) => () => void };

function noiseBuffer(ac: AudioContext) {
  const b = ac.createBuffer(1, ac.sampleRate * 2, ac.sampleRate);
  const d = b.getChannelData(0);
  let last = 0;
  for (let i = 0; i < d.length; i++) {
    last = (last + 0.02 * (Math.random() * 2 - 1)) / 1.02; // brownish
    d[i] = last * 3.5;
  }
  return b;
}

const VOICES: Voice[] = [
  {
    name: "pit lane — idle",
    build(ac, out) {
      const lp = ac.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.value = 240;
      lp.Q.value = 6;
      const lfo = ac.createOscillator();
      const lfoGain = ac.createGain();
      lfo.frequency.value = 0.08;
      lfoGain.gain.value = 90;
      lfo.connect(lfoGain).connect(lp.frequency);
      const oscs = [55, 55.4, 82.6].map((f) => {
        const o = ac.createOscillator();
        o.type = "sawtooth";
        o.frequency.value = f;
        const g = ac.createGain();
        g.gain.value = 0.08;
        o.connect(g).connect(lp);
        o.start();
        return o;
      });
      lp.connect(out);
      lfo.start();
      return () => [...oscs, lfo].forEach((o) => o.stop());
    },
  },
  {
    name: "tunnel — moving air",
    build(ac, out) {
      const src = ac.createBufferSource();
      src.buffer = noiseBuffer(ac);
      src.loop = true;
      const bp = ac.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.value = 500;
      bp.Q.value = 0.7;
      const lfo = ac.createOscillator();
      const lg = ac.createGain();
      lfo.frequency.value = 0.05;
      lg.gain.value = 320;
      lfo.connect(lg).connect(bp.frequency);
      const g = ac.createGain();
      g.gain.value = 0.9;
      src.connect(bp).connect(g).connect(out);
      src.start();
      lfo.start();
      return () => {
        src.stop();
        lfo.stop();
      };
    },
  },
  {
    name: "garage — hum",
    build(ac, out) {
      const oscs = [110, 164.8, 220.4, 329.6].map((f, i) => {
        const o = ac.createOscillator();
        o.type = "sine";
        o.frequency.value = f;
        const g = ac.createGain();
        g.gain.value = 0.05 / (i + 1);
        o.connect(g).connect(out);
        o.start();
        return o;
      });
      return () => oscs.forEach((o) => o.stop());
    },
  },
];

export function createAmbience() {
  let ac: AudioContext | null = null;
  let master: GainNode | null = null;
  let stopVoice: (() => void) | null = null;
  let idx = 0;

  function play(i: number) {
    if (!ac || !master) return;
    stopVoice?.();
    const bus = ac.createGain();
    bus.gain.value = 1;
    bus.connect(master);
    stopVoice = VOICES[i].build(ac, bus);
  }

  return {
    start() {
      ac ??= new AudioContext();
      void ac.resume();
      master = ac.createGain();
      master.gain.value = 0;
      master.connect(ac.destination);
      master.gain.linearRampToValueAtTime(0.35, ac.currentTime + 1.5);
      play(idx);
      return VOICES[idx].name;
    },
    stop() {
      if (!ac || !master) return;
      const m = master;
      const s = stopVoice;
      m.gain.cancelScheduledValues(ac.currentTime);
      m.gain.setValueAtTime(m.gain.value, ac.currentTime);
      m.gain.linearRampToValueAtTime(0, ac.currentTime + 0.6);
      setTimeout(() => {
        s?.();
        m.disconnect();
      }, 700);
      stopVoice = null;
      master = null;
    },
    next(dir: number) {
      idx = (idx + dir + VOICES.length) % VOICES.length;
      play(idx);
      return VOICES[idx].name;
    },
  };
}

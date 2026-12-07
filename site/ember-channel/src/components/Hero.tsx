import { useEffect, useRef, useState } from "react";
import gsap from "gsap";
import { CONTENT } from "../content";
import { loadImages, type LogImages } from "../lib/loadImages";
import { LogCanvas, type IntroState } from "./LogCanvas";
import { Nav } from "./Nav";
import styles from "./Hero.module.css";

function characters(line: string) {
  return [...line].map((character, index) => <span key={`${character}-${index}`} className={styles.character} aria-hidden="true">{character === " " ? "\u00a0" : character}</span>);
}

export function Hero() {
  const root = useRef<HTMLElement>(null);
  const nav = useRef<HTMLElement>(null);
  const headline = useRef<HTMLHeadingElement>(null);
  const lead = useRef<HTMLParagraphElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const actionCopy = useRef<HTMLParagraphElement>(null);
  const cta = useRef<HTMLAnchorElement>(null);
  const counter = useRef<HTMLParagraphElement>(null);
  const intro = useRef<IntroState>({ zoom: 2.6, pixel: 6 });
  const [images, setImages] = useState<LogImages | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [percent, setPercent] = useState(0);
  const percentRef = useRef(0);

  useEffect(() => {
    const abort = new AbortController();
    let disposed = false;
    const value = { current: 0 };
    const quick = gsap.quickTo(value, "current", { duration: .4, ease: "power1.out", onUpdate: () => {
      percentRef.current = value.current * 100; setPercent(Math.round(percentRef.current));
    } });
    loadImages(abort.signal, (progress) => quick(progress * .9)).then(async (result) => {
      await Promise.allSettled([
        document.fonts.load('italic 500 1em "Playfair Display"'),
        document.fonts.load('400 1em "Instrument Sans"'),
        document.fonts.load('500 1em "Instrument Sans"'),
      ]);
      if (disposed) { result.bare?.close(); result.reveal?.close(); return; }
      setImages(result); setLoaded(true);
    });
    return () => {
      disposed = true; abort.abort(); gsap.killTweensOf(value);
    };
  }, []);

  useEffect(() => {
    if (!loaded || !root.current) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const context = gsap.context(() => {
      const lines = headline.current?.querySelectorAll(`.${styles.character}`) ?? [];
      const content = [nav.current, headline.current, lead.current, bottom.current, actionCopy.current, cta.current].filter(Boolean);
      if (reduced) {
        intro.current.zoom = 1; intro.current.pixel = 0;
        gsap.set(counter.current, { autoAlpha: 0 });
        gsap.set(content, { autoAlpha: 0, filter: "none" });
        gsap.to(content, { autoAlpha: 1, duration: .4, ease: "power1.out", stagger: 0 });
        gsap.to(lines, { autoAlpha: 1, duration: .4, ease: "power1.out", stagger: 0 });
        return;
      }
      gsap.set(intro.current, { zoom: 2.6, pixel: 64 });
      gsap.set(lines, { autoAlpha: 0, filter: "blur(18px)", xPercent: -30 });
      const timeline = gsap.timeline();
      const tally = { value: percentRef.current };
      timeline.to(tally, { value: 100, duration: .8, ease: "power1.out", onUpdate: () => {
        percentRef.current = tally.value; setPercent(Math.round(tally.value));
      } }, 0);
      timeline.to(intro.current, { zoom: 1, duration: .9, ease: "expo.out" }, 0);
      timeline.to(intro.current, { pixel: 1, duration: 1, ease: "none" }, 0);
      timeline.to(counter.current, { autoAlpha: 0, duration: .4, ease: "power1.in" }, .85);
      timeline.to(nav.current, { autoAlpha: 1, filter: "blur(0px)", duration: .5, ease: "power2.out", clearProps: "filter" }, 1);
      timeline.to(lines, { autoAlpha: 1, filter: "blur(0px)", xPercent: 0, duration: .8, ease: "power2.out", stagger: .035, clearProps: "filter,transform" }, 1.3);
      timeline.to(lead.current, { autoAlpha: 1, filter: "blur(0px)", duration: .6, ease: "power2.out", clearProps: "filter" }, 2.1);
      timeline.to(bottom.current, { autoAlpha: 1, filter: "blur(0px)", duration: .6, ease: "power2.out", clearProps: "filter" }, 2.5);
      timeline.to(actionCopy.current, { autoAlpha: 1, filter: "blur(0px)", duration: .6, ease: "power2.out", clearProps: "filter" }, 2.7);
      timeline.to(cta.current, { autoAlpha: 1, filter: "blur(0px)", duration: .6, ease: "power2.out", clearProps: "filter" }, 2.85);
    }, root);
    return () => context.revert();
  }, [loaded]);

  useEffect(() => () => {
    images?.bare?.close(); images?.reveal?.close();
  }, [images]);

  return (
    <main className={`hero ${styles.hero}`} ref={root}>
      <LogCanvas images={images} intro={intro} />
      <Nav ref={nav} />
      <h1 className={styles.headline} ref={headline} aria-label={`${CONTENT.headline[0]} ${CONTENT.headline[1]}`}>
        <span className={`trim ${styles.line} ${styles.displaySerif}`} aria-hidden="true">{characters(CONTENT.headline[0])}</span>
        <span className={`trim ${styles.line} ${styles.displaySans}`} aria-hidden="true">{characters(CONTENT.headline[1])}</span>
      </h1>
      <p className={`${styles.lead} body-copy trim`} ref={lead}>{CONTENT.lead}</p>
      <div className={styles.action}>
        <p className={`${styles.actionCopy} body-copy trim`} ref={actionCopy}>{CONTENT.action}</p>
        <a className={styles.cta} href={CONTENT.nav[1].href} ref={cta}>{CONTENT.cta}</a>
      </div>
      <div className={styles.bottom} ref={bottom}>
        <a className={styles.scroll} href="http://localhost:4173/#archive"><span className={styles.arrow}>↓</span><span>{CONTENT.bottomLeft}</span></a>
        <span>{CONTENT.bottomRight}</span>
      </div>
      <p className={`${styles.counter} counter trim`} ref={counter} aria-live="off"><span>{String(percent).padStart(2, "0")}</span><small>%</small></p>
    </main>
  );
}

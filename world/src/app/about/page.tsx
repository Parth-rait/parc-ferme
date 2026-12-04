import type { Metadata } from "next";
import { LEAD, READ, SiteIntro, SitePage, SiteSection, TEXT_LINK } from "@/components/home/SitePage";
import { ISSUES_URL, REPO_URL, SITE_NAME, SITE_TITLE } from "@/lib/site";

const DESCRIPTION = "What Parc Fermé is, and the work it is built alongside.";

export const metadata: Metadata = {
  title: "About",
  description: DESCRIPTION,
  alternates: { canonical: "/about" },
  openGraph: { type: "website", url: "/about", siteName: SITE_NAME, title: `About | ${SITE_NAME}`, description: DESCRIPTION, locale: "en_US" },
  twitter: { card: "summary", title: `About | ${SITE_NAME}`, description: DESCRIPTION },
};

// The one place this app names the project it is built alongside (owner decision, 2026-12-01). The facts follow
// world/UPSTREAM.json and the credits world/ASSETS.md and world/CREDITS.md require.
const UPSTREAM_URL = "https://github.com/KhazP/librecorsa";
const UPSTREAM_SHA = "70b4bf7fb42e410c91782687f49af1bb3ae0161b";
const UPSTREAM_DATE = "15 November 2026";

const CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/";
const CC_BY_NC_SA_URL = "https://creativecommons.org/licenses/by-nc-sa/4.0/";

const LIST = "lc-body m-0 flex max-w-[68ch] list-disc flex-col gap-3 pl-5 text-[16px] leading-[1.6] marker:text-lc-dim";
const B = "font-semibold text-lc-chalk";

const Link = ({ href, children }: { href: string; children: React.ReactNode }) => (
  <a href={href} target="_blank" rel="noreferrer" className={TEXT_LINK}>
    {children}
  </a>
);

export default function AboutPage() {
  return (
    <SitePage>
      <SiteIntro title={SITE_TITLE}>
        <p className={LEAD}>
          Parc Fermé is a mini F1 strategy team of AI agents built around a lap-level race simulator. It recommends
          dry-race pit and tyre strategy using only what was known at the time, and reviews past decisions as good call,
          mistake, unlucky, lucky or too close to call. It reports how far it can be trusted, shows its work in a chat and
          3D interface, and leaves the final call to a person.
        </p>
        <p className={READ}>
          This app is the World, the simulated 2026 grid the strategy is tried on: a fictional field of twelve cars on the
          RISE Motordrome. Every result it produces is modelled.
        </p>
        <p className="lc-hint m-0 max-w-[68ch]">
          An independent project, not affiliated with Formula 1, the FIA or any team. Source code is on{" "}
          <Link href={REPO_URL}>GitHub</Link>; to report a problem or ask for an asset to be credited or removed,{" "}
          <Link href={ISSUES_URL}>open an issue</Link>.
        </p>
      </SiteIntro>

      <SiteSection id="built-alongside" title="Built alongside LibreCorsa">
        <p className={READ}>
          The World&rsquo;s physics and 3D runtime come from <Link href={UPSTREAM_URL}>LibreCorsa</Link>, an open-source
          browser racing simulator, taken at commit <span className="lc-mono">{UPSTREAM_SHA.slice(0, 7)}</span> (
          {UPSTREAM_DATE}), the pinned commit recorded in <span className="lc-mono">world/UPSTREAM.json</span>. That
          commit is licensed under the <Link href="https://opensource.org/licenses/MIT">MIT licence</Link> (Copyright (c)
          2026 KhazP). LibreCorsa&rsquo;s later code is AGPL-3.0 and none of it is used here.
        </p>
        <p className={READ}>
          The World carries only the assets listed here, each under its own licence. RISE Motordrome is non-commercial and
          share-alike, so the World is non-commercial while it carries it.
        </p>
        <ul className={LIST}>
          <li>
            <span className={B}>RISE Motordrome</span>, the circuit (both layouts): &ldquo;RISE Motordrome by Alp Yalay
            (LibreCorsa), <Link href="https://librecorsa.org">https://librecorsa.org</Link>&rdquo;, licensed under{" "}
            <Link href={CC_BY_NC_SA_URL}>CC BY-NC-SA 4.0</Link>.
          </li>
          <li>
            <span className={B}>Trackside trees and shrubs</span> on that circuit: the acacia tree by evolveduk and the
            &ldquo;Cliff Shrub For Terrain&rdquo; by Natural_Disbuster (lemedesign), both <Link href={CC_BY_URL}>CC BY 4.0</Link>
            , simplified for the simulator.
          </li>
          <li>
            <span className={B}>The 2026 prototype car body</span>: &ldquo;F1 2026 concept (polygon model)&rdquo; by{" "}
            <Link href="https://qvistdesigns.framer.website/">Qvist Designs</Link>,{" "}
            <Link href={CC_BY_URL}>CC BY 4.0</Link>, changed for the simulator. Its steering wheel is from the AM26 model by
            DeX (<Link href="https://skfb.ly/pKNCK">skfb.ly/pKNCK</Link>), <Link href={CC_BY_URL}>CC BY 4.0</Link>.
          </li>
          <li>
            <span className={B}>Texture transcoder</span>: Basis Universal by Binomial LLC, Apache-2.0.
          </li>
        </ul>
        <p className="lc-hint m-0 max-w-[68ch]">
          The full list, with the licence files, is in <span className="lc-mono">world/ASSETS.md</span> and{" "}
          <span className="lc-mono">world/CREDITS.md</span> in the repository. The interface fonts (Geist and Chakra Petch)
          are under the SIL Open Font License 1.1.
        </p>
      </SiteSection>
    </SitePage>
  );
}

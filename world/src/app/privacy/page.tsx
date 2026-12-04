// Modified by Parc Fermé (rebrand): UI name, links and credits only, no change to the simulation; see world/UPSTREAM.md.
import type { Metadata } from "next";
import { LEAD, READ, SiteIntro, SitePage, SiteSection, TEXT_LINK } from "@/components/home/SitePage";
import { ISSUES_URL, REPO_URL, SITE_NAME } from "@/lib/site";

// What this copy keeps about the people who play it. Every statement here follows from the code: the browser's own
// storage, the online side that is off unless NEXT_PUBLIC_ONLINE_API names one (online-config.ts) and the connection
// servers in multiplayer-sync.ts. Change this page in the same commit as anything that changes what is stored or sent.
const DESCRIPTION = "What Parc Fermé keeps in your browser, what it sends online and when, and how to have it removed.";
const UPDATED = "1 December 2026";

export const metadata: Metadata = {
  title: "Privacy",
  description: DESCRIPTION,
  alternates: { canonical: "/privacy" },
  openGraph: { type: "website", url: "/privacy", siteName: SITE_NAME, title: `Privacy | ${SITE_NAME}`, description: DESCRIPTION, locale: "en_US" },
  twitter: { card: "summary", title: `Privacy | ${SITE_NAME}`, description: DESCRIPTION },
};

const LIST = "lc-body m-0 flex max-w-[68ch] list-disc flex-col gap-3 pl-5 text-[16px] leading-[1.6] marker:text-lc-dim";
const B = "font-semibold text-lc-chalk";

export default function PrivacyPage() {
  return (
    <SitePage>
      <SiteIntro title="Privacy">
        <p className={LEAD}>
          Parc Fermé has no accounts, no ads and no third-party trackers, and it sets no cookies. This page says what this
          copy of the game keeps, what it sends online and when.
        </p>
        <p className="lc-hint m-0">Last changed {UPDATED}</p>
      </SiteIntro>

      <SiteSection id="browser" title="What stays in your browser">
        <p className={READ}>
          Your settings, controls, car setups, saved laps and race history are kept in your browser’s own storage on your
          device. None of it leaves your device except as described below, and clearing this site’s data in your browser
          removes all of it.
        </p>
      </SiteSection>

      <SiteSection id="online" title="What goes online, and when">
        <p className={READ}>
          Nothing, unless you open a room with friends. This copy has no online side of its own, so there are no lap boards,
          open races, usage totals or live count, and no lap is posted anywhere.
        </p>
        <ul className={LIST}>
          <li>
            <span className={B}>Rooms with friends.</span> A public pairing service (PeerJS) pairs the players of a room
            code and sees your IP address. After that the cars’ data goes straight between your browsers, so, as in any
            game that connects players directly, the other players’ devices can see your IP address. To find that direct
            route your browser asks public connection servers run by Google, which see your IP address and nothing else.
            Nothing from a room is stored.
          </li>
        </ul>
      </SiteSection>

      <SiteSection id="choices" title="Your choices">
        <p className={READ}>
          You can clear the browser’s storage at any time. For anything else, open an issue on{" "}
          <a href={ISSUES_URL} className={TEXT_LINK}>
            GitHub
          </a>
          . The code that does everything described here is open, in the project’s{" "}
          <a href={REPO_URL} className={TEXT_LINK}>
            repository
          </a>
          . This page changes whenever what the game keeps changes.
        </p>
      </SiteSection>
    </SitePage>
  );
}

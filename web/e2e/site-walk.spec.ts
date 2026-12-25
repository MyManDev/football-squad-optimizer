import { createServer } from "node:http";

import { expect, test as base } from "@playwright/test";

import { type Language } from "../src/i18n/messages";
import { leagueAddress, playersAddress, xrayAddress } from "../src/lib/leagueAddresses";
import { assertVisitHealthy, PAGES, type Publication, visit } from "./liveVisit";
import { readPicks, walkedLeagues, type Walked } from "./siteWalkLeagues";

/**
 * The walk after a production deploy: other leagues opened on the live site as a visitor opens
 * them, from the league's first page to every page a member reaches. The published league reads
 * its own files; any other league reads the game through the forwarder, whose failures the
 * release's tour leaves out of its gate and this walk counts. Run by
 * `.github/workflows/site-walk.yml` after each deploy and once a day; its log is public, so no
 * title or line names a member or a league. The member of each league is read once, before any
 * page, by `siteWalk.setup.ts`.
 */

const baseURL = process.env.LIVE_BASE_URL;

/** Between two visits: two at most in the zone's 10 seconds of 50 reads, each reading about 20. */
const PAUSE_MS = 4_000;

/** Every page of the release's tour that belongs to a league, and the league's own two. */
const WALK_PAGES = [
  ...PAGES.filter(({ name }) => !["fixtures", "contribute"].includes(name)),
  { name: "xray", address: (member: Publication) => xrayAddress(member.leagueId) },
  { name: "players", address: (member: Publication) => playersAddress(member.leagueId) },
];

const test = base.extend<{ league: Walked; member: Publication | null; failure: string | null }>({
  league: [walkedLeagues(undefined)[0]!, { option: true }],
  member: async ({ league }, provide) => {
    await provide(readPicks().get(league.label)?.member ?? null);
  },
  failure: async ({ league }, provide) => {
    await provide(readPicks().get(league.label)?.failure ?? "the walk read no member for it");
  },
});

test.skip(!baseURL, "The walk reads the live site LIVE_BASE_URL names.");

test("a visit sends no beacon, even as its page closes", async ({ page }) => {
  // A page that closes fires pagehide and visibilitychange, and the site answers both with
  // sendBeacon, which no route sees at that moment: a loopback page shows whether one leaves.
  const received: string[] = [];
  const server = createServer((request, response) => {
    received.push(`${request.method} ${request.url}`);
    response.setHeader("Content-Type", "text/html");
    response.end(`<!doctype html><main>Local page</main><script>
      const tell = (what) => navigator.sendBeacon("/api/v1/usage/events", what);
      addEventListener("pagehide", () => tell("pagehide"));
      document.addEventListener("visibilitychange", () => tell(document.visibilityState));
      tell("open");
    </script>`);
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("No local beacon listener");
    const local = { leagueId: 1, entryId: 2, leagueName: null, managerName: null, teamName: null };
    const result = await visit(
      page,
      { ...local, weekOpen: false },
      "en",
      "beacon",
      `http://127.0.0.1:${address.port}/`,
    );
    await page.close();
    await new Promise((resolve) => setTimeout(resolve, 1_500));
    expect(received.filter((line) => line.startsWith("POST"))).toEqual([]);
    expect(result.writes).toEqual([]);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});
test.beforeEach(async () => new Promise((resolve) => setTimeout(resolve, PAUSE_MS)));

for (const league of walkedLeagues(process.env.SITE_WALK_LEAGUES)) {
  test.describe(league.label, () => {
    test.use({ league });

    test("the walk reads a member of the league", async ({ member, failure }) => {
      expect(member, `${league.label}: ${failure}`).not.toBeNull();
    });

    test("the league's first page lists its members", async ({ page, member }, testInfo) => {
      test.skip(member === null, "No member was read for this league.");
      const result = await visit(
        page,
        member!,
        testInfo.project.metadata.language as Language,
        "first page",
        leagueAddress(member!.leagueId),
        { gateForwarder: true, memberStep: true, weekFromPage: true },
      );
      await page.close();
      assertVisitHealthy(result, "first page: page health");
    });

    for (const target of WALK_PAGES)
      test(`${target.name}: the page has content without service writes`, async ({
        page,
        member,
      }, testInfo) => {
        test.skip(member === null, "No member was read for this league.");
        const result = await visit(
          page,
          member!,
          testInfo.project.metadata.language as Language,
          target.name,
          target.address(member!),
          { gateForwarder: true, weekFromPage: true },
        );
        await page.close();
        assertVisitHealthy(result, `${target.name}: page health`);
      });
  });
}

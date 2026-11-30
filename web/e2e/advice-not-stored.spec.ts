import { expect, test, type Page, type Request } from "@playwright/test";

import { COMPUTE_COPY } from "../src/features/league/advice/computeCopy";
import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { adviceNotStored, installLeagueMocks } from "./leagueMocks";

// A member page with a compute service reads the plan the service stored for its selection
// as soon as the selection is open. Nothing stored is the service's 204, which the browser
// does not log as a failed load. The page reads its empty body to the end, so the browser
// records the read as finished and not as a request cancelled unread. A service released
// before that answer said 404 NOT_COMPUTED, and the page reads it the same way: no plan yet,
// Compute offered, nothing asked of the service.
const API = process.env.VITE_ADVICE_API_ORIGIN?.replace(/\/$/, "");
const ENTRY = 35249001;
const COPY = MESSAGES.en.leagueMembers;

/**
 * The read for the selection the test opens last: five weeks under a Top 100 weight of 20.
 * A read for an earlier selection may be ended by the next change, as it should be.
 */
function isLastRead(request: Request) {
  const url = new URL(request.url());
  return (
    request.method() === "GET" &&
    url.pathname.endsWith("/advice") &&
    url.searchParams.get("top100_weight") === "20"
  );
}

async function installService(page: Page, nothingStored: 204 | 404) {
  const squad = mockEntrySquadEnvelopes[ENTRY]!.payload;
  const posts: string[] = [];
  await page.route(`${API}/api/v1/**`, (route) => {
    const request = route.request();
    const headers = {
      "access-control-allow-origin": new URL(page.url()).origin,
      "access-control-allow-methods": "GET, POST, OPTIONS",
      "access-control-allow-headers": "content-type, idempotency-key",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (request.method() === "POST") posts.push(request.url());
    const { pathname } = new URL(request.url());
    if (pathname.endsWith("/capabilities"))
      return route.fulfill({
        headers,
        json: {
          contract_version: "league_capabilities_v1",
          league_id: squad.league_id,
          season: squad.season,
          gameweek: squad.gameweek,
          capture_snapshot_id: squad.source_snapshot_id,
          strategies: { "saf-puan": { windows: [1, 3, 5], requires_rival: false } },
          top100: { available: true, weights: [0, 20] },
          managers_word: { available: false },
        },
      });
    if (request.method() === "GET" && pathname.endsWith("/advice"))
      return nothingStored === 204
        ? adviceNotStored(route, headers)
        : route.fulfill({ status: 404, headers, json: { error: { code: "NOT_COMPUTED" } } });
    return route.abort("connectionrefused");
  });
  return posts;
}

for (const nothingStored of [204, 404] as const) {
  test(`a selection the service has not stored (${nothingStored}) is offered to compute`, async ({
    page,
  }) => {
    test.skip(!API, "The build has no VITE_ADVICE_API_ORIGIN; only a compute service is read.");
    await installLeagueMocks(page);
    await page.addInitScript(() => localStorage.setItem("squadopt.language", "en"));
    const posts = await installService(page, nothingStored);
    const failedLoads: string[] = [];
    page.on("console", (message) => {
      if (message.type() === "error") failedLoads.push(message.location().url);
    });
    // How the browser records each request: finished, or failed with its reason.
    const outcomes = new Map<Request, string>();
    page.on("requestfinished", (request) => outcomes.set(request, "finished"));
    page.on("requestfailed", (request) =>
      outcomes.set(request, `failed ${request.failure()?.errorText}`),
    );
    await page.goto(`/league/352490/members/${ENTRY}?window=3`);
    const settings = page.getByRole("region", { name: COPY.planTitle });
    // Five weeks under a Top 100 weight is a selection nobody published, so the page asks the
    // service whether it has stored one.
    const read = page.waitForResponse((response) => isLastRead(response.request()));
    await settings.getByRole("radio", { name: /^5 / }).click();
    await settings.getByRole("radio", { name: "20", exact: true }).click();
    const answer = await read;
    expect(answer.status()).toBe(nothingStored);
    // Chromium records a fetch whose body is never read as cancelled (net::ERR_ABORTED).
    await expect.poll(() => outcomes.get(answer.request())).toBe("finished");

    const dock = page.locator("[data-compute-dock]");
    await expect(dock.getByRole("button", { name: COPY.computeButton, exact: true })).toBeEnabled();
    await expect(
      page.getByRole("note").filter({ hasText: COMPUTE_COPY.en.notPrecomputed }),
    ).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(posts).toEqual([]);
    if (nothingStored === 204)
      expect(failedLoads.filter((url) => url.includes("/advice?"))).toEqual([]);
  });
}

import type { Page } from "@playwright/test";

const MARKED = { "x-squadopt-fpl": "1", "content-type": "application/json; charset=utf-8" };

/** A chip a team has played, as its season names it. */
export interface PlayedChip {
  name: string;
  event: number;
}

/**
 * Both season routes of the forwarder, answered from the chips each team has played: the one
 * for a single entry and the one that answers for several in one request.
 */
export async function routeSeasons(
  page: Page,
  played: (entry: number) => PlayedChip[] | Promise<PlayedChip[]>,
) {
  const season = async (entry: number) => ({
    contract_version: "fpl_entry_season_v1",
    entry_id: entry,
    source_time: "2026-08-24T08:00:00Z",
    weeks: [],
    chips: await played(entry),
  });
  await page.route(/\/api\/v1\/fpl\/entry\/\d+\/season$/, async (route) =>
    route.fulfill({
      headers: MARKED,
      json: await season(Number(/entry\/(\d+)\/season/.exec(route.request().url())![1])),
    }),
  );
  await page.route(/\/api\/v1\/fpl\/seasons\?/, async (route) => {
    const entries = new URL(route.request().url()).searchParams.get("entries")!.split(",");
    const rows = entries.map(Number).map(async (entry) => ({
      entry,
      status: "ok",
      copy: "hit",
      season: await season(entry),
    }));
    await route.fulfill({
      headers: MARKED,
      json: {
        contract_version: "fpl_entry_seasons_v1",
        source_time: "2026-08-24T08:00:00Z",
        seasons: await Promise.all(rows),
      },
    });
  });
}

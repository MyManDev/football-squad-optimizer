import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { mockEntrySquadEnvelopes } from "../src/fixtures/league";
import { installLeagueMocks, openCalendar } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * FPL's newest word on each player (the forwarder's `fpl_players_v1`) on the week page: a mark
 * on a flagged player's plate, the word on the bench, and the status, the price now and the sale
 * price in the player's details, never a chance as a number.
 */

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!;
const STARTER = SQUAD.payload.starting_xi[1]!;
const BENCHED = SQUAD.payload.bench[1]!;
const MARKED = {
  "x-squadopt-fpl": "1",
  "x-squadopt-fpl-cache": "miss",
  "content-type": "application/json; charset=utf-8",
};

/** Every player of the squad fit at his published price, but two. */
function players() {
  const rows = [...SQUAD.payload.starting_xi, ...SQUAD.payload.bench].map((row, index) => ({
    id: index + 1,
    code: row.player_id,
    status: "a",
    chance_of_playing_next_round: null as number | null,
    news: "",
    news_added: null as string | null,
    now_cost: row.price_tenths ?? 50,
    cost_change_event: 0,
  }));
  const starter = rows.find((row) => row.code === STARTER.player_id)!;
  Object.assign(starter, {
    status: "d",
    chance_of_playing_next_round: 75,
    news: "Knock - 75% chance of playing",
    news_added: "2026-12-17T15:30:05.764040Z",
    now_cost: starter.now_cost + 1,
    cost_change_event: 1,
  });
  Object.assign(
    rows.find((row) => row.code === BENCHED.player_id)!,
    {
      status: "i",
      chance_of_playing_next_round: 0,
      news: "Calf injury - Expected back 26 Dec",
      news_added: "2026-12-17T22:00:06.258956Z",
    },
  );
  return { contract_version: "fpl_players_v1", source_time: "2026-12-18T12:00:00Z", players: rows };
}

/** The member's week page with the forwarder answering `answer` for the players route. */
async function open(page: Page, width: number, height: number, answer: unknown = players()) {
  await page.setViewportSize({ width, height });
  await installLeagueMocks(page);
  await page.route(`**/data/league/entries/${ENTRY}.json`, (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(SQUAD) }),
  );
  await page.route("**/data/fixtures.json", (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(openCalendar()) }),
  );
  const asked: string[] = [];
  await page.route("**/api/v1/fpl/players", (route) => {
    asked.push(new URL(route.request().url()).pathname);
    return answer === null
      ? route.fulfill({ status: 404, headers: MARKED, body: '{"error":"not_found"}' })
      : route.fulfill({ headers: MARKED, body: JSON.stringify(answer) });
  });
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
  await page.goto(`/league/352490/members/${ENTRY}`);
  await expect(page.locator("#kadro [data-plate]").first()).toBeVisible();
  return asked;
}

const plateMark = (page: Page) => page.locator('#kadro [data-mark="pitch"] [data-player-flag]');

for (const [width, height] of [
  [390, 844],
  [1280, 900],
] as const) {
  test(`a flagged player's plate carries the mark and the bench says the word at ${width}px`, async ({
    page,
  }) => {
    const asked = await open(page, width, height);
    await expect(plateMark(page)).toHaveCount(1);
    await expect(plateMark(page)).toHaveAttribute("aria-label", "Şüpheli: Darbe");
    await expect(plateMark(page)).toHaveAttribute("data-level", "doubt");
    const bench = page.locator('#kadro [data-mark="bench"] [data-player-flag]');
    await expect(bench).toHaveCount(1);
    await expect(bench).toHaveText("Sakat: Baldır sakatlığı");
    await expect(bench).toHaveAttribute("data-level", "out");
    // The word is what shows; the reason is read out, not drawn: the pill is one short word
    // wide, and the reason is the visually hidden part.
    await expect(bench).toBeVisible();
    await expect(bench.locator(".visually-hidden")).toHaveText(": Baldır sakatlığı");
    expect((await bench.boundingBox())!.width).toBeLessThan(80);
    // The mark sits on its plate's corner, inside the pitch, and nothing crosses the screen.
    const mark = (await plateMark(page).boundingBox())!;
    const pitch = (await page.locator('#kadro [data-mark="pitch"]').boundingBox())!;
    expect(mark.x).toBeGreaterThanOrEqual(pitch.x);
    expect(mark.y).toBeGreaterThanOrEqual(pitch.y);
    expect(mark.x + mark.width).toBeLessThanOrEqual(pitch.x + pitch.width);
    await expectNoSidewaysOverflow(page);
    expect(asked).toEqual(["/api/v1/fpl/players"]);
  });
}

test("the details say the status in words, the price now and its move, never a percentage", async ({
  page,
}) => {
  await open(page, 390, 844);
  await page
    .getByRole("button", { name: `${STARTER.name}: Oyuncu ayrıntıları`, exact: true })
    .click();
  const dialog = page.getByRole("dialog", { name: STARTER.name });
  await expect(dialog.getByRole("heading", { name: "Durum" })).toBeVisible();
  await expect(dialog.getByText("Darbe. Büyük ihtimalle oynar.")).toBeVisible();
  await expect(dialog.locator("[data-player-price]")).toContainText("▲ 0,1 bu hafta");
  await expect(dialog).not.toContainText("%");
  const scan = await new AxeBuilder({ page }).include("#kadro").analyze();
  expect(scan.violations.map((violation) => violation.id)).toEqual([]);
  await dialog.getByRole("button", { name: "Kapat", exact: true }).click();
  await expect(dialog).toHaveCount(0);
});

test("a forwarder with nothing to say leaves the page as published", async ({ page }) => {
  const asked = await open(page, 1280, 900, null);
  await expect(page.locator("#kadro [data-plate]")).not.toHaveCount(0);
  await expect(page.locator("#kadro [data-player-flag]")).toHaveCount(0);
  expect(asked).toEqual(["/api/v1/fpl/players"]);
});

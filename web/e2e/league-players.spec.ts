import { expect, test, type Page } from "@playwright/test";

import { PLAYERS_COPY } from "../src/features/league/players/playersCopy";
import { XRAY_COPY } from "../src/features/league/xray/xrayCopy";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { XRAY_LATEST, xrayRankedTable } from "../src/testSupport/xrayLeague";
import { atRest } from "./atRest";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";
import { blocking, serveXrayLeague } from "./xrayLeague";

/**
 * Oyuncular over the synthetic league Lig Röntgeni's test reads: every player of the capture's
 * table with the league's count of him beside his figures. The page is opened from the sidebar
 * and read on a desktop, on a tablet and on two phones, in Turkish by day and in English by
 * night: axe finds nothing, nothing scrolls sideways, every heading fits its column and stays
 * over a long list, whose first player a new order brings back, and on a phone every control
 * takes a thumb.
 */

const copy = PLAYERS_COPY.tr;
const shared = XRAY_COPY.tr;
const shell = MESSAGES.tr;
const LEAGUE = mockLeagueMembersEnvelope.payload.league_id;
const ADDRESS = `/league/${LEAGUE}/players`;
const PLAYERS = xrayRankedTable().players.length;

/** FPL's newest word: Işık Demir (element 16) is injured, and Player 17 a doubt. */
const NEWEST = {
  contract_version: "fpl_players_v1" as const,
  source_time: "2026-08-25T11:00:00Z",
  players: [
    { element: 16, status: "i" as const, chance: 0, news: "Knee injury - Unknown return date" },
    { element: 17, status: "d" as const, chance: 75, news: "Knock - 75% chance of playing" },
  ].map(({ element, status, chance, news }) => ({
    id: element,
    code: 9000 + element,
    status,
    chance_of_playing_next_round: chance,
    news,
    news_added: "2026-08-25T09:00:00Z",
    now_cost: 130 - element,
    cost_change_event: 0,
  })),
};

/** The headings whose words do not fit between the edges of their column. */
function outOfColumn(page: Page) {
  return page.locator('[data-zone="players-table"] thead th').evaluateAll((headings) =>
    headings.flatMap((heading) => {
      const column = heading.getBoundingClientRect();
      const words = document.createRange();
      words.selectNodeContents(heading.querySelector("button > span") ?? heading);
      const { left, right } = words.getBoundingClientRect();
      return left < column.left || right > column.right ? [heading.textContent] : [];
    }),
  );
}

test("the sidebar opens the page on every player, the most expected points first", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const asked = await serveXrayLeague(page, { table: xrayRankedTable(), players: NEWEST });
  await page.goto(`/league/${LEAGUE}/members`);
  const menu = page.getByRole("navigation");
  const link = menu.getByRole("link", { name: shell.shell.players, exact: true });
  await link.click();
  await expect(page).toHaveURL(new RegExp(`${ADDRESS}$`));
  await expect(link).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { level: 1, name: copy.title })).toBeVisible();

  const list = page.locator('[data-zone="players-table"]');
  const rows = list.locator("tbody tr");
  await expect(rows).toHaveCount(PLAYERS);
  await expect(rows.first()).toContainText("Quill");
  await expect(rows.last()).toContainText("Player 1");
  // Player 1 is in all ten squads; Player 17 in none, and listed all the same.
  await expect(rows.last()).toContainText(shared.teamsOf(10, 10));
  const row = (name: string) =>
    rows.filter({ has: page.getByRole("rowheader", { name: new RegExp(`^${name}\\b`) }) });
  await expect(row("Player 17")).toContainText(shared.teamsOf(0, 10));
  await expect(row("Player 17")).toContainText("Şüpheli");
  await expect(row("Demir")).toContainText("Sakat");

  // The squads of the last locked gameweek, the ten members in one request; not the week
  // before's, and no points.
  expect(asked.filter((path) => path.startsWith("/squads"))).toHaveLength(1);
  expect(asked.filter((path) => path.startsWith(`/squads?gw=${XRAY_LATEST}&`))).toHaveLength(1);
  expect(asked.filter((path) => path.startsWith("/live/"))).toEqual([]);

  // A heading orders the list by its figure, and pressed again turns it round.
  const price = list.getByRole("button", { name: shared.price });
  await price.click();
  await expect(rows.first()).toContainText("Player 1");
  await price.click();
  await expect(rows.first()).toContainText("Quill");
  await expect(list.getByRole("columnheader", { name: shared.price })).toHaveAttribute(
    "aria-sort",
    "ascending",
  );

  // A player is found by name, whatever the case or the accents, and opens on his holders
  // from anywhere on his row, its two edges as well.
  await page.getByRole("searchbox", { name: shared.search }).fill("ISIK");
  await expect(rows).toHaveCount(1);
  const holders = list.getByRole("heading", { name: shared.holders });
  const line = (await rows.first().boundingBox())!;
  for (const [across, open] of [
    [3, true],
    [line.width - 3, false],
    [line.width / 2, true],
  ] as const) {
    await page.mouse.click(line.x + across, line.y + line.height / 2);
    await expect(holders).toHaveCount(open ? 1 : 0);
  }
  await expect(list.getByRole("heading", { name: shared.notHolding })).toBeVisible();
  await page.getByRole("searchbox", { name: shared.search }).fill("nobody");
  await expect(list).toContainText(copy.noMatch);
});

for (const [palette, colorScheme, language] of [
  ["day", "light", "tr"],
  ["night", "dark", "en"],
] as const) {
  const shared = XRAY_COPY[language];
  const week = MESSAGES[language].common.gameweekShort;
  for (const width of [1280, 768, 600, 390, 320]) {
    test(`at ${width} px the list fits its screen (${palette}, ${language})`, async ({ page }) => {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height: 844 });
      await serveXrayLeague(page, { table: xrayRankedTable(), players: NEWEST, language });
      await page.goto(ADDRESS);
      const list = page.locator('[data-zone="players-table"]');
      const rows = list.locator("tbody tr");
      await expect(rows).toHaveCount(PLAYERS);
      await expect(rows.last()).toContainText(shared.teamsOf(10, 10));

      // The figures a screen has no room for stand under the row it opens.
      const held = list.getByRole("rowheader", { name: /^Demir\b/ });
      await held.getByRole("button").click();
      await expect(list.getByRole("heading", { name: shared.holders })).toBeVisible();
      const folded = width < 600 ? 3 : width < 1180 ? 1 : 0;
      await expect(list.getByRole("term")).toHaveCount(folded);
      await expect(list.getByRole("columnheader")).toHaveCount(width < 600 ? 4 : 7 - folded);
      await expectNoSidewaysOverflow(page);
      expect(await outOfColumn(page)).toEqual([]);
      expect(await blocking(page)).toEqual([]);

      // On a phone every control of the page takes a thumb.
      if (width < 600) {
        for (const control of [
          page.getByRole("searchbox", { name: shared.search }),
          list.getByRole("button", { name: new RegExp(`^${shared.expected}`) }),
          held.getByRole("button"),
          ...(await page.locator("main fieldset label").all()),
        ]) {
          const box = (await control.boundingBox())!;
          expect(box.height, await control.textContent()).toBeGreaterThanOrEqual(44);
        }
      }

      // The headings stay in view over the last row, under the phone's bar where there is one.
      const bar = width < 600 ? 56 : 0;
      await rows.last().scrollIntoViewIfNeeded();
      await atRest(page);
      const heading = (await list.getByRole("columnheader").first().boundingBox())!;
      expect(heading.y).toBeGreaterThanOrEqual(bar);
      expect(heading.y).toBeLessThan(120);
      await expect(
        list.getByRole("columnheader", { name: `${shared.expected} ${week(XRAY_LATEST + 1)}` }),
      ).toBeInViewport();

      // Stepping back with the keyboard, a row behind them comes out from under them.
      await page.setViewportSize({ width, height: 480 });
      const openers = list.getByRole("rowheader").getByRole("button");
      await openers.nth(4).evaluate((button) => {
        const over = document.querySelector('[data-zone="players-table"] th')!;
        window.scrollBy(
          0,
          button.getBoundingClientRect().top - over.getBoundingClientRect().bottom,
        );
        (button as HTMLElement).focus({ preventScroll: true });
      });
      await page.keyboard.press("Shift+Tab");
      await atRest(page);
      await expect(openers.nth(3)).toBeFocused();
      const [over, reached] = [
        (await list.getByRole("columnheader").first().boundingBox())!,
        (await openers.nth(3).boundingBox())!,
      ];
      expect(reached.y).toBeGreaterThanOrEqual(over.y + over.height);

      // A heading pressed in the middle of the list, or over half of its first row, shows the
      // new order from its first player.
      const byPrice = list.getByRole("button", { name: new RegExp(`^${shared.price}`) });
      for (const gone of [400, 30]) {
        await list.evaluate(
          (section, to) => window.scrollBy(0, section.getBoundingClientRect().top - to),
          bar - gone,
        );
        await byPrice.click();
        await atRest(page);
        const [pressed, first] = [
          (await byPrice.boundingBox())!,
          (await rows.first().boundingBox())!,
        ];
        expect(first.y).toBeGreaterThanOrEqual(pressed.y + pressed.height - 8);
        await expect(rows.first()).toBeInViewport({ ratio: 1 });
      }
    });
  }
}

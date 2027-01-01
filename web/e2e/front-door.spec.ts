import { expect, test, type Page } from "@playwright/test";

import {
  FRONT_DOOR_COPY,
  GAMES_NAME,
  OPTIMIZER_NAME,
} from "../src/features/frontDoor/frontDoorCopy";
import { GAMES_COPY } from "../src/features/games/gamesCopy";
import { MESSAGES, type Language } from "../src/i18n/messages";
import { atRest } from "./atRest";
import { axeViolations } from "./axeViolations";
import { NO_LEAGUE } from "./leagueState";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * The site's first page as a first visitor meets it: two doors, the optimizer and the games.
 * Each door is one link; the optimizer's opens the league number form at its own address,
 * the games' opens the games page, and the brand leads back to the doors from either.
 */
test.use({ storageState: NO_LEAGUE });

/** A visit after the opening cover, in one language. */
async function visit(page: Page, language: Language) {
  await page.addInitScript((value) => {
    sessionStorage.setItem("squadopt.openingShown", "1");
    localStorage.setItem("squadopt.language", value);
  }, language);
}

const optimizerDoor = (page: Page, language: Language) =>
  page.getByRole("link", {
    name: `${FRONT_DOOR_COPY[language].optimizerGo}: ${OPTIMIZER_NAME}`,
    exact: true,
  });
const gamesDoor = (page: Page, language: Language) =>
  page.getByRole("link", {
    name: `${FRONT_DOOR_COPY[language].gamesGo}: ${GAMES_NAME}`,
    exact: true,
  });

for (const language of ["tr", "en"] as const) {
  test(`the first page offers the optimizer and the games in ${language}`, async ({ page }) => {
    const copy = FRONT_DOOR_COPY[language];
    await page.setViewportSize({ width: 390, height: 844 });
    await visit(page, language);
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: copy.title })).toBeAttached();
    const main = page.locator("main");
    await expect(main.getByRole("link")).toHaveCount(2);
    await expect(optimizerDoor(page, language)).toBeVisible();
    await expect(gamesDoor(page, language)).toBeVisible();
    await expect(main.getByText("OPTIMIZER", { exact: true })).toBeVisible();
    await expect(main.getByText("GAMES", { exact: true })).toBeVisible();
    await expect(main.getByText(copy.optimizerLine, { exact: true })).toBeVisible();
    await expect(main.getByText(copy.gamesLine, { exact: true })).toBeVisible();
    // No league form stands on the first page any more.
    await expect(
      page.getByLabel(MESSAGES[language].leagueEntry.label, { exact: true }),
    ).toHaveCount(0);

    await optimizerDoor(page, language).click();
    await expect(page).toHaveURL("/optimizer");
    await expect(
      page.getByRole("heading", { level: 1, name: MESSAGES[language].leagueEntry.title }),
    ).toBeVisible();
    await expect(
      page.getByLabel(MESSAGES[language].leagueEntry.label, { exact: true }),
    ).toBeVisible();

    // The brand leads back to the two doors.
    await page
      .getByRole("banner")
      .getByRole("link", { name: MESSAGES[language].shell.home })
      .click();
    await expect(page).toHaveURL("/");
    await gamesDoor(page, language).click();
    await expect(page).toHaveURL("/games");
    await expect(
      page.getByRole("heading", { level: 1, name: GAMES_COPY[language].title }),
    ).toBeVisible();
  });
}

for (const [width, height] of [
  [320, 568],
  [375, 812],
  [820, 1180],
  [1280, 800],
] as const) {
  test(`the two doors fit at ${width}px, each large enough to tap anywhere`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await visit(page, "tr");
    await page.goto("/");
    await expect(gamesDoor(page, "tr")).toBeVisible();
    // The doors are measured where they stand once they have arrived.
    await atRest(page);
    const optimizer = (await optimizerDoor(page, "tr").boundingBox())!;
    const games = (await gamesDoor(page, "tr").boundingBox())!;
    await expectNoSidewaysOverflow(page);
    // The doors are one size, stacked on a phone and side by side from 760 px.
    expect(Math.abs(optimizer.height - games.height)).toBeLessThanOrEqual(1);
    expect(Math.abs(optimizer.width - games.width)).toBeLessThanOrEqual(1);
    if (width < 760) {
      expect(games.y).toBeGreaterThan(optimizer.y + optimizer.height);
      expect(games.x).toBe(optimizer.x);
    } else {
      expect(games.x).toBeGreaterThan(optimizer.x + optimizer.width);
      expect(games.y).toBe(optimizer.y);
    }
    // The badge between them takes no tap: the door under its edge answers.
    const badge = (await page.getByText(FRONT_DOOR_COPY.tr.pick, { exact: true }).boundingBox())!;
    const under = await page.evaluate(
      ([x, y]) =>
        document.elementFromPoint(x!, y!)?.closest("a")?.getAttribute("data-door") ?? null,
      width < 760
        ? [badge.x + badge.width / 2, badge.y + 6]
        : [badge.x + 6, badge.y + badge.height / 2],
    );
    expect(under).toBe("optimizer");
  });
}

test("the doors are reached with Tab in their order and opened with Enter", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await visit(page, "tr");
  await page.goto("/");
  await optimizerDoor(page, "tr").focus();
  await expect(optimizerDoor(page, "tr")).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Tab");
  await expect(gamesDoor(page, "tr")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/games");
});

for (const scheme of ["light", "dark"] as const) {
  test(`the first page has nothing for axe to report by ${scheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width: 390, height: 844 });
    await visit(page, "tr");
    await page.goto("/");
    await expect(gamesDoor(page, "tr")).toBeVisible();
    // Every motion on the page ends on its own, so the page comes to rest.
    await atRest(page);
    expect(
      (await axeViolations(page)).map(
        (violation) => `${violation.id}: ${violation.nodes[0]?.html.slice(0, 120)}`,
      ),
    ).toEqual([]);
  });
}

test("the doors wait under the opening cover and arrive as it lifts", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.locator("[data-opening-mark]")).toBeAttached();
  const waiting = () =>
    page.locator("[data-door='games']").evaluate((door) =>
      door
        .getAnimations({ subtree: true })
        .map((motion) => motion.playState)
        .every((state) => state === "paused"),
    );
  expect(await waiting()).toBe(true);
  await expect(page.locator("[data-opening-mark]")).toHaveCount(0, { timeout: 10_000 });
  await atRest(page);
});

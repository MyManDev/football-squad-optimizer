import { expect, test, type Page } from "@playwright/test";

import { PLAYERS_COPY } from "../src/features/league/players/playersCopy";
import { XRAY_COPY } from "../src/features/league/xray/xrayCopy";
import { MESSAGES, type Language } from "../src/i18n/messages";
import { installReplay, readReplay, scenario, type ReplaySet } from "./replay";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * Every page of the member's menu in real leagues of each kind (the published league, a
 * classic one the site does not publish whose member's captain sat out the week before, a
 * head-to-head one and one with a single member), on a phone and on a desktop, in Turkish and
 * in English. The leagues are a replay set recorded from the live site with every name and
 * number made up (`replay.ts`), so each page reads whole documents of the real game.
 *
 * Each page opens from its own link in the sidebar, as a visitor opens it, and holds: a
 * heading, no script error, no failure message of the site's own (any text in the copy that
 * says a read failed or a page cannot open), and nothing crossing the screen's edge. The walk
 * reads nothing the set does not hold. The specs of each page test what it says; this one is
 * the net under all of them, for the page that breaks where nobody looked.
 */

const SET: ReplaySet = readReplay("2026-12-21");

/** The site's own failure texts in one language: the static ones every page's copy holds. */
function failureTexts(language: Language): string[] {
  const failure =
    /could not|cannot be|can't be|unreadable|okunamad|okunamıyor|açılamıyor|açılamadı|hesaplanamıyor|hesaplanamadı/i;
  const found = new Set<string>();
  const walk = (value: unknown) => {
    if (typeof value === "string") {
      if (failure.test(value)) found.add(value);
    } else if (value !== null && typeof value === "object") {
      for (const inner of Object.values(value)) walk(inner);
    }
  };
  walk(MESSAGES[language]);
  walk(XRAY_COPY[language]);
  walk(PLAYERS_COPY[language]);
  return [...found];
}

/**
 * Waits until every animation that ends has ended. The replay is of a week being played, so
 * the live mark's pulse runs for as long as the page is open; only finite motion is awaited.
 */
async function settled(page: Page) {
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every(
        (motion) =>
          motion.playState !== "running" || motion.effect?.getTiming().iterations === Infinity,
      ),
  );
}

/** Text to match as it is inside a regular expression. */
const plain = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * How long a page may take to land: its code and documents come first, and on a busy machine
 * that passes the usual five seconds. What the page shows once landed is checked as before.
 */
const LANDING = { timeout: 20_000 };

/** The league number, then who the visitor is: the member the recording walk said it was. */
async function enter(page: Page, name: string, language: Language) {
  const words = MESSAGES[language];
  const league = scenario(SET, name);
  await page.goto("/optimizer");
  await page.getByLabel(words.leagueEntry.label, { exact: true }).fill(String(league.league));
  await page.getByRole("button", { name: words.leagueEntry.submit, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: words.memberPicker.title })).toBeVisible(
    LANDING,
  );
  // The button's name is the manager's name, then the team's, with a comma between them.
  const manager = plain(league.manager ?? words.leagueMembers.unknownMember);
  const team = plain(league.team ?? words.leagueMembers.unknownTeam);
  await page.getByRole("button", { name: new RegExp(`^${manager}\\s*,\\s*${team}$`) }).click();
  await expect(page).toHaveURL(
    new RegExp(`/league/${league.league}/members/${league.member}$`),
    LANDING,
  );
}

const SCREENS = {
  phone: { width: 390, height: 844 },
  desktop: { width: 1280, height: 900 },
} as const;

for (const name of ["published", "benched-captain", "head-to-head", "single-member"]) {
  for (const screen of ["phone", "desktop"] as const) {
    for (const language of ["tr", "en"] as const) {
      test(`every page of the menu opens whole in the ${name} league on a ${screen} in ${language}`, async ({
        page,
      }) => {
        test.setTimeout(300_000);
        const words = MESSAGES[language];
        const failures = failureTexts(language);
        const scriptErrors: string[] = [];
        page.on("pageerror", (error) => scriptErrors.push(String(error)));
        await page.setViewportSize(SCREENS[screen]);
        const { missed } = await installReplay(page, SET, { language });
        await enter(page, name, language);
        await expect(page.locator("main h1").first()).toBeVisible(LANDING);

        const menu = page.getByRole("button", { name: words.shell.openMenu, exact: true });
        const openMenu = async () => {
          if (await menu.isVisible()) await menu.click();
        };
        await openMenu();
        const names = await page.locator("#sidebar nav a").allInnerTexts();
        expect(names.length).toBeGreaterThan(5);
        if (screen === "phone") await page.keyboard.press("Escape");

        for (const link of names) {
          await openMenu();
          const anchor = page
            .locator("#sidebar nav")
            .getByRole("link", { name: link, exact: true });
          const target = (await anchor.getAttribute("href"))!.split("?")[0]!;
          await anchor.click();
          await expect(page, `the ${link} link opens its page`).toHaveURL(
            (url) => url.pathname === target,
            LANDING,
          );
          // The address changes at once, but the router lands the page in a transition that
          // can wait for its code and reads, and only then closes what stood over the old one
          // (the phone's menu among them). The menu marks the page open once it has landed.
          await expect(
            page.locator('#sidebar nav a[aria-current="page"]'),
            `the menu marks ${link} as the page open`,
          ).toHaveAttribute("href", new RegExp(`^${plain(target)}(\\?.*)?$`), LANDING);
          await expect(page.locator("main h1").first(), `${link} has a heading`).toBeVisible(
            LANDING,
          );
          await settled(page);
          const text = await page.locator("main").innerText();
          const shown = failures.filter((failure) => text.includes(failure));
          expect(shown, `${link} shows no failure message`).toEqual([]);
          await expectNoSidewaysOverflow(page, `nothing on ${link} crosses the screen's edge`);
        }
        expect(scriptErrors, "no script error on any page").toEqual([]);
        expect(missed, "every read is one the replay set holds; record it again if not").toEqual(
          [],
        );
      });
    }
  }
}

test("a member whose captain sat out the week before can be set beside a rival", async ({
  page,
}) => {
  const { missed } = await installReplay(page, SET);
  await enter(page, "benched-captain", "tr");
  const own = new URL(page.url()).pathname;
  await page.goto(`${own}/duel`);
  // The held eleven is the one the member named, captain included, so the duel has its sides.
  const pick = page.getByLabel(MESSAGES.tr.leagueMembers.duelPick, { exact: true });
  await expect(pick).toBeVisible(LANDING);
  expect(await pick.locator("option:not([disabled])").count()).toBeGreaterThan(0);
  await expect(page.getByText(MESSAGES.tr.leagueMembers.toolEmpty, { exact: true })).toHaveCount(0);
  expect(missed).toEqual([]);
});

test("a league whose head-to-head table has no row yet says its list is empty", async ({
  page,
}) => {
  const { missed } = await installReplay(page, SET);
  const league = scenario(SET, "empty-head-to-head");
  await page.goto("/optimizer");
  await page.getByLabel(MESSAGES.tr.leagueEntry.label, { exact: true }).fill(String(league.league));
  await page.getByRole("button", { name: MESSAGES.tr.leagueEntry.submit, exact: true }).click();
  await expect(page.getByText(MESSAGES.tr.memberPicker.empty, { exact: true })).toBeVisible(
    LANDING,
  );
  expect(missed).toEqual([]);
});

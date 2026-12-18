import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { atRest } from "./atRest";
import { EXAMPLE_CLAIM } from "./identity";
import { installLeagueMocks } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";
import type { LeagueMembers, LeagueViewEnvelope } from "../src/features/league/types";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { shippedTrees } from "../src/testSupport/shippedTrees";

test.beforeEach(async ({ page }) => {
  await installLeagueMocks(page);
});

for (const language of ["tr", "en"] as const) {
  test(`approved plan names at 360 pixels (${language})`, async ({ page }, testInfo) => {
    const { leagueMembers: copy, decision } = MESSAGES[language];
    await page.setViewportSize({ width: 360, height: 800 });
    await page.addInitScript((value) => localStorage.setItem("squadopt.language", value), language);
    await page.goto("/league/352490/members/35249001");
    const settings = page.getByRole("region", { name: copy.planTitle });
    // The plan is the most points, named beside the heading; its length is the one choice.
    const plan = copy.planNow(`${copy.strategies["saf-puan"].name} · ${decision.week(1)}`);
    await expect(settings.getByText(plan, { exact: true })).toBeVisible();
    await expect(settings.getByRole("group", { name: copy.windowLegend })).toBeVisible();
    await expectNoSidewaysOverflow(page);
    await settings.screenshot({ path: testInfo.outputPath(`approved-names-${language}-360.png`) });
  });
}

test("member list links to point-labelled advice and preserves its URL state", async ({ page }) => {
  await page.goto("/league/352490/members");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    mockLeagueMembersEnvelope.payload.league_name,
  );
  await expect(page.getByText("SquadOpt · sistem takımı")).toHaveCount(0);

  await page.getByRole("link", { name: "Deniz Aral" }).click();
  await expect(page).toHaveURL(/\/league\/352490\/members\/35249001$/);
  await expect(page.getByRole("list", { name: "Pozisyona göre ilk on bir" })).toBeVisible();

  // Most Points is published at three and five weeks; the page lists no assumptions.
  await expect(page.getByRole("radio", { name: /3 hafta/ })).toBeEnabled();
  await page.getByRole("radio", { name: /3 hafta/ }).click();
  await expect(page).toHaveURL(/window=3/);
  await expect(page.getByRole("region", { name: "3 haftalık pencere" })).toBeVisible();
  await expect(page.getByText(/Bu pencerenin varsaydıkları/)).toHaveCount(0);
  // The week's hit is a fact beside the gain.
  await expect(page.getByText("0 ceza puanı")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Kaydedilen puan farkı" })).toHaveCount(0);
  await expect(page.locator('[aria-labelledby="entry-advice-title"]')).not.toContainText("%");

  await page.reload();
  await expect(page.getByRole("radio", { name: /3 hafta/ })).toBeChecked();
  await expect(page).toHaveURL(/window=3/);
  await expect(page.getByRole("region", { name: "3 haftalık pencere" })).toBeVisible();
});

test("member navigation is keyboard operable with reduced motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/league/352490/members");

  const memberLink = page.getByRole("link", { name: "Deniz Aral" });
  await memberLink.focus();
  await expect(memberLink).toBeFocused();
  await expect(memberLink).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/league\/352490\/members\/35249001$/);

  // A window is offered once the member's index lists it.
  const threeWeeks = page.getByRole("radio", { name: /3 hafta/ });
  await expect(threeWeeks).toBeEnabled();
  await threeWeeks.focus();
  await page.keyboard.press("Space");
  await expect(threeWeeks).toBeChecked();
  await expect(page).toHaveURL(/window=3/);

  const motion = await page.locator("main").evaluate((main) => {
    const probe = document.createElement("div");
    probe.style.animationDuration = "10s";
    probe.style.transitionDuration = "10s";
    main.append(probe);
    const style = getComputedStyle(probe);
    return { animation: style.animationDuration, transition: style.transitionDuration };
  });
  expect(motion).toEqual({ animation: "0s", transition: "0s" });
});

// At 320 px, the narrowest phone, a name wraps only between its words and the viewer's mark ends
// the line their name ends on. On the site on 30 Nov 2026 the mark stood on a line of its own
// from 320 to 340 px, and an eleven-letter team name broke after its ninth letter at 320 px.

/** The team name that broke on the site: one word of eleven letters, 98 px in the table's type. */
const ELEVEN_LETTERS = "Kepazesaray";
/** One word wider than a phone's whole team column: the only kind of word that may break. */
const ONE_WORD = "Muvaffakiyetsizleştiricileştiriveremeyebileceklerimizdenmişsinizcesine";
/** Letters to cut a word of any width from. */
const LETTERS = "Abcdefghijklmnoprstuvyzabcdefghijklmnoprstuvyz";
/**
 * A manager name the shape of the published league's longest on 30 Nov 2026, three words of
 * seven, five and seven letters, which wraps at 320 px. It is written here rather than read from
 * the published tree, so a member who joins or renames cannot change what this test expects.
 */
const LONG_MANAGER = "Örnekçi Adsız Soyadlı";

/** Waits for the page's own faces, so what is measured is what a visitor sees. */
async function inPageFaces(page: Page) {
  await page.evaluate(async () => {
    await Promise.allSettled([...document.fonts].map((face) => face.load()));
    await document.fonts.ready;
  });
}

/**
 * The example league, its viewer wearing a long manager name over the team name that broke, and
 * the next two members the published longest team name and the word no column holds.
 */
function narrowestNames() {
  const published = (
    JSON.parse(
      readFileSync(join(shippedTrees()[0]!.root, "members.json"), "utf-8"),
    ) as LeagueViewEnvelope<LeagueMembers>
  ).payload.members.filter((member) => member.member_kind === "human");
  const longest = (names: (string | null)[]) =>
    names.reduce<string>(
      (found, name) => (name !== null && name.length > found.length ? name : found),
      "",
    );
  const league = structuredClone(mockLeagueMembersEnvelope);
  const humans = league.payload.members.filter((member) => member.member_kind === "human");
  const viewer = humans.find((member) => member.entry_id === EXAMPLE_CLAIM.entryId)!;
  const [next, after] = humans.filter((member) => member !== viewer);
  viewer.manager_name = LONG_MANAGER;
  viewer.team_name = ELEVEN_LETTERS;
  next!.team_name = longest(published.map((member) => member.team_name));
  after!.team_name = ONE_WORD;
  return league;
}

/**
 * The table's names as drawn, read from each character's own box: a word whose characters stand
 * on more than one line is broken, and it fits when its unbroken width is no more than its
 * column's. Also every character drawn past its cell or the screen, how far the viewer's mark
 * stands from the line their name ends on, and how far it starts from its column's left edge.
 */
function drawnNames(table: HTMLTableElement) {
  const glyphs = (root: Node) => {
    const found: { character: string; box: DOMRect | undefined }[] = [];
    // The chips a team has left are read out in words that are never drawn.
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, (node) =>
      node.parentElement?.closest(".visually-hidden")
        ? NodeFilter.FILTER_REJECT
        : NodeFilter.FILTER_ACCEPT,
    );
    for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
      const text = node.textContent ?? "";
      for (let index = 0; index < text.length; index += 1) {
        const range = document.createRange();
        range.setStart(node, index);
        range.setEnd(node, index + 1);
        const box = [...range.getClientRects()].find((rect) => rect.width > 0);
        found.push({ character: text[index]!, box });
      }
    }
    return found;
  };
  const drawn = (root: Node) =>
    glyphs(root).flatMap(({ character, box }) =>
      box !== undefined && character.trim() !== "" ? [{ character, box }] : [],
    );
  const unbroken = (host: Element, word: string) => {
    const probe = document.createElement("span");
    probe.style.cssText = "position: absolute; visibility: hidden; white-space: nowrap";
    probe.textContent = word;
    host.append(probe);
    const width = probe.getBoundingClientRect().width;
    probe.remove();
    return width;
  };
  const broken: { word: string; fits: boolean }[] = [];
  const outside: string[] = [];
  let markOffset: number | null = null;
  let markStart: number | null = null;
  for (const row of table.querySelectorAll("tbody tr")) {
    const link = row.querySelector("a")!;
    const manager = link.parentElement!;
    const team = manager.previousElementSibling!;
    for (const [name, column] of [
      [team, team],
      // Beside the chips the name's own box is as wide as the name; its room is the cell.
      [link, manager.parentElement!],
    ] as const) {
      const width = column.getBoundingClientRect().width;
      const words: { word: string; lines: Set<number> }[] = [];
      let word: { word: string; lines: Set<number> } | null = null;
      for (const { character, box } of glyphs(name)) {
        if (character.trim() === "") {
          word = null;
          continue;
        }
        if (word === null) {
          word = { word: "", lines: new Set() };
          words.push(word);
        }
        word.word += character;
        if (box !== undefined) word.lines.add(Math.round(box.top));
      }
      for (const { word: text, lines } of words) {
        if (lines.size > 1) broken.push({ word: text, fits: unbroken(name, text) <= width });
      }
    }
    const cell = link.closest("td")!;
    const edges = cell.getBoundingClientRect();
    const left = Math.max(edges.left, 0) - 0.5;
    const right = Math.min(edges.right, innerWidth) + 0.5;
    for (const { character, box } of drawn(cell)) {
      if (box.left < left || box.right > right) outside.push(character);
    }
    const mark = link.nextElementSibling;
    if (mark !== null) {
      const first = drawn(mark)[0]!.box;
      markOffset = Math.abs(first.top - drawn(link).at(-1)!.box.top);
      markStart = first.left - manager.getBoundingClientRect().left;
    }
  }
  return { broken, outside, markOffset, markStart };
}

test.describe("the member list at 320 px", () => {
  test.use({ viewport: { width: 320, height: 800 } });

  for (const language of ["tr", "en"] as const) {
    test(`names wrap between words and the viewer's mark ends their name (${language})`, async ({
      page,
    }) => {
      const copy = MESSAGES[language].leagueMembers;
      const league = narrowestNames();
      await page.addInitScript(
        (value) => localStorage.setItem("squadopt.language", value),
        language,
      );
      await page.route("**/data/league/members.json", (route) => route.fulfill({ json: league }));
      await page.goto("/league/352490/members");
      const viewer = page.locator("#league-member-list tbody tr[aria-current='true']");
      await expect(viewer).toContainText(`· ${copy.viewerYouBadge}`);
      await expect(page.locator("#league-member-list")).toContainText(ONE_WORD);
      await inPageFaces(page);
      await atRest(page);

      const names = await page.locator("#league-member-list").evaluate(drawnNames);
      expect(names.markOffset).not.toBeNull();
      expect(names.markOffset!).toBeLessThan(1);
      expect(names.broken.filter(({ fits }) => fits)).toEqual([]);
      expect(names.broken.map(({ word }) => word)).not.toContain(ELEVEN_LETTERS);
      expect(names.broken.map(({ word }) => word)).toContain(ONE_WORD);
      expect(names.outside).toEqual([]);

      // The name is still a thumb's target, and a tap anywhere from the rank to the total opens
      // the member's page.
      const link = viewer.getByRole("link");
      await viewer.evaluate((row) => row.scrollIntoView({ block: "center" }));
      expect((await link.boundingBox())!.height).toBeGreaterThanOrEqual(44);
      const row = (await viewer.boundingBox())!;
      const toggle = (await viewer.getByRole("button").boundingBox())!;
      for (const x of [row.x + 8, toggle.x - 8]) {
        const tapped = await page.evaluate(
          ([px, py]) => document.elementFromPoint(px!, py!)?.closest("a")?.textContent ?? null,
          [x, row.y + row.height / 2],
        );
        expect(tapped).toBe(await link.textContent());
      }
    });
  }

  // A last word that fits the column alone but not with the mark after it: the two cannot share
  // a line, so the word stays whole and the mark starts the next line at the column's edge.
  test("a last word too wide to share its line with the viewer's mark stays whole", async ({
    page,
  }) => {
    const league = structuredClone(mockLeagueMembersEnvelope);
    const viewer = league.payload.members.find(
      (member) => member.entry_id === EXAMPLE_CLAIM.entryId,
    )!;
    await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
    await page.route("**/data/league/members.json", (route) => route.fulfill({ json: league }));
    await page.goto("/league/352490/members");
    const row = page.locator("#league-member-list tbody tr[aria-current='true']");
    await expect(row).toContainText(`· ${MESSAGES.tr.leagueMembers.viewerYouBadge}`);
    await inPageFaces(page);

    // The shortest run of letters that no longer fits the column with the mark after it.
    const word = await row.evaluate((element, letters) => {
      const link = element.querySelector("a")!;
      const manager = link.parentElement!;
      const mark = link.nextElementSibling!.textContent!;
      const width = (text: string) => {
        const probe = document.createElement("span");
        probe.style.cssText = "position: absolute; visibility: hidden; white-space: nowrap";
        probe.textContent = text;
        manager.append(probe);
        const found = probe.getBoundingClientRect().width;
        probe.remove();
        return found;
      };
      const column = manager.parentElement!.getBoundingClientRect().width;
      for (let length = 1; length <= letters.length; length += 1) {
        const word = letters.slice(0, length);
        if (width(`${word}${mark}`) > column) return width(word) <= column ? word : null;
      }
      return null;
    }, LETTERS);
    expect(word).not.toBeNull();

    viewer.manager_name = `Ali ${word}`;
    await page.reload();
    await expect(row.getByRole("link")).toHaveText(`Ali ${word}`);
    await inPageFaces(page);
    await atRest(page);

    const names = await page.locator("#league-member-list").evaluate(drawnNames);
    expect(names.broken.filter(({ fits }) => fits)).toEqual([]);
    expect(names.markOffset!).toBeGreaterThan(1);
    expect(names.markStart!).toBeLessThan(1);
    expect(names.outside).toEqual([]);
  });
});

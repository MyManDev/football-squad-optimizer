import { expect, test, type Locator, type Page } from "@playwright/test";

import { LLMOPT_COPY } from "../src/features/league/llmopt/copy";
import { mockLeagueMembersEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { atRest } from "./atRest";
import { EXAMPLE_CLAIM } from "./identity";
import { installLeagueMocks } from "./leagueMocks";

const LEAGUE = mockLeagueMembersEnvelope.payload.league_id;
const MEMBER = `/league/${LEAGUE}/members/${EXAMPLE_CLAIM.entryId}`;

// A link standing on its own carries the shared tap target (tokens.css): the member names on
// the league page, the way to a member's weekly history and LLMOPT's way back to the team. On
// a desktop each is a target at least 24 px tall (WCAG 2.2, 2.5.8) as the browser lays it
// out, and the target moves no text: the viewer's "· sen" stays on the line their name ends on.
test.use({ viewport: { width: 1280, height: 900 } });

test.beforeEach(async ({ page }) => {
  await installLeagueMocks(page);
});

/**
 * The example league with members in its first three places. The system's squad stands third
 * in it, and the podium over the table stands only for three members.
 */
function podiumLeague() {
  const envelope = structuredClone(mockLeagueMembersEnvelope);
  const members = envelope.payload.members;
  const humans = members.filter((member) => member.member_kind === "human");
  humans.forEach((member, index) => (member.rank = index + 1));
  for (const member of members) {
    if (member.member_kind === "system") member.rank = humans.length + 1;
  }
  return envelope;
}

/** Each page, and the link it shows once it has drawn its standing links. */
const PAGES: { address: string; drawn: (page: Page) => Promise<Locator> }[] = [
  {
    address: `/league/${LEAGUE}/members`,
    drawn: async (page) => {
      await page.route("**/data/league/members.json", (route) =>
        route.fulfill({ json: podiumLeague() }),
      );
      return page.locator("main ol a.tap-target");
    },
  },
  {
    address: MEMBER,
    drawn: async (page) => page.getByRole("link", { name: MESSAGES.tr.suggestionHistory.title }),
  },
  {
    address: `${MEMBER}/decisionopt`,
    drawn: async (page) => page.getByRole("link", { name: LLMOPT_COPY.tr.back }),
  },
];

for (const { address, drawn } of PAGES) {
  test(`every standing link on ${address} is at least 24 px tall at 1280 px`, async ({ page }) => {
    const shown = await drawn(page);
    await page.goto(address);
    await expect(shown.first()).toBeVisible();
    // Measured at rest: the podium's steps rise into place, scaled on the way.
    await atRest(page);
    const links = await page.locator("main a.tap-target").evaluateAll((elements) =>
      elements.map((link) => ({
        text: (link.textContent ?? "").trim(),
        height: link.getBoundingClientRect().height,
      })),
    );
    expect(links.length).toBeGreaterThan(0);
    for (const link of links) expect(link.height, link.text).toBeGreaterThanOrEqual(24);
  });
}

test("keyboard focus rings a member's name close around the text and moves nothing", async ({
  page,
}) => {
  await page.goto(`/league/${LEAGUE}/members`);
  const name = page.locator("main tbody a.tap-target").nth(1);
  await expect(name).toBeVisible();
  await atRest(page);
  const boxes = () =>
    name.evaluate((link) => {
      const own = link.getBoundingClientRect();
      const line = link.parentElement!.getBoundingClientRect();
      return { top: own.top, height: own.height, line: [line.top, line.height] };
    });
  const resting = await boxes();
  // Reached from the link before it, as a keyboard reaches it.
  await name.focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(name).toBeFocused();
  expect(await name.evaluate((link) => link.matches(":focus-visible"))).toBe(true);
  // The padding goes, so the ring is drawn around the text's own box, and the line stays.
  const focused = await boxes();
  expect(focused.height).toBe(resting.height - 8);
  expect(focused.top).toBe(resting.top + 4);
  expect(focused.line).toEqual(resting.line);
});

// The longest name a published member may have: it wraps in its cell at these widths.
const LONG = "Abdurrahman Alparslan Karamanoğlu Sezgin Büyükkaraağaçlıoğulları";

for (const width of [800, 1280]) {
  test(`the viewer's badge stays on the line their name ends on at ${width} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const members = structuredClone(mockLeagueMembersEnvelope);
    const viewer = members.payload.members.find(
      (member) => member.entry_id === EXAMPLE_CLAIM.entryId,
    )!;
    viewer.manager_name = LONG;
    await page.route("**/data/league/members.json", (route) => route.fulfill({ json: members }));
    await page.goto(`/league/${LEAGUE}/members`);
    const name = page.locator("main tr[aria-current='true'] a.tap-target");
    await expect(name).toHaveText(LONG);
    const lines = await name.evaluate((link) => {
      const middle = (box: DOMRect) => (box.top + box.bottom) / 2;
      const fragments = [...link.getClientRects()];
      return {
        count: fragments.length,
        name: middle(fragments.at(-1)!),
        badge: middle(link.nextElementSibling!.getBoundingClientRect()),
        badgeText: link.nextElementSibling!.textContent,
      };
    });
    expect(lines.badgeText).toContain(MESSAGES.tr.leagueMembers.viewerYouBadge);
    expect(lines.count).toBeGreaterThan(1);
    expect(Math.abs(lines.badge - lines.name)).toBeLessThan(2);
  });
}

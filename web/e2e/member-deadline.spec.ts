import { expect, test, type Page } from "@playwright/test";

import { COMPUTE_COPY } from "../src/features/league/advice/computeCopy";
import { mockEntryAdviceEnvelope } from "../src/fixtures/league";
import { MESSAGES } from "../src/i18n/messages";
import { installLeagueMocks, openCalendar } from "./leagueMocks";

const ENTRY = 35249001;

/** The mocked plan with a transfer in it, so the decision has something to apply on FPL. */
async function serveTransfer(page: Page) {
  const plan = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
  const { moves, expected_gain_vs_hold } = mockEntryAdviceEnvelope(ENTRY, "agresif", 1).payload;
  await page.route(`**/data/league/advice/${ENTRY}/saf-puan/1.json`, (route) =>
    route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({ ...plan, payload: { ...plan.payload, moves, expected_gain_vs_hold } }),
    }),
  );
}

for (const language of ["tr", "en"] as const) {
  test(`a closed gameweek is named and its settings are left out in ${language}`, async ({
    page,
  }) => {
    await installLeagueMocks(page);
    await serveTransfer(page);
    const calendar = openCalendar();
    calendar.payload.gameweeks[0]!.deadline_utc = "2020-01-01T00:00:00Z";
    // Routes registered later win, so this calendar replaces the open one.
    await page.route("**/data/fixtures.json", (route) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify(calendar) }),
    );
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.goto(`/league/352490/members/${ENTRY}`);

    // One statement naming the closed week: no region and no heading of its own, both saying
    // the same sentence.
    const notice = COMPUTE_COPY[language].deadlinePassedTitle(
      calendar.payload.gameweeks[0]!.gameweek,
    );
    await expect(page.getByRole("status").filter({ hasText: notice })).toBeVisible();
    await expect(page.getByRole("region", { name: notice })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: notice })).toHaveCount(0);
    await expect(page.getByTestId("deadline-passed")).toContainText(notice);
    // The current team stays visible; the closed week's computation remains locked.
    const member = MESSAGES[language].leagueMembers;
    await expect(page.getByRole("heading", { name: member.memberSquad })).toBeVisible();
    await expect(page.locator('#kadro [data-points-kind="expected"]')).toHaveCount(0);
    await expect(page.locator("#plan-settings")).toHaveCount(0);
    await expect(page.getByRole("link", { name: member.changePlan, exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: member.computeButton, exact: true })).toHaveCount(
      0,
    );
    // With no week after it in the calendar (the season's end), a closed week counts down to
    // nothing and offers nothing to apply.
    await expect(page.getByTestId("deadline-countdown")).toHaveCount(0);
    await expect(page.getByRole("link", { name: member.applyOnFpl })).toHaveCount(0);
  });

  // Mid-season the calendar names the week after the closed one. Once LIVE waits for it, the
  // bar names that week and counts down to its deadline beside the team's name, which still
  // prints whole, and the page has no sideways scroll at a phone's widths.
  test(`a closed gameweek's bar counts down to the coming week on a phone in ${language}`, async ({
    page,
  }) => {
    const next = "2999-01-01T00:00:00Z";
    // Six days and 23 hours before the coming week's deadline, a day after the closed one's.
    const now = Date.parse(next) - (6 * 24 + 23) * 3_600_000;
    await page.clock.install({ time: now });
    await installLeagueMocks(page);
    const calendar = openCalendar();
    const closed = calendar.payload.gameweeks[0]!;
    // The closed week has no match left to follow, so LIVE waits for the week after.
    closed.deadline_utc = new Date(now - 24 * 3_600_000).toISOString();
    calendar.payload.gameweeks.push({
      gameweek: closed.gameweek + 1,
      deadline_utc: next,
      fixtures: [],
    });
    await page.route("**/data/fixtures.json", (route) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify(calendar) }),
    );
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.goto(`/league/352490/members/${ENTRY}`);

    const member = MESSAGES[language].leagueMembers;
    const bar = page.locator('header[data-zone="topbar"]');
    await expect(
      bar.getByText(member.weekLabel(closed.gameweek + 1), { exact: true }),
    ).toBeVisible();
    await expect(bar.getByTestId("deadline-countdown")).toHaveAttribute("datetime", next);
    await expect(page.getByTestId("deadline-passed")).toContainText(
      COMPUTE_COPY[language].deadlinePassedTitle(closed.gameweek),
    );
    const name = page.getByRole("heading", { level: 1 });
    for (const width of [320, 340, 360, 390, 430]) {
      await page.setViewportSize({ width, height: 800 });
      const whole = await name.evaluate((element) => element.scrollWidth <= element.clientWidth);
      expect(whole, `the name at ${width} px`).toBe(true);
      const sideways = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
      );
      expect(sideways, `sideways scroll at ${width} px`).toBe(false);
    }
  });

  // On a rival's page the phone's top bar is the only place the team is named.
  test(`a closed gameweek prints the team's name whole on a phone in ${language}`, async ({
    page,
  }) => {
    await installLeagueMocks(page);
    const calendar = openCalendar();
    calendar.payload.gameweeks[0]!.deadline_utc = "2020-01-01T00:00:00Z";
    await page.route("**/data/fixtures.json", (route) =>
      route.fulfill({ contentType: "application/json", body: JSON.stringify(calendar) }),
    );
    await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
    await page.goto(`/league/352490/members/${ENTRY}`);

    const name = page.getByRole("heading", { level: 1 });
    await expect(name).toBeVisible();
    for (const width of [320, 340, 360, 390, 430]) {
      await page.setViewportSize({ width, height: 800 });
      const whole = await name.evaluate((element) => element.scrollWidth <= element.clientWidth);
      expect(whole, `the name at ${width} px`).toBe(true);
    }
  });
}

// Past the deadline a tool with nothing for the closed week names the next week's deadline.
// On a phone the line breaks only between the date and the weekday: the day keeps its month,
// the time keeps the word before it, and the text stays inside its own box.
test.describe("the coming week's line on a tool page", () => {
  // The deadlines are read where the visitor is; London keeps these dates and hours.
  test.use({ timezoneId: "Europe/London" });
  // The longest weekday with a long month, in each language: the date, and what is kept whole.
  const LONGEST = {
    tr: {
      deadline: "2026-08-29T12:30:00Z",
      date: "29 Ağustos Cumartesi · 13:30",
      kept: ["29\u00a0Ağustos", "Cumartesi\u00a0·\u00a013:30"],
    },
    en: {
      deadline: "2026-09-30T17:30:00Z",
      date: "Wednesday 30 September · 18:30",
      kept: ["30\u00a0September\u00a0·\u00a018:30"],
    },
  } as const;

  for (const language of ["tr", "en"] as const) {
    test(`a tool's coming-week line stays inside a phone's width in ${language}`, async ({
      page,
    }) => {
      const { deadline: next, date, kept } = LONGEST[language];
      // A day after the closed week's deadline, and six days and 23 hours before the next one.
      const now = Date.parse(next) - (6 * 24 + 23) * 3_600_000;
      await page.clock.install({ time: now });
      await installLeagueMocks(page);
      const calendar = openCalendar();
      const closed = calendar.payload.gameweeks[0]!;
      closed.deadline_utc = new Date(now - 24 * 3_600_000).toISOString();
      calendar.payload.gameweeks.push({
        gameweek: closed.gameweek + 1,
        deadline_utc: next,
        fixtures: [],
      });
      await page.route("**/data/fixtures.json", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(calendar) }),
      );
      await page.addInitScript((lang) => localStorage.setItem("squadopt.language", lang), language);
      await page.setViewportSize({ width: 320, height: 800 });
      await page.goto(`/league/352490/members/${ENTRY}/what-if`);

      const member = MESSAGES[language].leagueMembers;
      const line = page.getByText(member.toolNextWeek(closed.gameweek + 1, date), { exact: true });
      await expect(line).toBeVisible();
      for (const width of [320, 340, 360, 390]) {
        await page.setViewportSize({ width, height: 800 });
        const drawn = await line.evaluate((element, parts) => {
          const box = element.getBoundingClientRect();
          const text = element.firstChild!;
          const words = document.createRange();
          words.selectNodeContents(element);
          const inside = [...words.getClientRects()].every(
            (rect) => rect.left >= box.left - 0.5 && rect.right <= box.right + 0.5,
          );
          // Each kept part is drawn on one line.
          const whole = parts.every((part) => {
            const start = (text.textContent ?? "").indexOf(part);
            if (start < 0) return false;
            const range = document.createRange();
            range.setStart(text, start);
            range.setEnd(text, start + part.length);
            return (
              new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size === 1
            );
          });
          return { inside, whole };
        }, kept);
        expect(drawn.inside, `the line inside its box at ${width} px`).toBe(true);
        expect(drawn.whole, `the date and time kept whole at ${width} px`).toBe(true);
        const sideways = await page.evaluate(
          () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
        );
        expect(sideways, `sideways scroll at ${width} px`).toBe(false);
      }
    });
  }
});

// The LIVE tag ends the score bug's line, so the team keeps the first line's room.
test("an open gameweek keeps the team's name its first line beside the LIVE tag on a phone", async ({
  page,
}) => {
  // Six days and 23 hours before the mocked deadline, so the countdown reads as a week's does.
  await page.clock.install({
    time: Date.parse("2999-01-01T00:00:00Z") - (6 * 24 + 23) * 3_600_000,
  });
  await installLeagueMocks(page);
  await page.addInitScript(() => localStorage.setItem("squadopt.language", "tr"));
  await page.goto(`/league/352490/members/${ENTRY}`);
  const name = page.getByRole("heading", { level: 1 });
  const live = page.locator("[data-live-link]");
  await expect(page.getByTestId("deadline-countdown")).toBeVisible();
  for (const width of [320, 375, 390]) {
    await page.setViewportSize({ width, height: 800 });
    const [title, tag] = [(await name.boundingBox())!, (await live.boundingBox())!];
    // The tag stands below the name's line, inside the screen; the line keeps its 22 px.
    expect(tag.y, `the tag at ${width} px`).toBeGreaterThanOrEqual(title.y + title.height);
    expect(tag.x + tag.width).toBeLessThanOrEqual(width);
    expect(Math.round(title.height)).toBe(22);
    // "North Stand Notes" printed whole from 375 px before the tag, and still does.
    if (width >= 375) {
      const whole = await name.evaluate((element) => element.scrollWidth <= element.clientWidth);
      expect(whole, `the name at ${width} px`).toBe(true);
    }
  }
});

test("an open gameweek shows no deadline notice, counts down and links to FPL", async ({
  page,
}) => {
  await installLeagueMocks(page);
  await serveTransfer(page);
  await page.goto(`/league/352490/members/${ENTRY}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByTestId("deadline-passed")).toHaveCount(0);
  await expect(page.locator("#plan-settings")).toBeVisible();
  await expect(page.getByTestId("deadline-countdown")).toBeVisible();
  const link = page.getByRole("link", { name: MESSAGES.tr.leagueMembers.applyOnFpl });
  await expect(link).toHaveAttribute("href", "https://fantasy.premierleague.com/transfers");
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");
});

test("a member page already open closes at the deadline", async ({ page }) => {
  const deadline = new Date("2026-09-18T17:30:00Z");
  await page.clock.install({ time: new Date(deadline.getTime() - 70_000) });
  await installLeagueMocks(page);
  await serveTransfer(page);
  const calendar = openCalendar();
  calendar.payload.gameweeks[0]!.deadline_utc = deadline.toISOString();
  await page.route("**/data/fixtures.json", (route) => route.fulfill({ json: calendar }));
  await page.goto(`/league/352490/members/${ENTRY}`);

  const copy = MESSAGES.tr.leagueMembers;
  const settings = page.locator("#plan-settings");
  const apply = page.getByRole("link", { name: copy.applyOnFpl });
  await expect(settings).toBeVisible();
  await expect(apply).toBeVisible();

  await page.clock.pauseAt(new Date(deadline.getTime() - 20_000));
  await page.clock.runFor(19_999);
  await expect(page.getByTestId("deadline-passed")).toHaveCount(0);
  await expect(settings).toBeVisible();

  await page.clock.runFor(1);
  await expect(page.getByTestId("deadline-passed")).toBeVisible();
  await expect(settings).toHaveCount(0);
  await expect(apply).toHaveCount(0);
  await expect(page.getByRole("heading", { name: copy.memberSquad })).toBeVisible();
});

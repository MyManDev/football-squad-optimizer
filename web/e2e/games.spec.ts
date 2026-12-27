import { expect, test, type Page } from "@playwright/test";

import { GAMES_COPY } from "../src/features/games/gamesCopy";
import bank from "../src/features/games/plQuiz/questions.json" with { type: "json" };
import { MESSAGES, type Language } from "../src/i18n/messages";
import { atRest } from "./atRest";
import { axeViolations } from "./axeViolations";
import { NO_LEAGUE } from "./leagueState";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * The games page and PL QUIZ as a visitor meets them: from the sidebar to the page, into a
 * round, through its ten questions to the result, and into a second round. The games need no
 * league and no member, so this is a first visit with nothing remembered. The questions are
 * the shipped bank's, and each is answered from the bank, so the spec holds whichever ten a
 * round draws.
 */
test.use({ storageState: NO_LEAGUE });

const PHONE = { width: 390, height: 844 };
const BLOCKING = new Set(["critical", "serious"]);

/** A visit after the opening cover, in one language. */
async function visit(page: Page, language: Language) {
  await page.addInitScript((value) => {
    sessionStorage.setItem("squadopt.openingShown", "1");
    localStorage.setItem("squadopt.language", value);
  }, language);
}

/** axe's critical and serious findings on the page as it stands, with where each is. */
async function blocking(page: Page) {
  await atRest(page);
  return (await axeViolations(page))
    .filter((violation) => BLOCKING.has(violation.impact ?? ""))
    .map((violation) => `${violation.id}: ${violation.nodes[0]?.html.slice(0, 120)}`);
}

const question = (page: Page) => page.locator("[data-quiz-question]");
const options = (page: Page, language: Language) =>
  page.getByRole("list", { name: GAMES_COPY[language].optionsLabel }).getByRole("button");
/** The option with exactly these words, whatever letter it stands under. */
const option = (page: Page, language: Language, words: string) =>
  options(page, language).filter({ has: page.getByText(words, { exact: true }) });
/** What the page says when a question locks. */
const said = (page: Page) => page.locator("main").getByRole("status");
const steps = (page: Page) =>
  page
    .locator("main ol")
    .first()
    .locator("li")
    .evaluateAll((items) => items.map((item) => item.getAttribute("data-step")));

/** The shipped question that is open on the page. */
async function openQuestion(page: Page, language: Language) {
  await expect(question(page)).toBeVisible();
  const words = await question(page).innerText();
  // A riddle's words are the same every time, so the page names the question it shows.
  const id = await question(page).getAttribute("data-quiz-question");
  const found = bank.questions.find((entry) => entry.id === id);
  expect(found, `the bank holds ${id}`).toBeDefined();
  expect(found![language].question).toBe(words);
  return found!;
}

/** Answers the open question, right or wrong, and returns its id. */
async function answer(page: Page, language: Language, right: boolean) {
  const open = await openQuestion(page, language);
  const words = open[language];
  const wanted = right
    ? words.options[open.answer]!
    : words.options.find((_, place) => place !== open.answer)!;
  await option(page, language, wanted).click();
  return open.id;
}

/** Plays a round from its first question, the first `score` answers right; returns the ids asked. */
async function playRound(page: Page, language: Language, score: number) {
  const copy = GAMES_COPY[language];
  const asked: string[] = [];
  for (let turn = 0; turn < 10; turn += 1) {
    asked.push(await answer(page, language, turn < score));
    await page.getByRole("button", { name: turn === 9 ? copy.seeResult : copy.next }).click();
  }
  return asked;
}

for (const language of ["tr", "en"] as const) {
  const copy = GAMES_COPY[language];

  test(`a visitor opens the games, plays a round to its result and plays again, in ${language}`, async ({
    page,
  }) => {
    await page.setViewportSize(PHONE);
    await visit(page, language);
    const scriptErrors: string[] = [];
    page.on("pageerror", (error) => scriptErrors.push(String(error)));

    await page.goto("/games");
    await expect(page.getByRole("heading", { level: 1, name: copy.title })).toBeVisible();
    await expect(page.getByRole("heading", { level: 2, name: copy.quizName })).toBeVisible();
    await expect(page.getByText(copy.quizLine(bank.season, bank.questions.length))).toBeVisible();
    await expect(page.getByText(copy.best)).toHaveCount(0);
    await expect(page.getByText(copy.comingLine)).toBeVisible();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the games page").toEqual([]);

    await page.getByRole("link", { name: copy.start }).click();
    await expect(page).toHaveURL("/games/pl-quiz");
    await expect(page.getByRole("heading", { level: 1, name: copy.quizName })).toBeVisible();
    await expect(page.getByText(copy.questionOf(1, 10))).toBeAttached();
    // Focus goes to the question's words.
    await expect(question(page)).toBeFocused();
    expect(await steps(page)).toEqual(["now", ...Array.from({ length: 9 }, () => "ahead")]);
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "a question").toEqual([]);

    // The first question, answered wrong: the right option and the pick are marked.
    const first = await openQuestion(page, language);
    const offered = first[language].options;
    await expect(options(page, language)).toHaveCount(offered.length);
    await answer(page, language, false);
    const right = offered[first.answer]!;
    await expect(said(page)).toHaveText(copy.wrong(right));
    await expect(option(page, language, right)).toHaveAttribute("data-state", "good");
    await expect(page.locator('[data-state="bad"]')).toHaveCount(1);
    await expect(page.locator('[data-state="dim"]')).toHaveCount(offered.length - 2);
    const onward = page.getByRole("button", { name: copy.next });
    await expect(onward).toBeFocused();
    await expect(onward).toBeInViewport();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "an answered question").toEqual([]);
    await onward.click();

    // The other nine: seven right, then two wrong.
    const asked = [first.id];
    for (let turn = 1; turn < 10; turn += 1) {
      await expect(page.getByText(copy.questionOf(turn + 1, 10))).toBeAttached();
      asked.push(await answer(page, language, turn <= 7));
      await page.getByRole("button", { name: turn === 9 ? copy.seeResult : copy.next }).click();
    }
    expect(new Set(asked).size).toBe(10);

    const score = page.locator("[data-quiz-score]");
    await expect(score).toHaveText("7/10");
    await expect(score).toBeFocused();
    await expect(page.getByText(copy.fullTime)).toBeVisible();
    await expect(page.getByText(copy.ranks.captain).first()).toBeVisible();
    await expect(page.getByText(`${copy.best} 7/10`)).toBeVisible();
    await expect(page.locator('main li[aria-current="true"]')).toHaveText(
      new RegExp(`^7-8\\s*${copy.ranks.captain}$`),
    );
    expect(await steps(page)).toEqual([
      "wrong",
      ...Array.from({ length: 7 }, () => "right"),
      "wrong",
      "wrong",
    ]);
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the result").toEqual([]);

    // A second round asks ten other questions.
    await page.getByRole("button", { name: copy.playAgain }).click();
    await expect(page.getByText(copy.questionOf(1, 10))).toBeAttached();
    await expect(page.getByText(copy.rightCount(0))).toBeVisible();
    const again = await playRound(page, language, 9);
    expect(again.filter((id) => asked.includes(id))).toEqual([]);
    await expect(score).toHaveText("9/10");
    await expect(page.getByText(copy.ranks.triple).first()).toBeVisible();
    await expect(page.getByText(`${copy.best} 9/10`)).toBeVisible();

    // Back on the games page the best score stands on the board.
    await page.getByRole("link", { name: copy.back }).click();
    await expect(page).toHaveURL("/games");
    await expect(page.getByText(`${copy.best} 9/10`)).toBeVisible();
    expect(
      await page.evaluate(() => JSON.parse(localStorage.getItem("squadopt.plQuiz.seen") ?? "[]")),
    ).toHaveLength(20);
    expect(scriptErrors).toEqual([]);
  });
}

test("the sidebar lists Oyunlar after Fikstür and marks it on the page and in the game", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await visit(page, "tr");
  await page.goto("/");
  const links = page.locator("#sidebar nav a");
  const names = await links.allInnerTexts();
  const shell = MESSAGES.tr.shell;
  expect(names.slice(names.indexOf(shell.fixtures), names.indexOf(shell.fixtures) + 2)).toEqual([
    shell.fixtures,
    shell.games,
  ]);
  const games = page.locator("#sidebar").getByRole("link", { name: shell.games, exact: true });
  await games.click();
  await expect(page).toHaveURL("/games");
  await expect(page.getByRole("heading", { level: 1, name: GAMES_COPY.tr.title })).toBeFocused();
  await expect(games).toHaveAttribute("aria-current", "page");
  await page.getByRole("link", { name: GAMES_COPY.tr.start }).click();
  await expect(question(page)).toBeFocused();
  await expect(games).toHaveAttribute("aria-current", "page");
  // On a desktop the page keeps to a narrow column.
  const column = await question(page).evaluate(
    (words) => words.closest("section")!.getBoundingClientRect().width,
  );
  expect(column).toBeLessThanOrEqual(560);
  await expectNoSidewaysOverflow(page);
});

test("the question bank is asked for by the quiz alone, not by the games page", async ({
  page,
}) => {
  await visit(page, "tr");
  const scripts: string[] = [];
  page.on("response", async (response) => {
    if (response.request().resourceType() !== "script" || !response.ok()) return;
    scripts.push(await response.text().catch(() => ""));
  });
  const withBank = () => scripts.filter((script) => script.includes(bank.questions[0]!.id)).length;
  await page.goto("/games");
  await expect(page.getByRole("link", { name: GAMES_COPY.tr.start })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(withBank()).toBe(0);
  await page.getByRole("link", { name: GAMES_COPY.tr.start }).click();
  await expect(question(page)).toBeVisible();
  await expect.poll(withBank).toBe(1);
});

test("the keyboard plays a round: a digit or a letter picks, Enter goes on", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await visit(page, "tr");
  const copy = GAMES_COPY.tr;
  await page.goto("/games/pl-quiz");
  for (let turn = 0; turn < 10; turn += 1) {
    await expect(page.getByText(copy.questionOf(turn + 1, 10))).toBeAttached();
    // The address was loaded cold, so the first question takes no focus; each later one does.
    if (turn === 0) await expect(page.locator("body")).toBeFocused();
    else await expect(question(page)).toBeFocused();
    const open = await openQuestion(page, "tr");
    // Each option's words stand second in it, after its letter.
    const shown = await options(page, "tr").locator("span:nth-child(2)").allInnerTexts();
    const place = shown.indexOf(open.tr.options[open.answer]!);
    expect(place, "the right option is on the page").toBeGreaterThanOrEqual(0);
    // Enter before an answer does nothing.
    await page.keyboard.press("Enter");
    await expect(said(page)).toHaveText("");
    await page.keyboard.press(turn % 2 === 0 ? String(place + 1) : "abcd".charAt(place));
    await expect(said(page)).toHaveText(copy.right);
    await expect(
      page.getByRole("button", { name: turn === 9 ? copy.seeResult : copy.next }),
    ).toBeFocused();
    await page.keyboard.press("Enter");
  }
  await expect(page.locator("[data-quiz-score]")).toHaveText("10/10");
  await expect(page.getByText(copy.ranks.triple).first()).toBeVisible();
});

test("a question nobody answers counts as wrong after fifteen seconds", async ({ page }) => {
  await page.setViewportSize(PHONE);
  await visit(page, "tr");
  const copy = GAMES_COPY.tr;
  await page.clock.install();
  await page.goto("/games/pl-quiz");
  const open = await openQuestion(page, "tr");
  const timer = page.getByRole("timer");
  // The page's clock also runs on its own, so the seconds are read as a range until it ends.
  await expect(timer).toHaveText(/^1[0-5]$/);
  await expect(said(page)).toHaveText("");
  await expect(page.getByRole("button", { name: copy.next })).toHaveCount(0);
  await page.clock.runFor(15_000);
  await expect(timer).toHaveText("0");
  await expect(said(page)).toHaveText(copy.timeUp(open.tr.options[open.answer]!));
  expect((await steps(page))[0]).toBe("wrong");
  await expect(page.locator('[data-state="good"]')).toHaveCount(1);
  await expect(page.locator('[data-state="bad"]')).toHaveCount(0);
  await expect(page.getByText(copy.rightCount(0))).toBeVisible();
  await page.getByRole("button", { name: copy.next }).click();
  await expect(page.getByText(copy.questionOf(2, 10))).toBeAttached();
  await expect(page.getByRole("timer")).toHaveText(/^1[0-5]$/);
});

test("with motion turned down the clock still counts, and nothing is animated", async ({
  page,
}) => {
  await page.setViewportSize(PHONE);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await visit(page, "tr");
  await page.goto("/games/pl-quiz");
  await expect(question(page)).toBeVisible();
  const timer = page.getByRole("timer");
  const ring = () => timer.evaluate((node) => getComputedStyle(node).backgroundImage);
  expect(await ring()).toBe("none");
  // The number goes down by itself.
  await expect(timer).toHaveText(/^1[0-3]$/);
  expect(await ring()).toBe("none");
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
});

for (const [palette, colorScheme] of [
  ["day", "light"],
  ["night", "dark"],
] as const) {
  test(`the games read in the ${palette} palette on a 320 px phone, with nothing past the edge`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.emulateMedia({ colorScheme });
    await visit(page, "tr");
    const copy = GAMES_COPY.tr;
    await page.addInitScript(() => localStorage.setItem("squadopt.plQuiz.best", "8"));
    await page.goto("/games");
    await expect(page.getByText(`${copy.best} 8/10`)).toBeVisible();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the games page").toEqual([]);
    await page.getByRole("link", { name: copy.start }).click();
    await expect(question(page)).toBeVisible();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "a question").toEqual([]);
    await answer(page, "tr", false);
    // The way on is brought into view on a short screen.
    await expect(page.getByRole("button", { name: copy.next })).toBeInViewport();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "an answered question").toEqual([]);
    await page.getByRole("button", { name: copy.next }).click();
    for (let turn = 1; turn < 10; turn += 1) {
      await answer(page, "tr", true);
      await page.getByRole("button", { name: turn === 9 ? copy.seeResult : copy.next }).click();
    }
    await expect(page.locator("[data-quiz-score]")).toHaveText("9/10");
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the result").toEqual([]);
  });
}

test("Paylaş copies the result where the browser has no share sheet", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.setViewportSize(PHONE);
  await visit(page, "tr");
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, "share", { configurable: true, value: undefined });
  });
  const copy = GAMES_COPY.tr;
  await page.goto("/games/pl-quiz");
  await playRound(page, "tr", 4);
  await page.getByRole("button", { name: copy.share }).click();
  await expect(page.getByRole("button", { name: copy.copied })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    copy.shareText(4, 10, copy.ranks.eleven),
  );
  // The button says so for a moment, then offers sharing again.
  await expect(page.getByRole("button", { name: copy.share })).toBeVisible();
});

import { expect, test, type Page } from "@playwright/test";

import { BLIND_CAPTAIN_COPY } from "../src/features/games/blindCaptain/blindCaptainCopy";
import cardBank from "../src/features/games/blindCaptain/cards.json" with { type: "json" };
import {
  bestPoints,
  captainPoints,
  formPick,
  isBest,
} from "../src/features/games/blindCaptain/scoring";
import { shareLine } from "../src/features/games/blindCaptain/shareText";
import { GAMES_COPY } from "../src/features/games/gamesCopy";
import { HISTORY_CATEGORIES } from "../src/features/games/plHistory/historyRules";
import { PL_HISTORY_COPY } from "../src/features/games/plHistory/plHistoryCopy";
import historyBank from "../src/features/games/plHistory/questions.json" with { type: "json" };
import bank from "../src/features/games/plQuiz/questions.json" with { type: "json" };
import {
  earnedFor,
  shownPoints,
  squadTotal,
  verdictFor,
} from "../src/features/games/squadPoints/scoring";
import { shareLine as pointsShareLine } from "../src/features/games/squadPoints/shareText";
import { readSquadBank } from "../src/features/games/squadPoints/squadBank";
import { SQUAD_POINTS_COPY } from "../src/features/games/squadPoints/squadPointsCopy";
import squadFile from "../src/features/games/squadPoints/squads.json" with { type: "json" };
import { MESSAGES, type Language } from "../src/i18n/messages";
import { atRest } from "./atRest";
import { axeViolations } from "./axeViolations";
import { NO_LEAGUE } from "./leagueState";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

/**
 * The games page and its four games as a visitor meets them: from the sidebar to the page,
 * into a round of PL QUIZ, through its ten questions to the result, and into a second round;
 * through a round of Kör Kaptan's five cards; through a category of PL TARİHİ; and through a
 * round of KAÇ PUAN?'s five squads. The games need no league and no member, so this is a
 * first visit with nothing remembered. The questions, the cards and the squads are the
 * shipped banks', and each is answered from its bank, so the spec holds whichever a round
 * draws.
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

/** The way into a game: each board's link says which game it starts. */
const startOf = (
  page: Page,
  language: Language,
  game: "quizName" | "captainName" | "historyName" | "pointsName",
) =>
  page.getByRole("link", {
    name: `${GAMES_COPY[language].start}: ${GAMES_COPY[language][game]}`,
    exact: true,
  });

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
    await expect(page.getByText(copy.best)).toHaveCount(0);
    await expect(page.getByText(copy.comingLine)).toBeVisible();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the games page").toEqual([]);

    await startOf(page, language, "quizName").click();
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
  await startOf(page, "tr", "quizName").click();
  await expect(question(page)).toBeFocused();
  await expect(games).toHaveAttribute("aria-current", "page");
  // On a desktop the page keeps to a narrow column.
  const column = await question(page).evaluate(
    (words) => words.closest("section")!.getBoundingClientRect().width,
  );
  expect(column).toBeLessThanOrEqual(560);
  await expectNoSidewaysOverflow(page);
});

test("the games stand two abreast on a desktop and one under another on a phone", async ({
  page,
}) => {
  await visit(page, "tr");
  const tops = () =>
    page.locator("main section[aria-labelledby^='games-']").evaluateAll((boards) =>
      boards.map((board) => {
        const box = board.getBoundingClientRect();
        const start = board.querySelector("a")!.getBoundingClientRect();
        return {
          left: Math.round(box.left),
          top: Math.round(box.top),
          bottom: Math.round(box.bottom),
          width: Math.round(box.width),
          startBottom: Math.round(start.bottom),
        };
      }),
    );
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/games");
  await expect(page.getByRole("heading", { level: 1, name: GAMES_COPY.tr.title })).toBeVisible();
  const wide = await tops();
  expect(wide).toHaveLength(4);
  for (const row of [wide.slice(0, 2), wide.slice(2)]) {
    const [left, right] = row as [(typeof wide)[number], (typeof wide)[number]];
    // Two boards of one row: side by side, as wide and as tall as each other, their ways in level.
    expect(right.left).toBeGreaterThan(left.left + left.width);
    expect(right.top).toBe(left.top);
    expect(right.bottom).toBe(left.bottom);
    expect(right.width).toBe(left.width);
    expect(right.startBottom).toBe(left.startBottom);
  }
  expect(wide[2]!.top).toBeGreaterThan(wide[0]!.bottom);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "two abreast").toEqual([]);

  await page.setViewportSize(PHONE);
  const narrow = await tops();
  expect(new Set(narrow.map((board) => board.left)).size).toBe(1);
  narrow.forEach((board, place) => {
    if (place > 0) expect(board.top).toBeGreaterThan(narrow[place - 1]!.bottom);
  });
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
  await expect(startOf(page, "tr", "quizName")).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(withBank()).toBe(0);
  await startOf(page, "tr", "quizName").click();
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
    await startOf(page, "tr", "quizName").click();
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

test("a visitor plays a round of Kör Kaptan on a phone: five cards, the names opening, the result", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.setViewportSize(PHONE);
  await visit(page, "tr");
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, "share", { configurable: true, value: undefined });
  });
  const games = GAMES_COPY.tr;
  const copy = BLIND_CAPTAIN_COPY.tr;
  const scriptErrors: string[] = [];
  page.on("pageerror", (error) => scriptErrors.push(String(error)));
  // The card bank is a file of its own: only the game asks for it.
  const scripts: string[] = [];
  page.on("response", async (response) => {
    if (response.request().resourceType() !== "script" || !response.ok()) return;
    scripts.push(await response.text().catch(() => ""));
  });
  const withCards = () => scripts.filter((script) => script.includes(cardBank.cards[0]!.id)).length;

  await page.goto("/games");
  const board = page.getByRole("region", { name: games.captainName });
  await expect(board.getByRole("heading", { level: 2, name: games.captainName })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(withCards()).toBe(0);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the games page").toEqual([]);

  await startOf(page, "tr", "captainName").click();
  await expect(page).toHaveURL("/games/blind-captain");
  await expect(page.getByRole("heading", { level: 1, name: games.captainName })).toBeVisible();
  await expect.poll(withCards).toBe(1);

  const ask = page.locator("[data-captain-card]");
  const candidates = page.getByRole("list", { name: copy.candidatesLabel }).getByRole("button");
  const segments = () =>
    page
      .locator("main ol")
      .first()
      .locator("li")
      .evaluateAll((items) => items.map((item) => item.getAttribute("data-step")));
  /** The shipped card that is open on the page. */
  const openCard = async () => {
    const id = await ask.getAttribute("data-captain-card");
    const found = cardBank.cards.find((card) => card.id === id);
    expect(found, `the bank holds ${id}`).toBeDefined();
    return found!;
  };

  /** Plays a round: a miss on its first card, the best pick on the rest. Returns its cards. */
  const playRound = async (inspect: boolean) => {
    const seen = [];
    let total = 0;
    for (let turn = 0; turn < 5; turn += 1) {
      await expect(ask).toContainText(copy.cardOf(turn + 1, 5));
      const card = await openCard();
      seen.push(card);
      await expect(candidates).toHaveCount(3);
      // No name is on the page, or in what a candidate is called, before the armband is given.
      const shown = await page.locator("main").innerText();
      const called = await candidates.evaluateAll((buttons) =>
        buttons.map((button) => button.getAttribute("aria-label") ?? ""),
      );
      for (const one of card.candidates) {
        expect(shown).not.toContain(one.name);
        expect(called.join(" ")).not.toContain(one.name);
      }
      await expect(page.getByText(copy.foot)).toBeVisible();
      if (inspect && turn === 0) {
        await expect(ask).toBeFocused();
        expect(await segments()).toEqual(["now", "ahead", "ahead", "ahead", "ahead"]);
        await expect(candidates.first()).toContainText(copy.lastFour);
        await expectNoSidewaysOverflow(page);
        expect(await blocking(page), "a card").toEqual([]);
      }
      const best = card.candidates.findIndex((_, place) => isBest(card, place));
      const place =
        turn === 0
          ? card.candidates.findIndex((one) => captainPoints(one) !== bestPoints(card))
          : best;
      await candidates.nth(place).click();
      total += captainPoints(card.candidates[place]!);
      // The names open, each with his points doubled, and the best pick is marked.
      for (const [at, one] of card.candidates.entries()) {
        await expect(candidates.nth(at)).toContainText(one.name);
        await expect(candidates.nth(at)).toContainText(one.club);
        await expect(candidates.nth(at)).toContainText(copy.captainPoints(one.points * 2));
      }
      await expect(candidates.nth(best)).toHaveAttribute("data-state", "good");
      await expect(candidates.nth(best)).toContainText(copy.bestPick);
      await expect(page.getByText(copy.gameweek(card.gw), { exact: true })).toBeVisible();
      await expect(page.locator("main").getByText(copy.pointsSoFar(total)).first()).toBeVisible();
      const onward = page.getByRole("button", { name: turn === 4 ? copy.seeResult : copy.next });
      await expect(onward).toBeFocused();
      await expect(onward).toBeInViewport();
      if (inspect && turn === 0) {
        await expect(candidates.nth(place)).toHaveAttribute("data-state", /^(near|bad)$/);
        await expectNoSidewaysOverflow(page);
        expect(await blocking(page), "an opened card").toEqual([]);
      }
      await onward.click();
    }
    return seen;
  };

  const first = await playRound(true);
  expect(new Set(first.map((card) => card.id)).size).toBe(5);
  // A round takes one card a gameweek.
  expect(new Set(first.map((card) => card.gw)).size).toBe(5);
  const perfect = first.reduce((sum, card) => sum + bestPoints(card), 0);
  const missed = first[0]!;
  const miss = missed.candidates.find((one) => captainPoints(one) !== bestPoints(missed))!;
  const total = perfect - bestPoints(missed) + captainPoints(miss);
  const form = first.reduce(
    (sum, card) => sum + captainPoints(card.candidates[formPick(card)]!),
    0,
  );
  const score = page.locator("[data-captain-score]");
  await expect(score).toHaveText(`${total}/${perfect}`);
  await expect(score).toBeFocused();
  await expect(page.getByText(games.fullTime)).toBeVisible();
  await expect(page.locator("main ul li")).toHaveText([
    `${copy.yourPicks}${total}`,
    `${copy.alwaysBest}${perfect}`,
    `${copy.alwaysForm}${form}`,
  ]);
  const verdicts = await segments();
  expect(verdicts.slice(1)).toEqual(["best", "best", "best", "best"]);
  expect(["near", "miss"]).toContain(verdicts[0]);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the result").toEqual([]);

  // Paylaş copies the round as one line with a square a card.
  await page.getByRole("button", { name: games.share }).click();
  await expect(page.getByRole("button", { name: games.copied })).toBeVisible();
  // A Windows clipboard hands a line break back as two characters.
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.replace(/\r\n/g, "\n")).toBe(
    shareLine(games.captainName, total, perfect, [
      verdicts[0] as "near" | "miss",
      "best",
      "best",
      "best",
      "best",
    ]),
  );

  // A second round shows five other cards.
  await page.getByRole("button", { name: games.playAgain }).click();
  const again = await playRound(false);
  expect(again.filter((card) => first.includes(card))).toEqual([]);
  expect(
    await page.evaluate(() =>
      JSON.parse(localStorage.getItem("squadopt.blindCaptain.seen") ?? "[]"),
    ),
  ).toHaveLength(10);

  await page.getByRole("link", { name: games.back }).click();
  await expect(page).toHaveURL("/games");
  expect(scriptErrors).toEqual([]);
});

test("a visitor picks a category of PL TARİHİ on a phone and plays its round to the result", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.setViewportSize(PHONE);
  await visit(page, "tr");
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, "share", { configurable: true, value: undefined });
  });
  const games = GAMES_COPY.tr;
  const copy = PL_HISTORY_COPY.tr;
  const scriptErrors: string[] = [];
  page.on("pageerror", (error) => scriptErrors.push(String(error)));
  // The history bank is a file of its own: only the game asks for it.
  const scripts: string[] = [];
  page.on("response", async (response) => {
    if (response.request().resourceType() !== "script" || !response.ok()) return;
    scripts.push(await response.text().catch(() => ""));
  });
  const withBank = () =>
    scripts.filter((script) => script.includes(historyBank.questions[0]!.id)).length;
  const inCategory = (category: string) =>
    historyBank.questions.filter((entry) => entry.category === category);

  await page.goto("/games");
  const board = page.getByRole("region", { name: games.historyName });
  await expect(board.getByRole("heading", { level: 2, name: games.historyName })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(withBank()).toBe(0);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the games page").toEqual([]);

  await startOf(page, "tr", "historyName").click();
  await expect(page).toHaveURL("/games/pl-history");
  await expect(page.getByRole("heading", { level: 1, name: games.historyName })).toBeVisible();
  await expect.poll(withBank).toBe(1);

  // The categories: the bank's size on the board, six tiles with their counts, the mixed round.
  const ask = page.getByRole("heading", { level: 2, name: copy.pickCategory });
  await expect(ask).toBeVisible();
  await expect(page.getByText(copy.lede)).toBeVisible();
  await expect(page.locator("main section").first()).toContainText(
    `${historyBank.questions.length} ${copy.questionsWord}`,
  );
  const tiles = page.locator("main ul").getByRole("button");
  await expect(tiles).toHaveText(
    HISTORY_CATEGORIES.map(
      (category) =>
        new RegExp(
          `^${copy.categories[category].name}\\s*${copy.categories[category].line}\\s*${copy.questionCount(inCategory(category).length)}$`,
        ),
    ),
  );
  await expect(page.getByRole("button", { name: new RegExp(`^${copy.mixed}`) })).toBeVisible();
  await expect(page.getByRole("timer")).toHaveCount(0);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the categories").toEqual([]);

  // A round of one category: ten of its questions, the first answered wrong, the rest right.
  const category = "managers";
  await tiles.filter({ hasText: copy.categories[category].name }).click();
  await expect(question(page)).toBeFocused();
  expect(await steps(page)).toEqual(["now", ...Array.from({ length: 9 }, () => "ahead")]);
  const asked: string[] = [];
  for (let turn = 0; turn < 10; turn += 1) {
    await expect(page.getByText(games.questionOf(turn + 1, 10))).toBeAttached();
    const id = await question(page).getAttribute("data-quiz-question");
    const open = historyBank.questions.find((entry) => entry.id === id);
    expect(open, `the bank holds ${id}`).toBeDefined();
    asked.push(open!.id);
    expect(open!.category).toBe(category);
    await expect(question(page)).toHaveText(open!.tr.question);
    await expect(page.locator("main section").first()).toContainText(
      copy.categories[category].name,
    );
    const clues = page.getByRole("list", { name: games.cluesLabel }).getByRole("listitem");
    await expect(clues).toHaveText("clues" in open!.tr ? open!.tr.clues : []);
    await expect(options(page, "tr")).toHaveCount(open!.tr.options.length);
    if (turn === 0) {
      await expectNoSidewaysOverflow(page);
      expect(await blocking(page), "a question").toEqual([]);
    }
    const right = open!.tr.options[open!.answer]!;
    const wanted =
      turn === 0 ? open!.tr.options.find((_, place) => place !== open!.answer)! : right;
    await option(page, "tr", wanted).click();
    await expect(said(page)).toHaveText(turn === 0 ? games.wrong(right) : games.right);
    await expect(option(page, "tr", right)).toHaveAttribute("data-state", "good");
    const onward = page.getByRole("button", { name: turn === 9 ? games.seeResult : games.next });
    await expect(onward).toBeFocused();
    await expect(onward).toBeInViewport();
    await onward.click();
  }
  expect(new Set(asked).size).toBe(10);

  // The result: the score, its title, the category it was played in, and the ways on.
  const score = page.locator("[data-quiz-score]");
  await expect(score).toHaveText("9/10");
  await expect(score).toBeFocused();
  await expect(page.getByText(games.fullTime)).toBeVisible();
  await expect(page.getByText(copy.categories[category].name, { exact: true })).toBeVisible();
  await expect(page.getByText(games.ranks.triple).first()).toBeVisible();
  await expect(page.getByText(`${games.best} 9/10`)).toBeVisible();
  expect(await steps(page)).toEqual(["wrong", ...Array.from({ length: 9 }, () => "right")]);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the result").toEqual([]);

  // Paylaş copies a line that names the game and the category.
  await page.getByRole("button", { name: games.share }).click();
  await expect(page.getByRole("button", { name: games.copied })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    copy.shareText(copy.categories[category].name, 9, 10, games.ranks.triple),
  );

  // Tekrar oyna stays in the category, with other questions.
  await page.getByRole("button", { name: games.playAgain }).click();
  await expect(question(page)).toBeFocused();
  const again = await question(page).getAttribute("data-quiz-question");
  expect(asked).not.toContain(again);
  expect(inCategory(category).map((entry) => entry.id)).toContain(again);

  // Left half-way, the game's own memory holds what was shown, and the quiz's holds nothing.
  expect(
    await page.evaluate(() => JSON.parse(localStorage.getItem("squadopt.plHistory.seen") ?? "[]")),
  ).toEqual([...asked, again]);
  expect(await page.evaluate(() => localStorage.getItem("squadopt.plQuiz.seen"))).toBeNull();

  // The page opened again shows the categories; on the narrowest phone, by day and at night,
  // they and a mixed round's question read with nothing past the edge.
  await page.setViewportSize({ width: 320, height: 640 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await page.goto("/games/pl-history");
    await expect(ask).toBeVisible();
    await expect(tiles).toHaveCount(6);
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), `the categories, ${colorScheme}`).toEqual([]);
    await page.getByRole("button", { name: new RegExp(`^${copy.mixed}`) }).click();
    await expect(question(page)).toBeFocused();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), `a mixed question, ${colorScheme}`).toEqual([]);
  }

  // From a result, Kategori değiştir leads back to the categories.
  for (let turn = 0; turn < 10; turn += 1) {
    await expect(page.getByText(games.questionOf(turn + 1, 10))).toBeAttached();
    await options(page, "tr").first().click();
    await page.getByRole("button", { name: turn === 9 ? games.seeResult : games.next }).click();
  }
  await expect(page.getByText(copy.mixed, { exact: true })).toBeVisible();
  await expectNoSidewaysOverflow(page);
  await page.getByRole("button", { name: copy.changeCategory }).click();
  await expect(ask).toBeFocused();
  await expect(tiles).toHaveCount(6);

  await page.getByRole("link", { name: games.back }).click();
  await expect(page).toHaveURL("/games");
  expect(scriptErrors).toEqual([]);
});

const squadBank = readSquadBank(squadFile);

/** The page's first squad of KAÇ PUAN?, opened at its own address. */
async function openPoints(page: Page) {
  await page.goto("/games/how-many-points");
  await expect(page.locator("[data-squad]")).toBeVisible();
  await expect(page.locator("[data-player]")).toHaveCount(11);
}

/** The shipped squad that is open on the page. */
async function openSquad(page: Page) {
  const id = await page.locator("[data-squad]").getAttribute("data-squad");
  const found = squadBank.squads.find((squad) => squad.id === id);
  expect(found, `the bank holds ${id}`).toBeDefined();
  return found!;
}

/** A guess `miss` points from a total, on whichever side the slider still reaches. */
const offBy = (total: number, miss: number) => (total + miss <= 120 ? total + miss : total - miss);

test("a visitor plays a round of KAÇ PUAN? on a phone: five squads guessed, the points opening, the result", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.setViewportSize(PHONE);
  await visit(page, "tr");
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, "share", { configurable: true, value: undefined });
  });
  const games = GAMES_COPY.tr;
  const copy = SQUAD_POINTS_COPY.tr;
  const scriptErrors: string[] = [];
  page.on("pageerror", (error) => scriptErrors.push(String(error)));
  // The squad bank is a file of its own: only the game asks for it.
  const scripts: string[] = [];
  page.on("response", async (response) => {
    if (response.request().resourceType() !== "script" || !response.ok()) return;
    scripts.push(await response.text().catch(() => ""));
  });
  const withSquads = () =>
    scripts.filter((script) => script.includes(squadBank.squads[0]!.id)).length;

  await page.goto("/games");
  const board = page.getByRole("region", { name: games.pointsName });
  await expect(board.getByRole("heading", { level: 2, name: games.pointsName })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(withSquads()).toBe(0);
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the games page").toEqual([]);

  await startOf(page, "tr", "pointsName").click();
  await expect(page).toHaveURL("/games/how-many-points");
  await expect(page.getByRole("heading", { level: 1, name: games.pointsName })).toBeVisible();
  await expect.poll(withSquads).toBe(1);

  const head = page.locator("[data-squad]");
  const slider = page.getByRole("slider");
  const names = page.locator("[data-player] b");
  const badges = page.locator("[data-player] strong");
  const digits = page.locator("[data-squad-guess] b");
  const segments = () =>
    page
      .locator("main ol")
      .first()
      .locator("li")
      .evaluateAll((items) => items.map((item) => item.getAttribute("data-step")));

  /** Plays a round, each guess the given miss away from the squad's total. Returns its squads and guesses. */
  const playRound = async (misses: readonly number[], inspect: boolean) => {
    const seen = [];
    const guesses: number[] = [];
    let earned = 0;
    for (let turn = 0; turn < 5; turn += 1) {
      await expect(head).toContainText(copy.squadOf(turn + 1, 5));
      const squad = await openSquad(page);
      seen.push(squad);
      const actual = squadTotal(squad);
      const miss = misses[turn]!;
      const guess = offBy(actual, miss);
      guesses.push(guess);
      // The eleven by name, forwards first, with the gameweek and the formation, and no points.
      await expect(head).toContainText(copy.gameweek(squad.gw));
      await expect(head).toContainText(squad.formation);
      await expect(names).toHaveText(squad.players.map((player) => player.name));
      // Under each name the club his club met that gameweek, after a house or a plane for where.
      await expect(page.locator("[data-player] [data-versus]")).toHaveText(
        squad.players.map((player) => player.opponents.map(({ club }) => club).join("")),
      );
      expect(
        await page
          .locator("[data-player] [data-versus] [data-venue]")
          .evaluateAll((matches) => matches.map((match) => match.getAttribute("data-venue"))),
      ).toEqual(
        squad.players.flatMap((player) =>
          player.opponents.map(({ home }) => (home ? "home" : "away")),
        ),
      );
      await expect(badges).toHaveCount(0);
      await expect(page.locator("[data-squad-actual]")).toHaveCount(0);
      await expect(slider).toHaveValue("60");
      await expect(slider).toHaveAccessibleName(copy.ask(squad.gw));
      if (inspect && turn === 0) {
        await expect(head).toBeFocused();
        expect(await segments()).toEqual(["now", "ahead", "ahead", "ahead", "ahead"]);
        await expectNoSidewaysOverflow(page);
        expect(await blocking(page), "a squad").toEqual([]);
        // The slider takes the guess near, an arrow key and the plus button a point each, and
        // Enter on the slider locks it.
        await slider.fill(String(guess - 2));
        await expect(digits).toHaveText(String(guess - 2));
        await slider.press("ArrowRight");
        await expect(digits).toHaveText(String(guess - 1));
        await page.getByRole("button", { name: copy.more }).click();
        await expect(digits).toHaveText(String(guess));
        await page.getByRole("button", { name: copy.fewer }).click();
        await page.getByRole("button", { name: copy.more }).click();
        await expect(slider).toHaveValue(String(guess));
        await slider.press("Enter");
      } else {
        await slider.fill(String(guess));
        await expect(digits).toHaveText(String(guess));
        await page.getByRole("button", { name: copy.lock, exact: true }).click();
      }
      // Every shirt carries its points, the captain's doubled, and the real total stands
      // beside the guess with what it earned.
      const points = earnedFor(miss);
      earned += points;
      await expect(badges).toHaveText(
        squad.players.map((_, place) => String(shownPoints(squad, place))),
      );
      await expect(page.locator("[data-squad-actual]")).toHaveText(String(actual));
      await expect(page.locator("[data-squad-verdict]")).toContainText(
        miss === 0 ? copy.exact : copy.missed(miss),
      );
      await expect(page.locator("[data-squad-verdict] em")).toHaveText(copy.earnedPill(points));
      await expect(said(page)).toHaveText(
        miss === 0 ? copy.saidExact(actual, points) : copy.saidMiss(actual, guess, miss, points),
      );
      await expect(page.locator("main").getByText(copy.pointsSoFar(earned)).first()).toBeVisible();
      await expect(slider).toHaveCount(0);
      const onward = page.getByRole("button", { name: turn === 4 ? copy.seeResult : copy.next });
      await expect(onward).toBeFocused();
      await expect(onward).toBeInViewport();
      if (inspect && turn === 0) {
        expect(await page.locator("[data-player][data-top]").count()).toBeGreaterThan(0);
        await expectNoSidewaysOverflow(page);
        expect(await blocking(page), "an opened squad").toEqual([]);
      }
      await onward.click();
    }
    return { squads: seen, guesses };
  };

  // 8, 0, 2, 5 and 17 points off: 2 + 10 + 8 + 5 + 0.
  const misses = [8, 0, 2, 5, 17];
  const first = await playRound(misses, true);
  expect(new Set(first.squads.map((squad) => squad.id)).size).toBe(5);
  // A round takes one squad a gameweek.
  expect(new Set(first.squads.map((squad) => squad.gw)).size).toBe(5);
  const score = page.locator("[data-squad-score]");
  await expect(score).toHaveText("25/50");
  await expect(score).toBeFocused();
  await expect(page.getByText(games.fullTime)).toBeVisible();
  const verdicts = misses.map(verdictFor);
  expect(await segments()).toEqual(verdicts);
  expect(verdicts).toEqual(["near", "close", "close", "near", "far"]);
  await expect(page.getByText(copy.averageMiss("6,4"))).toBeVisible();
  await expect(page.getByRole("list", { name: copy.recapLabel }).getByRole("listitem")).toHaveText(
    first.squads.map(
      (squad, turn) =>
        `${copy.gameweek(squad.gw)}${copy.actual} ${squadTotal(squad)} · ${copy.yours} ${first.guesses[turn]}`,
    ),
  );
  await expectNoSidewaysOverflow(page);
  expect(await blocking(page), "the result").toEqual([]);

  // Paylaş copies the round as one line with a square a squad, the address under it.
  await page.getByRole("button", { name: games.share }).click();
  await expect(page.getByRole("button", { name: games.copied })).toBeVisible();
  // A Windows clipboard hands a line break back as two characters.
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.replace(/\r\n/g, "\n")).toBe(pointsShareLine(copy.shareName, 25, 50, verdicts));
  expect(copied).toContain("Kaç Puan? · 25/50 · 🟨🟩🟩🟨🟥");

  // A second round shows five other squads.
  await page.getByRole("button", { name: games.playAgain }).click();
  const again = await playRound([1, 1, 1, 1, 1], false);
  expect(again.squads.filter((squad) => first.squads.includes(squad))).toEqual([]);
  await expect(score).toHaveText("40/50");
  expect(
    await page.evaluate(() =>
      JSON.parse(localStorage.getItem("squadopt.squadPoints.seen") ?? "[]"),
    ),
  ).toHaveLength(10);

  await page.getByRole("link", { name: games.back }).click();
  await expect(page).toHaveURL("/games");
  expect(scriptErrors).toEqual([]);
});

for (const [palette, colorScheme] of [
  ["day", "light"],
  ["night", "dark"],
] as const) {
  test(`KAÇ PUAN? reads in the ${palette} palette on a 320 px phone: eleven names on the pitch, nothing past the edge`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.emulateMedia({ colorScheme });
    await visit(page, "tr");
    const copy = SQUAD_POINTS_COPY.tr;
    await page.goto("/games");
    await expect(page.getByRole("region", { name: GAMES_COPY.tr.pointsName })).toBeVisible();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the games page").toEqual([]);
    await openPoints(page);
    const squad = await openSquad(page);
    // Every player stands inside the pitch, his whole name in the page whatever is cut on it.
    await expect(page.locator("[data-player] b")).toHaveText(
      squad.players.map((player) => player.name),
    );
    const outside = await page.locator("[data-player]").evaluateAll((items) => {
      const pitch = items[0]!.closest("section")!.getBoundingClientRect();
      return items.filter((item) => {
        const box = item.getBoundingClientRect();
        const plate = item.querySelector("b")!.getBoundingClientRect();
        const met = item.querySelector("[data-versus]")!;
        const versus = met.getBoundingClientRect();
        return (
          box.left < pitch.left ||
          box.right > pitch.right ||
          plate.width > box.width + 0.5 ||
          versus.width > box.width + 0.5 ||
          // The other club and where are short enough never to be cut.
          met.scrollWidth > met.clientWidth
        );
      }).length;
    });
    expect(outside).toBe(0);
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "a squad").toEqual([]);
    await page.getByRole("button", { name: copy.lock, exact: true }).click();
    // The way on is brought into view on a short screen.
    await expect(page.getByRole("button", { name: copy.next })).toBeInViewport();
    await expect(page.locator("[data-squad-actual]")).toHaveText(String(squadTotal(squad)));
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "an opened squad").toEqual([]);
    for (let turn = 0; turn < 5; turn += 1) {
      if (turn > 0) await page.getByRole("button", { name: copy.lock, exact: true }).click();
      await page.getByRole("button", { name: turn === 4 ? copy.seeResult : copy.next }).click();
    }
    await expect(page.locator("[data-squad-score]")).toBeVisible();
    await expectNoSidewaysOverflow(page);
    expect(await blocking(page), "the result").toEqual([]);
  });
}

test("with motion turned down the points of KAÇ PUAN? open at once, and nothing is animated", async ({
  page,
}) => {
  await page.setViewportSize(PHONE);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await visit(page, "tr");
  await openPoints(page);
  const squad = await openSquad(page);
  await page.getByRole("button", { name: SQUAD_POINTS_COPY.tr.lock, exact: true }).click();
  // No count on the way: the real total is there with the click.
  expect(await page.locator("[data-squad-actual]").innerText()).toBe(String(squadTotal(squad)));
  await expect(page.locator("[data-player] strong")).toHaveCount(11);
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
});

test("the keyboard plays a squad of KAÇ PUAN? without the slider: arrows move the guess, Enter locks and goes on", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await visit(page, "tr");
  const copy = SQUAD_POINTS_COPY.tr;
  await openPoints(page);
  // The address was loaded cold, so the first squad takes no focus.
  await expect(page.locator("body")).toBeFocused();
  const first = await openSquad(page);
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("+");
  await expect(page.locator("[data-squad-guess] b")).toHaveText("62");
  await page.keyboard.press("Enter");
  await expect(page.locator("[data-squad-actual]")).toHaveText(String(squadTotal(first)));
  await expect(page.getByRole("button", { name: copy.next })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("[data-squad]")).toContainText(copy.squadOf(2, 5));
  await expect(page.locator("[data-squad]")).toBeFocused();
  expect((await openSquad(page)).id).not.toBe(first.id);
  // On a desktop the page keeps to a narrow column.
  const column = await page
    .locator("[data-squad]")
    .evaluate((line) => line.closest("section")!.getBoundingClientRect().width);
  expect(column).toBeLessThanOrEqual(560);
  await expectNoSidewaysOverflow(page);
});

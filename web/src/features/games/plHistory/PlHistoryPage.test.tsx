/**
 * PL TARİHİ as a visitor plays it: the bank loading and failing, the category screen, a round
 * of one category and a mixed one, the result with its category and its way back, and what
 * the device remembers. A round itself is the quiz's (`plQuiz/PlQuizPage.test.tsx` holds its
 * clock, keys and marking); here it is held to this game's questions, words and memory.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import { sampleHistoryBank } from "../../../testSupport/historyBank";
import { GAMES_COPY } from "../gamesCopy";
import {
  BEST_STORAGE_KEY as QUIZ_BEST_KEY,
  SEEN_STORAGE_KEY as QUIZ_SEEN_KEY,
} from "../plQuiz/quizStorage";
import type { ShareBrowser } from "../plQuiz/shareResult";
import type { HistoryBank, HistoryQuestion } from "./historyBank";
import { HISTORY_CATEGORIES, type HistoryCategory, type HistoryPick } from "./historyRules";
import { BEST_STORAGE_KEY, SEEN_STORAGE_KEY } from "./historyStorage";
import { PL_HISTORY_COPY } from "./plHistoryCopy";
import { PlHistoryPage } from "./PlHistoryPage";

const TR = PL_HISTORY_COPY.tr;
const GAMES = GAMES_COPY.tr;

beforeEach(() => {
  vi.useFakeTimers();
  window.localStorage.clear();
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

/** Lets a promise the page waits on answer, and the page draw what it brought. */
const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(0)));

interface Mounted {
  bank: HistoryBank;
  language: Language;
}

async function mount({
  language = "tr",
  bank = sampleHistoryBank(30),
  load,
  browser,
}: {
  language?: Language;
  bank?: HistoryBank;
  load?: () => Promise<HistoryBank>;
  browser?: ShareBrowser;
} = {}): Promise<Mounted> {
  const read = load ?? (() => Promise.resolve(bank));
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/games/pl-history"]}>
        <main tabIndex={-1}>
          <PlHistoryPage load={read} browser={browser} />
        </main>
      </MemoryRouter>
    </LanguageProvider>,
  );
  screen.getByRole("main").focus();
  await settle();
  return { bank, language };
}

const tiles = () => [...document.querySelectorAll<HTMLButtonElement>(".tiles button")];
const choose = (pick: HistoryPick) =>
  fireEvent.click(document.querySelector(`[data-history-category="${pick}"]`)!);
const questionWords = () => document.querySelector<HTMLElement>(".question");
const optionButtons = () =>
  within(screen.getByRole("list", { name: /Şıklar|Options/ })).getAllByRole("button");
const optionWords = (button: HTMLElement) => button.querySelector(".optionText")!.textContent;
const seen = () => JSON.parse(window.localStorage.getItem(SEEN_STORAGE_KEY) ?? "[]") as string[];

/** The bank's question that is open on the page. */
function openQuestion({ bank, language }: Mounted): HistoryQuestion {
  const words = questionWords()!.textContent;
  return bank.questions.find((question) => question[language].question === words)!;
}

function pick(game: Mounted, right: boolean) {
  const question = openQuestion(game);
  const answer = question[game.language].options[question.answer]!;
  fireEvent.click(optionButtons().find((option) => (optionWords(option) === answer) === right)!);
}

const goOn = () =>
  fireEvent.click(
    screen.getByRole("button", { name: /Sonraki soru|Sonucu gör|Next question|See result/ }),
  );

/** Plays a whole round with the first `score` questions right; returns the questions asked. */
function playRound(game: Mounted, score: number): HistoryQuestion[] {
  const asked: HistoryQuestion[] = [];
  for (let turn = 0; turn < 10; turn += 1) {
    asked.push(openQuestion(game));
    pick(game, turn < score);
    goOn();
  }
  return asked;
}

describe("PL TARİHİ's page while the bank is read", () => {
  it("shows the loading state, then the categories", async () => {
    let answer: (bank: HistoryBank) => void = () => undefined;
    const load = vi.fn(() => new Promise<HistoryBank>((resolve) => (answer = resolve)));
    await mount({ load });
    expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
    expect(tiles()).toHaveLength(0);
    answer(sampleHistoryBank());
    await settle();
    expect(screen.getByRole("heading", { level: 1, name: GAMES.historyName })).toBeInTheDocument();
    expect(tiles()).toHaveLength(6);
    expect(load).toHaveBeenCalledTimes(1);
    // The page was just opened: focus stays where the site put it.
    expect(screen.getByRole("main")).toHaveFocus();
  });

  it.each(["tr", "en"] as const)(
    "says a bank that cannot be read and reads it again on request, in %s",
    async (language) => {
      const copy = GAMES_COPY[language];
      const load = vi
        .fn<() => Promise<HistoryBank>>()
        .mockRejectedValueOnce(new Error("the chunk did not load"))
        .mockResolvedValue(sampleHistoryBank());
      await mount({ load, language });
      expect(screen.getByRole("heading", { level: 1, name: copy.loadFailed })).toBeInTheDocument();
      expect(tiles()).toHaveLength(0);
      fireEvent.click(screen.getByRole("button", { name: copy.retry }));
      await settle();
      expect(load).toHaveBeenCalledTimes(2);
      expect(screen.queryByText(copy.loadFailed)).toBeNull();
      expect(tiles()).toHaveLength(6);
    },
  );
});

describe.each(["tr", "en"] as const)("the category screen in %s", (language) => {
  const copy = PL_HISTORY_COPY[language];
  const games = GAMES_COPY[language];

  it("shows the bank's size on its board, six categories with their counts, and the mixed round", async () => {
    // Uneven counts, so each tile is seen to carry its own.
    const bank = sampleHistoryBank(12);
    const even = bank.questions.filter((question) => question.category !== "transfers");
    const more = sampleHistoryBank(17).questions.filter(
      (question) => question.category === "transfers",
    );
    await mount({ language, bank: { questions: [...even, ...more] } });

    expect(screen.getByRole("link", { name: games.back })).toHaveAttribute("href", "/games");
    expect(screen.getByRole("heading", { level: 1, name: games.historyName })).toBeInTheDocument();
    // No round is on, so the top row carries no score.
    expect(document.querySelector(".score")).toHaveTextContent("");
    const board = document.querySelector(".board")!;
    expect(board.querySelector(".tag")).toHaveTextContent(copy.since);
    expect(board.querySelector(".led")).toHaveTextContent(`77 ${copy.questionsWord}`);
    expect(within(board as HTMLElement).getByText(copy.lede)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: copy.pickCategory })).toBeInTheDocument();

    expect(tiles().map((tile) => [...tile.children].map((part) => part.textContent))).toEqual(
      HISTORY_CATEGORIES.map((category) => [
        copy.categories[category].name,
        copy.categories[category].line,
        copy.questionCount(category === "transfers" ? 17 : 12),
      ]),
    );
    for (const tile of tiles()) expect(tile).toHaveAttribute("type", "button");
    const mixed = screen.getByRole("button", { name: new RegExp(`^${copy.mixed}`) });
    expect([...mixed.children].map((part) => part.textContent)).toEqual([
      copy.mixed,
      copy.mixedLine(10),
    ]);
    // Nothing of a round is on the page yet.
    expect(questionWords()).toBeNull();
    expect(screen.queryByRole("timer")).toBeNull();
  });

  it.each(HISTORY_CATEGORIES)(
    "starts a round of %s with that category's questions",
    async (category) => {
      const game = await mount({ language });
      choose(category);
      expect(questionWords()).toHaveFocus();
      expect(tiles()).toHaveLength(0);
      expect(
        screen.getByRole("heading", { level: 1, name: games.historyName }),
      ).toBeInTheDocument();
      expect(screen.getByText(games.rightCount(0))).toBeInTheDocument();
      for (let turn = 0; turn < 10; turn += 1) {
        const question = openQuestion(game);
        expect(question.category).toBe(category);
        expect(screen.getByText(games.questionOf(turn + 1, 10))).toBeInTheDocument();
        expect(document.querySelector(".board .tag")).toHaveTextContent(
          copy.categories[category].name,
        );
        expect(screen.getByRole("timer")).toHaveTextContent("15");
        if (question.format === "who") {
          const clues = within(screen.getByRole("list", { name: games.cluesLabel }));
          expect(clues.getAllByRole("listitem").map((clue) => clue.textContent)).toEqual(
            question[language].clues,
          );
        } else {
          expect(screen.queryByRole("list", { name: games.cluesLabel })).toBeNull();
        }
        pick(game, turn < 7);
        goOn();
      }
      expect(document.querySelector(".big")).toHaveTextContent("7/10");
      expect(document.querySelector(".big")).toHaveFocus();
      expect(document.querySelector(".final .tag")).toHaveTextContent(games.fullTime);
      expect(document.querySelector(".final .note")).toHaveTextContent(
        copy.categories[category].name,
      );
      expect(document.querySelector(".rank")).toHaveTextContent(games.ranks.captain);
      expect(document.querySelector(".best")).toHaveTextContent(`${games.best} 7/10`);
    },
  );
});

describe("a round of PL TARİHİ", () => {
  it("plays the same category again with ten other questions", async () => {
    const game = await mount();
    choose("managers");
    const first = playRound(game, 6);
    fireEvent.click(screen.getByRole("button", { name: GAMES.playAgain }));
    expect(questionWords()).toHaveFocus();
    expect(screen.getByText(GAMES.questionOf(1, 10))).toBeInTheDocument();
    expect(screen.getByText(GAMES.rightCount(0))).toBeInTheDocument();
    const second = playRound(game, 9);
    expect(new Set(second.map((question) => question.category))).toEqual(new Set(["managers"]));
    expect(second.filter((question) => first.includes(question))).toEqual([]);
    expect(document.querySelector(".final .note")).toHaveTextContent(TR.categories.managers.name);
    expect(document.querySelector(".best")).toHaveTextContent(`${GAMES.best} 9/10`);
  });

  it("goes back to the categories from the result, and on to a round of another", async () => {
    const game = await mount();
    choose("players");
    playRound(game, 4);
    const change = screen.getByRole("button", { name: TR.changeCategory });
    // The result's ways on: again, another category, share.
    expect(
      [...document.querySelectorAll(".final ~ button")].map((button) => button.textContent),
    ).toEqual([GAMES.playAgain, TR.changeCategory, GAMES.share]);
    fireEvent.click(change);
    expect(document.querySelector(".final")).toBeNull();
    expect(questionWords()).toBeNull();
    expect(tiles()).toHaveLength(6);
    // Back on the screen, focus is on its question.
    expect(screen.getByRole("heading", { level: 2, name: TR.pickCategory })).toHaveFocus();
    expect(document.querySelector(".score")).toHaveTextContent("");

    choose("clubs");
    expect(questionWords()).toHaveFocus();
    expect(screen.getByText(GAMES.rightCount(0))).toBeInTheDocument();
    const asked = playRound(game, 10);
    expect(new Set(asked.map((question) => question.category))).toEqual(new Set(["clubs"]));
    expect(document.querySelector(".final .note")).toHaveTextContent(TR.categories.clubs.name);
  });

  it("draws a mixed round from every category, and names it on the result", async () => {
    const game = await mount();
    choose("mixed");
    const tags = new Set<string>();
    const asked: HistoryQuestion[] = [];
    for (let turn = 0; turn < 10; turn += 1) {
      const question = openQuestion(game);
      asked.push(question);
      // The board's tag is the open question's own category.
      expect(document.querySelector(".board .tag")).toHaveTextContent(
        TR.categories[question.category].name,
      );
      tags.add(document.querySelector(".board .tag")!.textContent);
      pick(game, true);
      goOn();
    }
    expect(tags.size).toBe(6);
    const perCategory = HISTORY_CATEGORIES.map(
      (category) => asked.filter((question) => question.category === category).length,
    );
    expect(perCategory.sort()).toEqual([1, 1, 2, 2, 2, 2]);
    expect(document.querySelector(".big")).toHaveTextContent("10/10");
    expect(document.querySelector(".final .note")).toHaveTextContent(TR.mixed);
    // Again is another mixed round.
    fireEvent.click(screen.getByRole("button", { name: GAMES.playAgain }));
    const again = playRound(game, 0);
    expect(new Set(again.map((question) => question.category)).size).toBe(6);
    expect(again.filter((question) => asked.includes(question))).toEqual([]);
  });

  it("takes the quiz's keys: a digit or a letter picks, Enter goes on", async () => {
    const game = await mount();
    choose("champions");
    const first = openQuestion(game);
    fireEvent.keyDown(document, { key: "Enter" });
    expect(openQuestion(game)).toBe(first);
    fireEvent.keyDown(document, { key: "1" });
    expect(optionButtons()[0]!.getAttribute("data-state")).toMatch(/^(good|bad)$/);
    fireEvent.keyDown(document, { key: "Enter" });
    expect(screen.getByText(GAMES.questionOf(2, 10))).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "b" });
    expect(optionButtons()[1]!.getAttribute("data-state")).toMatch(/^(good|bad)$/);
  });

  it("counts a question nobody answers as wrong when its fifteen seconds run out", async () => {
    const game = await mount();
    choose("matches");
    const question = openQuestion(game);
    act(() => void vi.advanceTimersByTime(15_000));
    expect(screen.getByRole("timer")).toHaveTextContent("0");
    expect(
      screen
        .getAllByRole("status")
        .map((line) => line.textContent)
        .join(""),
    ).toBe(GAMES.timeUp(question.tr.options[question.answer]!));
  });
});

describe("the result shared", () => {
  it.each([
    [
      "tr",
      "transfers",
      "PL TARİHİ, Transferler: 7/10, Kaptan. squadopt.mymandev.com/games/pl-history",
    ],
    ["tr", "mixed", "PL TARİHİ, Karışık: 7/10, Kaptan. squadopt.mymandev.com/games/pl-history"],
    ["en", "players", "PL HISTORY, Players: 7/10, Captain. squadopt.mymandev.com/games/pl-history"],
    ["en", "mixed", "PL HISTORY, Mixed: 7/10, Captain. squadopt.mymandev.com/games/pl-history"],
  ] as [Language, HistoryPick, string][])(
    "names the game and the category, in %s for %s",
    async (language, played, line) => {
      const share = vi.fn(() => Promise.resolve());
      const game = await mount({ language, browser: { share } });
      choose(played);
      playRound(game, 7);
      fireEvent.click(screen.getByRole("button", { name: GAMES_COPY[language].share }));
      await settle();
      expect(share).toHaveBeenCalledWith({ text: line });
    },
  );

  it("copies the line where there is no share sheet, and says so for a moment", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    const game = await mount({ browser: { clipboard: { writeText } } });
    choose("clubs");
    playRound(game, 10);
    fireEvent.click(screen.getByRole("button", { name: GAMES.share }));
    await settle();
    expect(writeText).toHaveBeenCalledWith(
      "PL TARİHİ, Kulüpler: 10/10, Triple Captain. squadopt.mymandev.com/games/pl-history",
    );
    expect(screen.getByRole("button", { name: GAMES.copied })).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(2000));
    expect(screen.getByRole("button", { name: GAMES.share })).toBeInTheDocument();
  });
});

describe("what the device remembers of PL TARİHİ", () => {
  const idsOf = (bank: HistoryBank, category: HistoryCategory) =>
    bank.questions.filter((question) => question.category === category).map(({ id }) => id);

  it("keeps its seen questions and its best score under its own keys, apart from the quiz's", async () => {
    expect(SEEN_STORAGE_KEY).toBe("squadopt.plHistory.seen");
    expect(BEST_STORAGE_KEY).toBe("squadopt.plHistory.best");
    window.localStorage.setItem(QUIZ_SEEN_KEY, '["q0001"]');
    window.localStorage.setItem(QUIZ_BEST_KEY, "9");
    const game = await mount();
    // The categories alone show no question, so nothing is seen yet.
    expect(seen()).toEqual([]);
    choose("players");
    expect(seen()).toEqual([openQuestion(game).id]);
    const asked = playRound(game, 6);
    expect(seen()).toEqual(asked.map((question) => question.id));
    expect(window.localStorage.getItem(BEST_STORAGE_KEY)).toBe("6");
    // The quiz's best is not this game's, and neither is touched by it.
    expect(document.querySelector(".best")).toHaveTextContent(`${GAMES.best} 6/10`);
    expect(window.localStorage.getItem(QUIZ_SEEN_KEY)).toBe('["q0001"]');
    expect(window.localStorage.getItem(QUIZ_BEST_KEY)).toBe("9");
  });

  it("asks only unseen questions of a category until it has been through, then starts it over", async () => {
    const bank = sampleHistoryBank(30);
    const game = await mount({ bank });
    choose("matches");
    const asked: string[] = [];
    for (let round = 0; round < 3; round += 1) {
      asked.push(...playRound(game, 10).map((question) => question.id));
      expect(seen()).toHaveLength((round + 1) * 10);
      fireEvent.click(screen.getByRole("button", { name: GAMES.playAgain }));
    }
    expect([...asked].sort()).toEqual(idsOf(bank, "matches").sort());
    // The fourth round starts the category over: only its first question is seen again.
    expect(seen()).toEqual([openQuestion(game).id]);
  });

  it("keeps what the other categories have seen when one starts over", async () => {
    const bank = sampleHistoryBank(30);
    const clubs = idsOf(bank, "clubs").slice(0, 4);
    const transfers = idsOf(bank, "transfers").slice(0, 25);
    window.localStorage.setItem(SEEN_STORAGE_KEY, JSON.stringify([...clubs, ...transfers, "gone"]));
    const game = await mount({ bank });
    choose("transfers");
    // Transfers had too few unseen, so it started over; what clubs had seen is kept.
    expect(seen()).toEqual([...clubs, openQuestion(game).id]);
    playRound(game, 10);
    // A round of another category adds to it, and never asks what was seen there.
    fireEvent.click(screen.getByRole("button", { name: TR.changeCategory }));
    choose("clubs");
    const asked = playRound(game, 10).map((question) => question.id);
    expect(asked.filter((id) => clubs.includes(id))).toEqual([]);
    expect(seen().slice(0, 4)).toEqual(clubs);
    expect(seen()).toHaveLength(24);
  });

  it("plays a whole round in a browser that refuses storage", async () => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    const game = await mount();
    choose("mixed");
    playRound(game, 8);
    expect(document.querySelector(".big")).toHaveTextContent("8/10");
    expect(document.querySelector(".best")).toHaveTextContent(`${GAMES.best} 8/10`);
    fireEvent.click(screen.getByRole("button", { name: TR.changeCategory }));
    expect(tiles()).toHaveLength(6);
  });
});

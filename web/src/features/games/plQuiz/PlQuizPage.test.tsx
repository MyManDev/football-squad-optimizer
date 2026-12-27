/**
 * PL QUIZ as a visitor plays it: the bank loading and failing, a question of every format,
 * the clock, the keys, what is said when a question locks, the result with its title, and
 * what the device remembers. The clock is faked, so no test waits fifteen seconds.
 */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import { sampleBank } from "../../../testSupport/quizBank";
import { GAMES_COPY } from "../gamesCopy";
import { PlQuizPage } from "./PlQuizPage";
import type { Question, QuestionBank } from "./questionBank";
import { BEST_STORAGE_KEY, SEEN_STORAGE_KEY } from "./quizStorage";
import type { RankKey } from "./rank";
import type { ShareBrowser } from "./shareResult";

const TR = GAMES_COPY.tr;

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
  Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
});

/** Lets a promise the page waits on answer, and the page draw what it brought. */
const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(0)));
const pass = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

interface Mounted {
  bank: QuestionBank;
  language: Language;
}

/**
 * The page as the shell holds it. `arrived` is a visitor who came from another page of the
 * site, whose focus the shell has put on the page; without it the address was loaded cold.
 */
async function mount({
  language = "tr",
  bank = sampleBank(),
  load,
  browser,
  arrived = true,
}: {
  language?: Language;
  bank?: QuestionBank;
  load?: () => Promise<QuestionBank>;
  browser?: ShareBrowser;
  arrived?: boolean;
} = {}): Promise<Mounted> {
  const read = load ?? (() => Promise.resolve(bank));
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/games/pl-quiz"]}>
        <main tabIndex={-1}>
          <PlQuizPage load={read} browser={browser} />
        </main>
      </MemoryRouter>
    </LanguageProvider>,
  );
  if (arrived) screen.getByRole("main").focus();
  await settle();
  return { bank, language };
}

const questionWords = () => document.querySelector<HTMLElement>(".question")!;
const optionButtons = () =>
  within(screen.getByRole("list", { name: /Şıklar|Options/ })).getAllByRole("button");
const optionWords = (button: HTMLElement) => button.querySelector(".optionText")!.textContent;
const states = () => optionButtons().map((button) => button.getAttribute("data-state"));
const steps = () =>
  [...document.querySelectorAll(".steps li")].map((step) => step.getAttribute("data-step"));
const said = () =>
  screen
    .getAllByRole("status")
    .map((line) => line.textContent)
    .join("");

/** The bank's question that is open on the page. */
function openQuestion({ bank, language }: Mounted): Question {
  const words = questionWords().textContent;
  return bank.questions.find((question) => question[language].question === words)!;
}

const rightAnswer = (game: Mounted) => {
  const question = openQuestion(game);
  return question[game.language].options[question.answer]!;
};

function pick(game: Mounted, right: boolean) {
  const answer = rightAnswer(game);
  const button = optionButtons().find((option) => (optionWords(option) === answer) === right)!;
  fireEvent.click(button);
}

const goOn = () =>
  fireEvent.click(
    screen.getByRole("button", { name: /Sonraki soru|Sonucu gör|Next question|See result/ }),
  );
const key = (name: string, target: Element | Document = document) =>
  fireEvent.keyDown(target, { key: name });

/** Plays a whole round with the first `score` questions answered right. */
function playRound(game: Mounted, score: number) {
  for (let turn = 0; turn < 10; turn += 1) {
    pick(game, turn < score);
    goOn();
  }
}

describe("PL QUIZ's page while the bank is read", () => {
  it("shows the loading state, then the first question", async () => {
    let answer: (bank: QuestionBank) => void = () => undefined;
    const load = vi.fn(() => new Promise<QuestionBank>((resolve) => (answer = resolve)));
    await mount({ load });
    expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
    expect(document.querySelector(".question")).toBeNull();
    answer(sampleBank());
    await settle();
    expect(screen.getByRole("heading", { level: 1, name: "PL QUIZ" })).toBeInTheDocument();
    expect(questionWords()).toHaveFocus();
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("takes no focus on a cold load, and focuses each question from the second on", async () => {
    const game = await mount({ arrived: false });
    expect(questionWords()).toBeInTheDocument();
    expect(document.body).toHaveFocus();
    pick(game, true);
    goOn();
    expect(questionWords()).toHaveFocus();
    // A new round is a step taken on the page, so its first question takes focus.
    for (let turn = 1; turn < 10; turn += 1) {
      pick(game, true);
      goOn();
    }
    fireEvent.click(screen.getByRole("button", { name: TR.playAgain }));
    expect(questionWords()).toHaveFocus();
  });

  it.each(["tr", "en"] as const)(
    "says a bank that cannot be read and reads it again on request, in %s",
    async (language) => {
      const copy = GAMES_COPY[language];
      const load = vi
        .fn<() => Promise<QuestionBank>>()
        .mockRejectedValueOnce(new Error("the chunk did not load"))
        .mockResolvedValue(sampleBank());
      await mount({ load, language });
      expect(screen.getByRole("heading", { level: 1, name: copy.loadFailed })).toBeInTheDocument();
      expect(document.querySelector(".question")).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: copy.retry }));
      await settle();
      expect(load).toHaveBeenCalledTimes(2);
      expect(screen.queryByText(copy.loadFailed)).toBeNull();
      expect(questionWords()).toBeInTheDocument();
    },
  );
});

describe.each(["tr", "en"] as const)("a round of PL QUIZ in %s", (language) => {
  const copy = GAMES_COPY[language];

  it("asks ten questions, each format drawn its own way, and ends on the result", async () => {
    const game = await mount({ language });
    const back = screen.getByRole("link", { name: copy.back });
    expect(back).toHaveAttribute("href", "/games");
    const formats = new Set<string>();
    for (let turn = 0; turn < 10; turn += 1) {
      const question = openQuestion(game);
      const words = question[language];
      formats.add(question.format);
      expect(screen.getByText(copy.questionOf(turn + 1, 10))).toBeInTheDocument();
      expect(document.querySelector(".led")).toHaveTextContent(
        `${copy.questionWord}${String(turn + 1).padStart(2, "0")}/10`,
      );
      expect(document.querySelector(".board .tag")).toHaveTextContent(
        copy.categories[question.category],
      );
      expect(screen.getByRole("timer")).toHaveTextContent("15");
      expect(screen.getByText(copy.rightCount(turn))).toBeInTheDocument();
      expect(steps()[turn]).toBe("now");

      const options = optionButtons();
      const list = screen.getByRole("list", { name: copy.optionsLabel });
      if (question.format === "true_false" || question.format === "versus") {
        // Two options in the order the bank wrote them; true and false side by side.
        expect(options.map(optionWords)).toEqual(words.options);
        expect(list).toHaveAttribute(
          "data-layout",
          question.format === "true_false" ? "pair" : "rows",
        );
      } else {
        expect(options).toHaveLength(4);
        expect(options.map(optionWords).sort()).toEqual([...words.options].sort());
        expect(list).toHaveAttribute("data-layout", "rows");
      }
      expect(options.map((option) => option.querySelector(".letter")!.textContent)).toEqual(
        ["A", "B", "C", "D"].slice(0, options.length),
      );
      if (question.format === "who") {
        const clues = within(screen.getByRole("list", { name: copy.cluesLabel }));
        expect(clues.getAllByRole("listitem").map((clue) => clue.textContent)).toEqual(words.clues);
      } else {
        expect(screen.queryByRole("list", { name: copy.cluesLabel })).toBeNull();
      }

      pick(game, true);
      expect(said()).toBe(copy.right);
      expect(steps()[turn]).toBe("right");
      const onward = screen.getByRole("button", { name: turn === 9 ? copy.seeResult : copy.next });
      expect(onward).toHaveFocus();
      fireEvent.click(onward);
    }
    expect(formats).toEqual(new Set(["choice", "true_false", "versus", "who", "odd_one_out"]));

    expect(document.querySelector(".final .tag")).toHaveTextContent(copy.fullTime);
    expect(document.querySelector(".big")).toHaveTextContent("10/10");
    expect(document.querySelector(".big")).toHaveFocus();
    expect(document.querySelector(".rank")).toHaveTextContent(copy.ranks.triple);
    expect(screen.getByText(copy.rightCount(10))).toBeInTheDocument();
    expect(document.querySelector(".best")).toHaveTextContent(`${copy.best} 10/10`);
    expect(steps()).toEqual(Array.from({ length: 10 }, () => "right"));
    expect(window.localStorage.getItem(BEST_STORAGE_KEY)).toBe("10");
    expect(screen.getByRole("button", { name: copy.playAgain })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.share })).toBeInTheDocument();
  });

  it("marks a wrong pick, shows the right answer and says both", async () => {
    const game = await mount({ language });
    const answer = rightAnswer(game);
    pick(game, false);
    const options = optionButtons();
    const marks = states();
    expect(marks.filter((state) => state === "bad")).toHaveLength(1);
    expect(optionWords(options[marks.indexOf("good")]!)).toBe(answer);
    expect(marks.filter((state) => state === "dim")).toHaveLength(options.length - 2);
    for (const option of options) expect(option).toHaveAttribute("aria-disabled", "true");
    expect(said()).toBe(copy.wrong(answer));
    expect(screen.getByText(copy.rightCount(0))).toBeInTheDocument();
    expect(steps()[0]).toBe("wrong");
    // The first pick stands.
    pick(game, true);
    expect(states()).toEqual(marks);
    expect(screen.getByText(copy.rightCount(0))).toBeInTheDocument();
  });

  it("counts a question as wrong when its fifteen seconds run out", async () => {
    const game = await mount({ language });
    const answer = rightAnswer(game);
    pass(3000);
    const timer = screen.getByRole("timer");
    expect(timer).toHaveTextContent("12");
    expect(timer).toHaveAccessibleName(copy.secondsLeft(12));
    expect(Number(timer.style.getPropertyValue("--left"))).toBeCloseTo(0.8, 5);
    expect(said()).toBe("");
    pass(11_900);
    expect(timer).toHaveTextContent("1");
    expect(screen.queryByRole("button", { name: copy.next })).toBeNull();
    pass(100);
    expect(timer).toHaveTextContent("0");
    expect(said()).toBe(copy.timeUp(answer));
    expect(steps()[0]).toBe("wrong");
    const marks = states();
    expect(marks).not.toContain("bad");
    expect(optionWords(optionButtons()[marks.indexOf("good")]!)).toBe(answer);
    expect(screen.getByRole("button", { name: copy.next })).toHaveFocus();
    // Too late to answer, and the clock stays where it stopped.
    pick(game, true);
    pass(5000);
    expect(screen.getByText(copy.rightCount(0))).toBeInTheDocument();
    expect(timer).toHaveTextContent("0");
    // The next question starts with a full clock.
    goOn();
    expect(screen.getByRole("timer")).toHaveTextContent("15");
    expect(questionWords()).toHaveFocus();
  });
});

describe("the question's clock", () => {
  it("stops where it stood once the question is answered", async () => {
    const game = await mount();
    pass(8000);
    pick(game, true);
    pass(30_000);
    expect(screen.getByRole("timer")).toHaveTextContent("7");
    expect(said()).toBe(TR.right);
  });

  it("stands still while the tab is hidden", async () => {
    const game = await mount();
    pass(4000);
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    fireEvent(document, new Event("visibilitychange"));
    pass(60_000);
    expect(screen.getByRole("timer")).toHaveTextContent("11");
    expect(said()).toBe("");
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    fireEvent(document, new Event("visibilitychange"));
    pass(10_900);
    expect(screen.getByRole("timer")).toHaveTextContent("1");
    pass(100);
    expect(said()).toBe(TR.timeUp(rightAnswer(game)));
  });

  it("does not start in a tab that opens hidden", async () => {
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    await mount();
    pass(60_000);
    expect(screen.getByRole("timer")).toHaveTextContent("15");
  });
});

describe("the quiz's keys on the page", () => {
  it.each([
    ["1", 0],
    ["2", 1],
    ["3", 2],
    ["4", 3],
    ["a", 0],
    ["B", 1],
    ["c", 2],
    ["D", 3],
  ])("%s picks the option in that place", async (name, place) => {
    await mount();
    // The first question with four options, so every place is there.
    while (optionButtons().length < 4) {
      key("1");
      key("Enter");
    }
    key(name);
    const picked = optionButtons()[place]!;
    expect(["good", "bad"]).toContain(picked.getAttribute("data-state"));
    expect(states().filter((state) => state !== "dim")).toContain(
      picked.getAttribute("data-state"),
    );
    expect(said()).not.toBe("");
  });

  it("drops a key for an option a two-option question does not have", async () => {
    await mount();
    while (optionButtons().length !== 2) {
      key("1");
      key("Enter");
    }
    key("3");
    key("d");
    expect(states()).toEqual([null, null]);
    key("b");
    expect(states()).not.toContain(null);
  });

  it("goes on with Enter once a question is locked, and not before", async () => {
    const game = await mount();
    const first = questionWords().textContent;
    key("Enter");
    expect(questionWords()).toHaveTextContent(first);
    expect(screen.getByText(TR.questionOf(1, 10))).toBeInTheDocument();
    pick(game, true);
    key("Enter");
    expect(screen.getByText(TR.questionOf(2, 10))).toBeInTheDocument();
    expect(questionWords()).toHaveFocus();
  });

  it("leaves Enter on a focused button to the button, so one press goes on once", async () => {
    const game = await mount();
    pick(game, true);
    const onward = screen.getByRole("button", { name: TR.next });
    // The browser turns Enter on a button into its click; the page's own key handling
    // must not go on a second time.
    key("Enter", onward);
    expect(screen.getByText(TR.questionOf(1, 10))).toBeInTheDocument();
    fireEvent.click(onward);
    expect(screen.getByText(TR.questionOf(2, 10))).toBeInTheDocument();
  });

  it("takes no key that is held, typed with a modifier, or typed into a field", async () => {
    await mount();
    fireEvent.keyDown(document, { key: "1", repeat: true });
    fireEvent.keyDown(document, { key: "1", ctrlKey: true });
    fireEvent.keyDown(document, { key: "a", metaKey: true });
    fireEvent.keyDown(document, { key: "2", altKey: true });
    const field = document.body.appendChild(document.createElement("input"));
    key("1", field);
    field.remove();
    expect(said()).toBe("");
    expect(states().every((state) => state === null)).toBe(true);
  });

  it("takes no key while the menu stands over the page", async () => {
    await mount();
    const page = screen.getByRole("main");
    page.setAttribute("inert", "");
    key("1");
    expect(said()).toBe("");
    page.removeAttribute("inert");
    key("1");
    expect(said()).not.toBe("");
  });
});

describe("the result", () => {
  it.each([
    [0, "bench"],
    [3, "bench"],
    [4, "eleven"],
    [6, "eleven"],
    [7, "captain"],
    [8, "captain"],
    [9, "triple"],
    [10, "triple"],
  ] as [number, RankKey][])("gives %i right the title %s", async (score, rank) => {
    const game = await mount();
    playRound(game, score);
    expect(document.querySelector(".big")).toHaveTextContent(`${score}/10`);
    const title = document.querySelector(".rank")!;
    expect(title).toHaveTextContent(TR.ranks[rank]);
    // Only the captain wears the C.
    expect(title.querySelector(".armband")?.textContent).toBe(rank === "captain" ? "C" : undefined);
    const ladder = [...document.querySelectorAll(".ladder li")];
    expect(ladder.map((row) => row.textContent)).toEqual([
      `9-10${TR.ranks.triple}`,
      `7-8${TR.ranks.captain}`,
      `4-6${TR.ranks.eleven}`,
      `0-3${TR.ranks.bench}`,
    ]);
    const reached = ladder.filter((row) => row.getAttribute("aria-current") === "true");
    expect(reached.map((row) => row.textContent)).toEqual([
      ladder.map((row) => row.textContent)[["triple", "captain", "eleven", "bench"].indexOf(rank)],
    ]);
    expect(steps()).toEqual(
      Array.from({ length: 10 }, (_, turn) => (turn < score ? "right" : "wrong")),
    );
    expect(document.querySelector(".best")).toHaveTextContent(`${TR.best} ${score}/10`);
    expect(window.localStorage.getItem(BEST_STORAGE_KEY)).toBe(String(score));
  });

  it("keeps an earlier best that this round did not beat, and replaces one it did", async () => {
    window.localStorage.setItem(BEST_STORAGE_KEY, "8");
    const game = await mount();
    playRound(game, 5);
    expect(document.querySelector(".best")).toHaveTextContent(`${TR.best} 8/10`);
    expect(window.localStorage.getItem(BEST_STORAGE_KEY)).toBe("8");
    fireEvent.click(screen.getByRole("button", { name: TR.playAgain }));
    playRound(game, 9);
    expect(document.querySelector(".best")).toHaveTextContent(`${TR.best} 9/10`);
    expect(window.localStorage.getItem(BEST_STORAGE_KEY)).toBe("9");
  });

  it("starts a new round from the first question with nothing right", async () => {
    const game = await mount();
    playRound(game, 6);
    fireEvent.click(screen.getByRole("button", { name: TR.playAgain }));
    expect(screen.getByText(TR.questionOf(1, 10))).toBeInTheDocument();
    expect(screen.getByText(TR.rightCount(0))).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("15");
    expect(steps()).toEqual(["now", ...Array.from({ length: 9 }, () => "ahead")]);
    expect(questionWords()).toHaveFocus();
    expect(document.querySelector(".final")).toBeNull();
  });

  it("hands the result to the share sheet where there is one", async () => {
    const share = vi.fn(() => Promise.resolve());
    const game = await mount({ browser: { share } });
    playRound(game, 7);
    fireEvent.click(screen.getByRole("button", { name: TR.share }));
    await settle();
    expect(share).toHaveBeenCalledWith({
      text: "PL QUIZ: 7/10, Kaptan. squadopt.mymandev.com/games/pl-quiz",
    });
    expect(screen.queryByText(TR.copied)).toBeNull();
  });

  it("copies the result where there is no share sheet, and says so for a moment", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    const game = await mount({ language: "en", browser: { clipboard: { writeText } } });
    playRound(game, 10);
    const copy = GAMES_COPY.en;
    fireEvent.click(screen.getByRole("button", { name: copy.share }));
    await settle();
    expect(writeText).toHaveBeenCalledWith(
      "PL QUIZ: 10/10, Triple Captain. squadopt.mymandev.com/games/pl-quiz",
    );
    expect(screen.getByRole("button", { name: copy.copied })).toBeInTheDocument();
    expect(said()).toBe(copy.copied);
    pass(2000);
    expect(screen.getByRole("button", { name: copy.share })).toBeInTheDocument();
    expect(said()).toBe("");
  });
});

describe("what the device remembers of the quiz", () => {
  const seen = () => JSON.parse(window.localStorage.getItem(SEEN_STORAGE_KEY) ?? "[]") as string[];

  /** Thirty questions: the test bank's ten, three times over under new ids. */
  function largeBank(): QuestionBank {
    const bank = sampleBank();
    const questions = [0, 1, 2].flatMap((copy) =>
      bank.questions.map((question) => ({
        ...question,
        id: `${question.id}-${copy}`,
        tr: { ...question.tr, question: `${question.tr.question} (${copy})` },
        en: { ...question.en, question: `${question.en.question} (${copy})` },
      })),
    );
    return { ...bank, questions };
  }

  it("counts a question as seen once it is shown, not before", async () => {
    const game = await mount({ bank: largeBank() });
    expect(seen()).toEqual([openQuestion(game).id]);
    pick(game, true);
    expect(seen()).toHaveLength(1);
    goOn();
    expect(seen()).toHaveLength(2);
    expect(seen()[1]).toBe(openQuestion(game).id);
  });

  it("asks only unseen questions, round after round, until the bank has been through", async () => {
    const bank = largeBank();
    const game = await mount({ bank });
    const asked: string[] = [];
    for (let round = 0; round < 3; round += 1) {
      for (let turn = 0; turn < 10; turn += 1) {
        asked.push(openQuestion(game).id);
        pick(game, true);
        goOn();
      }
      expect(seen()).toHaveLength((round + 1) * 10);
      fireEvent.click(screen.getByRole("button", { name: TR.playAgain }));
    }
    expect([...asked].sort()).toEqual(bank.questions.map((question) => question.id).sort());
    // The fourth round starts the bank over: only its first question is seen again.
    expect(seen()).toEqual([openQuestion(game).id]);
  });

  it("keeps what was seen before when a round adds to it", async () => {
    const bank = largeBank();
    const before = bank.questions.slice(0, 12).map((question) => question.id);
    window.localStorage.setItem(SEEN_STORAGE_KEY, JSON.stringify([...before, "gone"]));
    const game = await mount({ bank });
    expect(before).not.toContain(openQuestion(game).id);
    expect(seen()).toEqual([...before, openQuestion(game).id]);
  });

  it("plays a whole round in a browser that refuses storage", async () => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    const game = await mount();
    playRound(game, 7);
    expect(document.querySelector(".big")).toHaveTextContent("7/10");
    expect(document.querySelector(".best")).toHaveTextContent(`${TR.best} 7/10`);
    fireEvent.click(screen.getByRole("button", { name: TR.playAgain }));
    expect(screen.getByText(TR.questionOf(1, 10))).toBeInTheDocument();
  });
});

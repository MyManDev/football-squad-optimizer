import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../i18n/LanguageProvider";
import type { Language } from "../../i18n/messages";
import { CARD_COUNT, CARD_SEASON } from "./blindCaptain/bankInfo";
import { GAMES_COPY } from "./gamesCopy";
import { GamesPage } from "./GamesPage";
import { HISTORY_QUESTION_COUNT } from "./plHistory/bankInfo";
import { BANK_QUESTION_COUNT, BANK_SEASON } from "./plQuiz/bankInfo";
import { BEST_STORAGE_KEY } from "./plQuiz/quizStorage";

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

function mount(language: Language = "tr") {
  return render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/games"]}>
        <GamesPage />
      </MemoryRouter>
    </LanguageProvider>,
  );
}

describe.each(["tr", "en"] as const)("the games page in %s", (language) => {
  const copy = GAMES_COPY[language];

  it("shows PL QUIZ on its board with its three figures and the way in", () => {
    mount(language);
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    expect(screen.getByText(copy.lede)).toBeInTheDocument();
    const board = within(screen.getByRole("region", { name: copy.quizName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.quizName })).toBeInTheDocument();
    expect(board.getByText(copy.quizLine(BANK_SEASON, BANK_QUESTION_COUNT))).toBeInTheDocument();
    expect(board.getAllByRole("listitem").map((figure) => figure.textContent)).toEqual([
      `10${copy.statQuestions}`,
      `5${copy.statFormats}`,
      `15${copy.statSeconds}`,
    ]);
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.quizName}` })).toHaveAttribute(
      "href",
      "/games/pl-quiz",
    );
  });

  it("shows Kör Kaptan on the board under it, with its three figures and the way in", () => {
    mount(language);
    const board = within(screen.getByRole("region", { name: copy.captainName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.captainName })).toBeInTheDocument();
    expect(board.getByText(copy.captainLine(CARD_SEASON, CARD_COUNT))).toBeInTheDocument();
    expect(board.getAllByRole("listitem").map((figure) => figure.textContent)).toEqual([
      `5${copy.statCards}`,
      `3${copy.statCandidates}`,
      `2${copy.statCaptain}`,
    ]);
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.captainName}` })).toHaveAttribute(
      "href",
      "/games/blind-captain",
    );
    // The quiz's best score is the quiz's: this board never carries it.
    expect(board.queryByText(copy.best)).toBeNull();
  });

  it("shows PL TARİHİ on the third board, with its three figures and the way in", () => {
    mount(language);
    const board = within(screen.getByRole("region", { name: copy.historyName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.historyName })).toBeInTheDocument();
    expect(board.getByText(copy.historyLine(HISTORY_QUESTION_COUNT, 6))).toBeInTheDocument();
    expect(board.getAllByRole("listitem").map((figure) => figure.textContent)).toEqual([
      `${HISTORY_QUESTION_COUNT}${copy.statQuestions}`,
      `6${copy.statCategories}`,
      `10${copy.statRound}`,
    ]);
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.historyName}` })).toHaveAttribute(
      "href",
      "/games/pl-history",
    );
    expect(board.queryByText(copy.best)).toBeNull();
  });

  it("lists the three games in the order they opened", () => {
    mount(language);
    expect(screen.getAllByRole("heading", { level: 2 }).map((name) => name.textContent)).toEqual([
      copy.quizName,
      copy.captainName,
      copy.historyName,
      copy.soon,
    ]);
  });

  it("shows no best score before a round has been played", () => {
    const { container } = mount(language);
    expect(container.textContent).not.toContain(copy.best);
  });

  it("shows the best score once there is one", () => {
    window.localStorage.setItem(BEST_STORAGE_KEY, "8");
    const { container } = mount(language);
    expect(container.querySelector(".best")).toHaveTextContent(`${copy.best} 8/10`);
  });

  it("lists two locked cards for the games to come, and the line under them", () => {
    const { container } = mount(language);
    expect(screen.getByRole("heading", { level: 2, name: copy.soon })).toBeInTheDocument();
    const cards = [...container.querySelectorAll(".soon li")];
    expect(cards).toHaveLength(2);
    for (const card of cards) {
      expect(card).toHaveTextContent(copy.newGame);
      expect(card.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
      expect(card.querySelector("a, button")).toBeNull();
    }
    expect(screen.getByText(copy.comingLine)).toBeInTheDocument();
    // Three games are open, so three links lead into a game.
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "/games/pl-quiz",
      "/games/blind-captain",
      "/games/pl-history",
    ]);
  });
});

describe("the games page's words", () => {
  it("draws the page in a browser that refuses storage", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("refused", "SecurityError");
    });
    const { container } = mount();
    expect(
      screen.getAllByRole("link", { name: new RegExp(`^${GAMES_COPY.tr.start}: `) }),
    ).toHaveLength(3);
    expect(container.querySelector(".best")).toBeNull();
  });

  it("carry no per cent sign, no em dash and no word of a game that is not there", () => {
    const words = JSON.stringify([
      GAMES_COPY,
      GAMES_COPY.tr.quizLine("2026-27", 100),
      GAMES_COPY.en.quizLine("2026-27", 100),
      GAMES_COPY.tr.captainLine("2026-27", 100),
      GAMES_COPY.en.captainLine("2026-27", 100),
      GAMES_COPY.tr.historyLine(400, 6),
      GAMES_COPY.en.historyLine(400, 6),
    ]);
    expect(words).not.toContain("%");
    expect(words).not.toContain("\u2014");
    expect(words).not.toMatch(/tahmin|predict/i);
  });

  it("say the same things in both languages", () => {
    const shape = (copy: object): unknown =>
      Object.fromEntries(
        Object.entries(copy).map(([name, value]) => [
          name,
          typeof value === "object" && value !== null ? shape(value) : typeof value,
        ]),
      );
    expect(shape(GAMES_COPY.tr)).toEqual(shape(GAMES_COPY.en));
  });
});

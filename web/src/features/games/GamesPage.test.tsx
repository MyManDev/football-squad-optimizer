import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../i18n/LanguageProvider";
import type { Language } from "../../i18n/messages";
import { GAMES_COPY } from "./gamesCopy";
import { GamesPage } from "./GamesPage";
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
      `4${copy.statOptions}`,
      `15${copy.statSeconds}`,
    ]);
    expect(board.getByRole("link", { name: copy.start })).toHaveAttribute("href", "/games/pl-quiz");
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
    // One game is open, so one link leads into a game.
    expect(screen.getAllByRole("link")).toHaveLength(1);
  });
});

describe("the games page's words", () => {
  it("draws the page in a browser that refuses storage", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("refused", "SecurityError");
    });
    const { container } = mount();
    expect(screen.getByRole("link", { name: GAMES_COPY.tr.start })).toBeInTheDocument();
    expect(container.querySelector(".best")).toBeNull();
  });

  it("carry no per cent sign, no em dash and no word of a game that is not there", () => {
    const words = JSON.stringify([
      GAMES_COPY,
      GAMES_COPY.tr.quizLine("2026-27", 100),
      GAMES_COPY.en.quizLine("2026-27", 100),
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

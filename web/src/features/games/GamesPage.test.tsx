import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../i18n/LanguageProvider";
import type { Language } from "../../i18n/messages";
import { GAMES_COPY } from "./gamesCopy";
import { GamesPage } from "./GamesPage";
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

  it("shows PL QUIZ on its board with the way in", () => {
    mount(language);
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    expect(screen.getByText(copy.lede)).toBeInTheDocument();
    const board = within(screen.getByRole("region", { name: copy.quizName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.quizName })).toBeInTheDocument();
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.quizName}` })).toHaveAttribute(
      "href",
      "/games/pl-quiz",
    );
  });

  it("shows Kör Kaptan on the board under it with the way in", () => {
    mount(language);
    const board = within(screen.getByRole("region", { name: copy.captainName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.captainName })).toBeInTheDocument();
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.captainName}` })).toHaveAttribute(
      "href",
      "/games/blind-captain",
    );
    // The quiz's best score is the quiz's: this board never carries it.
    expect(board.queryByText(copy.best)).toBeNull();
  });

  it("shows PL TARİHİ on the third board with the way in", () => {
    mount(language);
    const board = within(screen.getByRole("region", { name: copy.historyName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.historyName })).toBeInTheDocument();
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.historyName}` })).toHaveAttribute(
      "href",
      "/games/pl-history",
    );
    expect(board.queryByText(copy.best)).toBeNull();
  });

  it("shows KAÇ PUAN? on the fourth board with the way in", () => {
    mount(language);
    const board = within(screen.getByRole("region", { name: copy.pointsName }));
    expect(board.getByText(copy.newTag)).toBeInTheDocument();
    expect(board.getByRole("heading", { level: 2, name: copy.pointsName })).toBeInTheDocument();
    expect(board.getByRole("link", { name: `${copy.start}: ${copy.pointsName}` })).toHaveAttribute(
      "href",
      "/games/how-many-points",
    );
    expect(board.queryByText(copy.best)).toBeNull();
    // A starting eleven's 11 stands behind the board's words.
    expect(screen.getByRole("region", { name: copy.pointsName })).toHaveAttribute(
      "data-mark",
      "11",
    );
  });

  it("lists the four games in the order they opened", () => {
    mount(language);
    expect(screen.getAllByRole("heading", { level: 2 }).map((name) => name.textContent)).toEqual([
      copy.quizName,
      copy.captainName,
      copy.historyName,
      copy.pointsName,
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
    // Four games are open, so four links lead into a game.
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "/games/pl-quiz",
      "/games/blind-captain",
      "/games/pl-history",
      "/games/how-many-points",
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
    ).toHaveLength(4);
    expect(container.querySelector(".best")).toBeNull();
  });

  it("carry no per cent sign, no em dash and no word of guessing", () => {
    const words = JSON.stringify(GAMES_COPY);
    expect(words).not.toContain("%");
    expect(words).not.toContain("\u2014");
    expect(words).not.toMatch(/tahmin|predict|guess/i);
  });

  it("put no sentence and no figures on a game's board: its name and the way in", () => {
    const { container } = mount();
    for (const board of container.querySelectorAll("section[aria-labelledby^='games-']")) {
      expect(board.querySelectorAll("p, ul, li")).toHaveLength(0);
    }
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

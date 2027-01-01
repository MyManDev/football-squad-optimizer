import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { LanguageProvider } from "../../i18n/LanguageProvider";
import type { Language } from "../../i18n/messages";
import { GAMES_ADDRESS, OPTIMIZER_ADDRESS } from "../../lib/leagueAddresses";
import { GAMES_COPY } from "../games/gamesCopy";
import { FRONT_DOOR_COPY, GAMES_NAME, OPTIMIZER_NAME } from "./frontDoorCopy";
import { FrontDoorPage } from "./FrontDoorPage";

afterEach(cleanup);

function mount(language: Language) {
  return render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/"]}>
        <FrontDoorPage />
      </MemoryRouter>
    </LanguageProvider>,
  );
}

describe.each(["tr", "en"] as const)("the front door in %s", (language) => {
  const copy = FRONT_DOOR_COPY[language];

  it("asks one thing and offers two doors: the optimizer and the games", () => {
    mount(language);
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    const optimizer = screen.getByRole("link", { name: `${copy.optimizerGo}: ${OPTIMIZER_NAME}` });
    expect(optimizer).toHaveAttribute("href", OPTIMIZER_ADDRESS);
    expect(optimizer).toHaveAccessibleDescription(copy.optimizerLine);
    const games = screen.getByRole("link", { name: `${copy.gamesGo}: ${GAMES_NAME}` });
    expect(games).toHaveAttribute("href", GAMES_ADDRESS);
    expect(games).toHaveAccessibleDescription(copy.gamesLine);
    expect(screen.getAllByRole("link")).toEqual([optimizer, games]);
  });

  it("prints each door's name in capitals of its own, under the league's name", () => {
    mount(language);
    const optimizer = within(document.querySelector("[data-door='optimizer']") as HTMLElement);
    const games = within(document.querySelector("[data-door='games']") as HTMLElement);
    expect(optimizer.getByText("FANTASY PREMIER LEAGUE")).toBeInTheDocument();
    expect(optimizer.getByText("OPTIMIZER")).toBeInTheDocument();
    expect(optimizer.getByText(copy.optimizerGo)).toBeInTheDocument();
    expect(games.getByText("FANTASY PREMIER LEAGUE")).toBeInTheDocument();
    expect(games.getByText("GAMES")).toBeInTheDocument();
    expect(games.getByText(copy.gamesGo)).toBeInTheDocument();
  });

  it("shows the four games by name on the games' door, and an eleven on the optimizer's", () => {
    mount(language);
    const games = within(document.querySelector("[data-door='games']") as HTMLElement);
    const names = GAMES_COPY[language];
    for (const name of [names.quizName, names.captainName, names.historyName, names.pointsName]) {
      expect(games.getByText(name)).toBeInTheDocument();
    }
    const pitch = document.querySelector("[data-door='optimizer'] svg") as SVGElement;
    expect(pitch).toHaveAttribute("aria-hidden", "true");
    // Ten players and the captain, who alone wears the badge.
    expect(pitch.querySelectorAll(":scope > circle")).toHaveLength(10);
    expect(pitch.querySelectorAll("text")).toHaveLength(1);
  });

  it("says the one word between the doors without putting it in anyone's way", () => {
    mount(language);
    expect(screen.getByText(copy.pick)).toHaveAttribute("aria-hidden", "true");
  });
});

import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { LastWeekCard } from "./LastWeekCard";
import type { LastWeekMovement, LastWeekResult } from "./lastWeekResult";

afterEach(cleanup);

const RESULT: LastWeekResult = {
  gameweek: 12,
  net: 61,
  leagueMean: null,
  gameAverage: null,
  suggested: null,
  movement: null,
};

function show(movement: LastWeekMovement) {
  render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter>
        <LastWeekCard result={{ ...RESULT, movement }} barWeek={13} />
      </MemoryRouter>
    </LanguageProvider>,
  );
  return document.querySelector<HTMLElement>('[data-fact="movement"] [data-movement]');
}

describe("the rank's movement on the last week card", () => {
  const copy = MESSAGES.tr.leagueMembers;

  it.each([
    ["up", 3],
    ["down", 2],
  ] as const)("draws an arrow %s with the places moved", (direction, places) => {
    const mark = show({ movement: direction, places })!;
    expect(mark).toHaveAttribute("data-movement", direction);
    expect(mark).toHaveAttribute("aria-hidden", "true");
    expect(mark).toHaveTextContent(new RegExp(`^${places}$`));
    expect(mark.querySelector("svg")).not.toBeNull();
    // A screen reader hears the words.
    expect(screen.getByText(copy.movementLabel(direction, places))).toHaveClass("visually-hidden");
  });

  it("draws no rank line where the rank did not move", () => {
    expect(show({ movement: "same", places: 0 })).toBeNull();
    expect(document.querySelector('[data-fact="movement"]')).toBeNull();
    expect(screen.queryByText(copy.lastWeekMovement)).toBeNull();
    expect(screen.queryByText(copy.movementLabel("same", 0))).toBeNull();
  });
});

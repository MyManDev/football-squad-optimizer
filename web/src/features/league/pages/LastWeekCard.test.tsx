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
        <LastWeekCard result={{ ...RESULT, movement }} barWeek={13} historyHref={null} />
      </MemoryRouter>
    </LanguageProvider>,
  );
  return document.querySelector<HTMLElement>('[data-fact="movement"] [data-movement]')!;
}

describe("the rank's movement on the last week card", () => {
  const copy = MESSAGES.tr.leagueMembers;

  it.each([
    ["up", 3],
    ["down", 2],
  ] as const)("draws an arrow %s with the places moved", (direction, places) => {
    const mark = show({ movement: direction, places });
    expect(mark).toHaveAttribute("data-movement", direction);
    expect(mark).toHaveAttribute("aria-hidden", "true");
    expect(mark).toHaveTextContent(new RegExp(`^${places}$`));
    expect(mark.querySelector("svg")).not.toBeNull();
    // A screen reader hears the words.
    expect(screen.getByText(copy.movementLabel(direction, places))).toHaveClass("visually-hidden");
  });

  it("draws a level line and no figure where the rank did not move", () => {
    const mark = show({ movement: "same", places: 0 });
    expect(mark).toHaveAttribute("data-movement", "same");
    expect(mark).toHaveTextContent("");
    expect(mark.querySelector("path")).toHaveAttribute("d", "M2 6h8");
    expect(screen.getByText(copy.movementLabel("same", 0))).toHaveClass("visually-hidden");
  });
});

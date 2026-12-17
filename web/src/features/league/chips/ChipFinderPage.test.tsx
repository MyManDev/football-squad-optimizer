import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { CHIP_FINDER_ADDRESS } from "../../../lib/leagueAddresses";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { ChipFinderPage } from "./ChipFinderPage";

afterEach(cleanup);
beforeEach(() => forgetIdentity());

function Here() {
  return <output>{useLocation().pathname}</output>;
}
function open(language: "tr" | "en" = "tr") {
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[CHIP_FINDER_ADDRESS]}>
        <Routes>
          <Route path={CHIP_FINDER_ADDRESS} element={<ChipFinderPage />} />
          <Route path="*" element={<Here />} />
        </Routes>
      </MemoryRouter>
    </LanguageProvider>,
  );
}

describe.each(["tr", "en"] as const)("the chip calendar's own address in %s", (language) => {
  const copy = CHIP_CALENDAR_COPY[language];
  const field = () => screen.getByRole("textbox", { name: copy.number });
  const show = () => screen.getByRole("button", { name: copy.show });

  it("opens the calendar of the team whose number is typed", async () => {
    open(language);
    expect(screen.getByRole("heading", { name: copy.question })).toBeInTheDocument();
    expect(field()).toHaveValue("");
    await userEvent.type(field(), "2199732{Enter}");
    expect(screen.getByText("/entry/2199732/chips")).toBeInTheDocument();
  });

  it("takes the team's link from the game", async () => {
    open(language);
    await userEvent.type(field(), "https://fantasy.premierleague.com/entry/7018833/event/16");
    await userEvent.click(show());
    expect(screen.getByText("/entry/7018833/chips")).toBeInTheDocument();
  });

  it("says when what is typed is no number, and forgets it as it is corrected", async () => {
    open(language);
    await userEvent.type(field(), "kepazesaray");
    await userEvent.click(show());
    const invalid = MESSAGES[language].leagueEntry.entryInvalid;
    expect(screen.getByRole("status")).toHaveTextContent(invalid);
    expect(field()).toBeInvalid();
    await userEvent.type(field(), "1");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("starts with the visitor's own number where they have said who they are", async () => {
    claimIn(35249001);
    open(language);
    expect(field()).toHaveValue("35249001");
    await userEvent.click(show());
    expect(screen.getByText("/entry/35249001/chips")).toBeInTheDocument();
  });

  it("says where the number is found, from a team's address", () => {
    open(language);
    const help = screen.getByText(MESSAGES[language].fplIdHelp.title).closest("details")!;
    expect(help).toHaveTextContent(MESSAGES[language].fplIdHelp.entry);
    expect(help.querySelector("code")).toHaveTextContent(
      "fantasy.premierleague.com/entry/123456/event/16",
    );
  });
});

/**
 * The reminder's page as the app routes it: the squad news is offered on the page of the team
 * the visitor has claimed, and not on another member's.
 */

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { Suspense } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { writeMemberClaim } from "../features/league/identity/memberClaim";
import { fakeBrowser } from "../features/reminder/fakeBrowser";
import { LanguageProvider } from "../i18n/LanguageProvider";
import { MESSAGES } from "../i18n/messages";
import { OwnReminderPage } from "./OwnReminderPage";

const copy = MESSAGES.tr.reminder;

afterEach(() => {
  cleanup();
  writeMemberClaim(null);
});

const open = (address: string) =>
  render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[address]}>
        <Suspense fallback={null}>
          <Routes>
            <Route
              path="/league/:leagueId/members/:entryId/reminder"
              element={<OwnReminderPage browser={fakeBrowser({ held: true })} />}
            />
          </Routes>
        </Suspense>
      </MemoryRouter>
    </LanguageProvider>,
  );

describe("the reminder's page as the app routes it", () => {
  const claim = (entryId: number) =>
    writeMemberClaim({
      leagueId: 352490,
      entryId,
      managerName: null,
      teamName: null,
      leagueName: null,
    });

  it("offers the squad news on the visitor's own page", async () => {
    claim(35249001);
    open("/league/352490/members/35249001/reminder");
    expect(await screen.findByRole("switch", { name: copy.newsLabel })).toBeInTheDocument();
  });

  it("offers none on another member's page, a link shared by that member say", async () => {
    claim(35249001);
    open("/league/352490/members/35249002/reminder");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(copy.statusOn));
    expect(screen.queryByRole("switch", { name: copy.newsLabel })).toBeNull();
  });
});

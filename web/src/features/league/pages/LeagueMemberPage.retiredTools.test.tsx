/**
 * The addresses of the tool pages the member's page no longer has (the current squad and the
 * squad card): each opens the member's own page in its place, with the plan the address
 * carried, and leaves no entry of its own in the visit's history. A last segment that never
 * named a page still says the page is not found.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useNavigationType } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { memberAddress } from "../../../lib/leagueAddresses";
import { EXAMPLE_LEAGUE, stubTree, withLeague } from "../../../testSupport/league";
import { LeagueDataMissing } from "../data";
import { LeagueMemberPage } from "./LeagueMemberPage";

const ENTRY = 35249001;
const LEAGUE = EXAMPLE_LEAGUE.leagueId;
const OWN = memberAddress(LEAGUE, ENTRY);
const copy = MESSAGES.tr;
const clients: QueryClient[] = [];

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("", { status: 404 })),
  );
  stubTree({
    members: async () => mockLeagueMembersEnvelope,
    entrySquad: async () => mockEntrySquadEnvelopes[ENTRY]!,
    entryAdviceIndex: async () => mockEntryAdviceIndex(ENTRY),
    entryAdvice: async () => mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1),
    scoreboard: async () => {
      throw new LeagueDataMissing("scoreboard.json");
    },
    raw: async (relative) => {
      throw new LeagueDataMissing(relative);
    },
  });
});

afterEach(() => {
  cleanup();
  for (const client of clients.splice(0)) client.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** The address the router is on, and how it came to it. */
function Where() {
  const { pathname, search } = useLocation();
  return (
    <output data-testid="where" data-how={useNavigationType()}>
      {pathname}
      {search}
    </output>
  );
}

function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[path]}>
          <Where />
          {withLeague(
            <Routes>
              <Route
                path="/league/:leagueId/members/:entryId/:tool?"
                element={<LeagueMemberPage />}
              />
            </Routes>,
          )}
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

describe("an address of a tool page the member's page no longer has", () => {
  it.each(["current-squad", "card"])("opens the member's own page for /%s", async (retired) => {
    open(`${OWN}/${retired}`);
    expect(
      await screen.findByRole("region", { name: copy.leagueMembers.decisionTitle }),
    ).toBeInTheDocument();
    const where = screen.getByTestId("where");
    expect(where.textContent).toBe(OWN);
    expect(where).toHaveAttribute("data-how", "REPLACE");
    expect(screen.queryByText(copy.shell.notFound)).toBeNull();
    expect(document.getElementById("member-tool-title")).toBeNull();
  });

  it.each(["current-squad", "card"])("keeps the plan the /%s address carried", async (retired) => {
    open(`${OWN}/${retired}?window=3`);
    await screen.findByRole("region", { name: copy.leagueMembers.decisionTitle });
    expect(screen.getByTestId("where").textContent).toBe(`${OWN}?window=3`);
  });

  it("still says a last segment that never named a page is not found", async () => {
    open(`${OWN}/nothing-here`);
    expect(await screen.findByText(copy.shell.notFound)).toBeInTheDocument();
    expect(screen.getByTestId("where").textContent).toBe(`${OWN}/nothing-here`);
  });
});

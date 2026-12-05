/**
 * The addresses of the tool pages the member's page no longer has. The current squad's and the
 * squad card's open the member's own page in their place, with the plan the address carried;
 * the what-if squad's opens the member's rules page. None leaves an entry of its own in the
 * visit's history. A last segment that never named a page still says the page is not found.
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
import { llmoptAddress, memberAddress } from "../../../lib/leagueAddresses";
import { EXAMPLE_LEAGUE, stubTree, withLeague } from "../../../testSupport/league";
import { LeagueDataMissing } from "../data";
import { LeagueMemberPage } from "./LeagueMemberPage";

const ENTRY = 35249001;
const LEAGUE = EXAMPLE_LEAGUE.leagueId;
const OWN = memberAddress(LEAGUE, ENTRY);
const RULES = llmoptAddress(LEAGUE, ENTRY);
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
              {/* The rules page's own address ranks above the tool's, as in the app. */}
              <Route
                path="/league/:leagueId/members/:entryId/decisionopt"
                element={<h1>rules page</h1>}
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

  it.each(["", "?window=3", "?mode=saf-puan&duel=35249002"])(
    "opens the member's rules page for /what-if%s",
    async (search) => {
      open(`${OWN}/what-if${search}`);
      expect(await screen.findByRole("heading", { name: "rules page" })).toBeInTheDocument();
      const where = screen.getByTestId("where");
      // The rules page carries no plan in its address, so the old address's query is left.
      expect(where.textContent).toBe(RULES);
      expect(where).toHaveAttribute("data-how", "REPLACE");
      expect(screen.queryByText(copy.shell.notFound)).toBeNull();
      expect(document.getElementById("member-tool-title")).toBeNull();
    },
  );

  it("still says a last segment that never named a page is not found", async () => {
    open(`${OWN}/nothing-here`);
    expect(await screen.findByText(copy.shell.notFound)).toBeInTheDocument();
    expect(screen.getByTestId("where").textContent).toBe(`${OWN}/nothing-here`);
  });
});

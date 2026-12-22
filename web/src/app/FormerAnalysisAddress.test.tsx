/**
 * A published league's own address, which was its League Analysis page, opens the League page:
 * on its own with what followed the address and the router's state, and behind the league
 * gate as the site's routes stand it, before and after the visitor says who they are. The
 * address from before the league number opens the League page too.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigationType,
  type InitialEntry,
} from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LeagueGate } from "../features/league/pages/LeagueGate";
import { mockLeagueMembersEnvelope } from "../fixtures/league";
import { LanguageProvider } from "../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../i18n/messages";
import { membersAddress, PICK_HERE } from "../lib/leagueAddresses";
import { jsonResponse, notFound, stubFetchByUrl } from "../testSupport/fetchByUrl";
import { claimIn, forgetIdentity, withLeague } from "../testSupport/league";
import { FormerAnalysisAddress } from "./FormerAnalysisAddress";

const LEAGUE = mockLeagueMembersEnvelope.payload.league_id;
const LEAGUE_PAGE = membersAddress(LEAGUE);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
beforeEach(() => {
  localStorage.clear();
  forgetIdentity();
});

function Address() {
  const { pathname, search, hash, state } = useLocation();
  return (
    <p data-testid="address" data-state={JSON.stringify(state)} data-step={useNavigationType()}>
      {`${pathname}${search}${hash}`}
    </p>
  );
}
const probe = () => screen.getByTestId("address");
const address = () => probe().textContent;

describe("the League Analysis page's address on its own", () => {
  function open(entry: InitialEntry) {
    render(
      <MemoryRouter initialEntries={[entry]}>
        {withLeague(
          <Routes>
            <Route path="/league/:leagueId" element={<FormerAnalysisAddress />} />
            <Route path="*" element={<Address />} />
          </Routes>,
        )}
      </MemoryRouter>,
    );
  }

  it("opens the League page in place of the old one", () => {
    open(`/league/${LEAGUE}`);
    expect(address()).toBe(LEAGUE_PAGE);
    expect(probe()).toHaveAttribute("data-step", "REPLACE");
  });

  it("keeps what followed the address", () => {
    open(`/league/${LEAGUE}/?mode=agresif#kadro`);
    expect(address()).toBe(`${LEAGUE_PAGE}?mode=agresif#kadro`);
  });

  it("keeps the router's state, which the member step reads", () => {
    open({ pathname: `/league/${LEAGUE}`, state: PICK_HERE });
    expect(address()).toBe(LEAGUE_PAGE);
    expect(JSON.parse(probe().getAttribute("data-state")!)).toEqual(PICK_HERE);
  });
});

/** A site from before the directory: no `leagues.json`, the one league under `data/league/`. */
function legacySite() {
  return stubFetchByUrl([
    ["/data/leagues.json", notFound],
    [
      "/data/league/members.json",
      () => jsonResponse({ ...mockLeagueMembersEnvelope, source_kind: "live" }),
    ],
  ]);
}

/** The league routes as the site has them, with the League page standing for itself. */
function openSite(language: Language, entry: string) {
  const leaguePage = (
    <LeagueGate>
      <h1>League page</h1>
    </LeagueGate>
  );
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            {["/league", "/league/members", "/league/:leagueId/members"].map((root) => (
              <Route key={root} path={root} element={leaguePage} />
            ))}
            <Route
              path="/league/:leagueId"
              element={
                <LeagueGate>
                  <FormerAnalysisAddress />
                </LeagueGate>
              }
            />
          </Routes>
          <Address />
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

describe.each(["tr", "en"] as const)("behind the league gate in %s", (language) => {
  const picker = MESSAGES[language].memberPicker;
  const entry = MESSAGES[language].leagueEntry;

  it("opens the League page for a visitor who has said who they are, with what followed", async () => {
    legacySite();
    claimIn();
    openSite(language, `/league/${LEAGUE}?mode=agresif`);
    expect(await screen.findByRole("heading", { name: "League page" })).toBeInTheDocument();
    expect(address()).toBe(`${LEAGUE_PAGE}?mode=agresif`);
  });

  it("asks who the visitor is at the old address, then opens the League page", async () => {
    legacySite();
    openSite(language, `/league/${LEAGUE}`);
    const group = await screen.findByRole("group", { name: picker.legend });
    expect(address()).toBe(`/league/${LEAGUE}`);
    expect(screen.queryByRole("heading", { name: "League page" })).toBeNull();
    await userEvent.setup().click(within(group).getByRole("button", { name: /Deniz Aral/ }));
    expect(await screen.findByRole("heading", { name: "League page" })).toBeInTheDocument();
    expect(address()).toBe(LEAGUE_PAGE);
  });

  it("asks for the number, then who you are on the League page, at the address from before the number", async () => {
    legacySite();
    openSite(language, "/league");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(entry.label), String(LEAGUE));
    await user.click(screen.getByRole("button", { name: entry.submit }));
    const heading = await screen.findByRole("heading", { name: picker.title });
    await waitFor(() => expect(heading).toHaveFocus());
    expect(address()).toBe(LEAGUE_PAGE);
    const group = screen.getByRole("group", { name: picker.legend });
    await user.click(within(group).getByRole("button", { name: /Deniz Aral/ }));
    expect(await screen.findByRole("heading", { name: "League page" })).toBeInTheDocument();
    expect(address()).toBe(LEAGUE_PAGE);
  });
});

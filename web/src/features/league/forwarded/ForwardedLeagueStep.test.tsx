/**
 * The member step in front of a forwarded league's own pages. Where the league's tree stands
 * (the directory names a capture's table), "Sen kimsin?" asks who the visitor is before the
 * League page is drawn, and a visitor who came from the league number is sent on to their own
 * page, as in a published league. The league's own address opens the League page once the
 * step is taken: a published league's League page where the table fits on one page, the
 * forwarded table where it goes on. Without a tree the table is drawn as it was, since no
 * member page could open.
 */

import { createHash } from "node:crypto";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FormerAnalysisAddress } from "../../../app/FormerAnalysisAddress";
import { fixtureCaptureTable, STANDINGS_EXAMPLES } from "../../../fixtures/forwarder";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../../../i18n/messages";
import {
  FIND_YOURSELF,
  leagueAddress,
  memberAddress,
  membersAddress,
} from "../../../lib/leagueAddresses";
import { jsonResponse, stubFetchByUrl } from "../../../testSupport/fetchByUrl";
import { forgetIdentity } from "../../../testSupport/league";
import type { FplLeagueStandings } from "../forwarder/documents";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { LeagueGate } from "../pages/LeagueGate";
import { ForwardedLeaguePage } from "./ForwardedLeaguePage";
import { ForwardedLeagueHome, ForwardedLeagueStep } from "./ForwardedLeagueStep";

const FIRST = STANDINGS_EXAMPLES.first_page as FplLeagueStandings;
const LEAGUE = FIRST.league.id;
const NAME = FIRST.league.name!;
const ROW = FIRST.results[0]!;
const CAPTURE = "fpl-live-20261016T060000Z-0123456789ab";
const TABLE = fixtureCaptureTable(CAPTURE);
const TABLE_BYTES = JSON.stringify({
  contract_version: "provisional_league_ui_v1",
  generated_at_utc: "2026-10-16T08:00:00Z",
  source_kind: "live",
  payload: TABLE,
});
const PUBLISHED = 352490;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  forgetIdentity();
});

/** An answer of the forwarder: JSON with its mark. */
function marked(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "x-squadopt-fpl": "1" },
  });
}

/**
 * A site publishing one league, whose directory line names the capture's table when `tree`
 * holds, and a forwarder serving the unlisted league's first page: the example's, which says
 * the table goes on, or the same rows as the whole table when `onePage` holds.
 */
function site(tree = true, onePage = false) {
  const line = {
    league_id: PUBLISHED,
    league_name: "Published league",
    season: TABLE.season,
    gameweek: TABLE.gameweek,
    path: "league",
    ...(tree
      ? {
          device_plan: `device/${CAPTURE}/device-plan.json`,
          device_plan_sha256: createHash("sha256").update(TABLE_BYTES, "utf8").digest("hex"),
        }
      : {}),
  };
  return stubFetchByUrl([
    [
      "/data/leagues.json",
      () =>
        jsonResponse({
          contract_version: "league_directory_v1",
          generated_at_utc: "2026-10-16T08:00:00Z",
          source_kind: "live",
          payload: { leagues: [line] },
        }),
    ],
    [/\/data\/device\/[^/]+\/device-plan\.json\?v=/, () => new Response(TABLE_BYTES)],
    [
      /\/api\/v1\/fpl\/standings\/\d+\?page=1$/,
      () => marked(onePage ? { ...FIRST, has_next: false } : FIRST),
    ],
  ]);
}

function LocationProbe() {
  const location = useLocation();
  return (
    <span data-testid="location" data-state={JSON.stringify(location.state ?? null)}>
      {`${location.pathname}${location.search}`}
    </span>
  );
}

/** The claim as the identity module reads it, for the visitor's own page. */
function OwnPage() {
  const { member } = useLeagueIdentity(LEAGUE);
  return <h1>{`Own page ${member?.entryId ?? "nobody"}`}</h1>;
}

/** The League page's route as the app draws it for a league the site does not publish. */
const forwardedLeaguePage = (
  <ForwardedLeagueStep withoutTree={<ForwardedLeaguePage />}>
    <ForwardedLeagueHome table={<ForwardedLeaguePage />}>
      <h1>The League page</h1>
    </ForwardedLeagueHome>
  </ForwardedLeagueStep>
);

function open(language: Language, address: string, state: unknown = null) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={[{ pathname: address, state }]}>
          <Routes>
            <Route
              path="/league/:leagueId/members"
              element={
                <LeagueGate forwarded={forwardedLeaguePage}>
                  <h1>Published League page</h1>
                </LeagueGate>
              }
            />
            <Route
              path="/league/:leagueId"
              element={
                <LeagueGate
                  forwarded={
                    <ForwardedLeagueStep withoutTree={<ForwardedLeaguePage />}>
                      <FormerAnalysisAddress />
                    </ForwardedLeagueStep>
                  }
                >
                  <FormerAnalysisAddress />
                </LeagueGate>
              }
            />
            <Route path="/league/:leagueId/members/:entryId" element={<OwnPage />} />
          </Routes>
          <LocationProbe />
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}

const location = () => screen.getByTestId("location");

describe.each(["tr", "en"] as const)("a forwarded league's member step in %s", (language) => {
  const picker = MESSAGES[language].memberPicker;
  const members = MESSAGES[language].leagueMembers;

  it("asks who you are from the league number, then opens your own page", async () => {
    site();
    open(language, membersAddress(LEAGUE), FIND_YOURSELF);
    expect(
      await screen.findByRole("heading", { level: 1, name: picker.title }),
    ).toBeInTheDocument();
    // The league's table is not drawn before the visitor has said who they are.
    expect(screen.queryByRole("table")).toBeNull();
    // The names are the league's first page, read for the step and nothing else.
    const choice = await screen.findByRole("button", { name: new RegExp(ROW.entry_name) });
    await userEvent.setup().click(choice);
    expect(
      await screen.findByRole("heading", { level: 1, name: `Own page ${ROW.entry}` }),
    ).toBeInTheDocument();
    expect(location()).toHaveTextContent(memberAddress(LEAGUE, ROW.entry));
    // The league is the visitor's now, as a published league entered by its number is.
    expect(localStorage.getItem("squadopt.league")).toBe(String(LEAGUE));
  });

  it("opens the League page from the league's own address once the step is taken", async () => {
    site();
    open(language, leagueAddress(LEAGUE));
    expect(
      await screen.findByRole("heading", { level: 1, name: picker.title }),
    ).toBeInTheDocument();
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: new RegExp(ROW.entry_name) }));
    const table = await screen.findByRole("table", { name: members.caption(NAME) });
    expect(within(table).getAllByRole("row").slice(1)).toHaveLength(FIRST.results.length);
    expect(location()).toHaveTextContent(membersAddress(LEAGUE));
    expect(screen.getByRole("heading", { level: 1, name: NAME })).toBeInTheDocument();
  });

  it("opens the League page a published league has where the table fits on one page", async () => {
    site(true, true);
    open(language, leagueAddress(LEAGUE));
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: new RegExp(ROW.entry_name) }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "The League page" }),
    ).toBeInTheDocument();
    expect(location()).toHaveTextContent(membersAddress(LEAGUE));
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("draws the table without asking where the league has no tree", async () => {
    site(false);
    open(language, membersAddress(LEAGUE), FIND_YOURSELF);
    expect(await screen.findByRole("table", { name: members.caption(NAME) })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: picker.title })).toBeNull();
  });
});

/**
 * The member step in front of a forwarded league's own pages. Where the league's tree stands
 * (the directory names a capture's table), "Sen kimsin?" asks who the visitor is before the
 * League page is drawn, and a visitor who came from the league number is sent on to their own
 * page, as in a published league. The league's own address opens the League page once the
 * step is taken: a published league's League page where the table fits on one page. A league
 * whose table goes on keeps its open table for a visitor who did not come to say who they
 * are, and the step links it. Without a tree the table is drawn as it was, since no member
 * page could open.
 */

import { createHash } from "node:crypto";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FormerAnalysisAddress } from "../../../app/FormerAnalysisAddress";
import { MOTION_MS } from "../../../design/motion";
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
  <ForwardedLeagueStep withoutTree={<ForwardedLeaguePage />} openTable={<ForwardedLeaguePage />}>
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
                    <ForwardedLeagueStep
                      withoutTree={<ForwardedLeaguePage />}
                      openTable={<ForwardedLeaguePage />}
                    >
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

  it("asks at the league's own address where the table fits on one page, then opens the League page a published league has", async () => {
    site(true, true);
    open(language, leagueAddress(LEAGUE));
    expect(
      await screen.findByRole("heading", { level: 1, name: picker.title }),
    ).toBeInTheDocument();
    // Every name is on the step's list, so it links no table.
    expect(screen.queryByRole("link", { name: picker.findInTable })).toBeNull();
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: new RegExp(ROW.entry_name) }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "The League page" }),
    ).toBeInTheDocument();
    expect(location()).toHaveTextContent(membersAddress(LEAGUE));
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("keeps a longer league's open table for a visitor who did not come to say who they are", async () => {
    site();
    open(language, leagueAddress(LEAGUE));
    const table = await screen.findByRole("table", { name: members.caption(NAME) });
    expect(within(table).getAllByRole("row").slice(1)).toHaveLength(FIRST.results.length);
    expect(screen.queryByRole("heading", { name: picker.title })).toBeNull();
    // Nobody was claimed or dropped on the way.
    expect(sessionStorage.getItem("squadopt.member")).toBeNull();
  });

  it("links a longer league's open table from the step, where a visitor further down finds their row", async () => {
    site();
    open(language, membersAddress(LEAGUE), FIND_YOURSELF);
    expect(
      await screen.findByRole("heading", { level: 1, name: picker.title }),
    ).toBeInTheDocument();
    const link = await screen.findByRole("link", { name: picker.findInTable });
    expect(link).toHaveAttribute("href", membersAddress(LEAGUE));
    await userEvent.setup().click(link);
    const table = await screen.findByRole("table", { name: members.caption(NAME) });
    expect(within(table).getByRole("link", { name: ROW.entry_name })).toHaveAttribute(
      "href",
      memberAddress(LEAGUE, ROW.entry),
    );
    expect(screen.queryByRole("heading", { name: picker.title })).toBeNull();
    expect(location()).toHaveTextContent(membersAddress(LEAGUE));
  });

  it("draws the table without asking where the league has no tree", async () => {
    site(false);
    open(language, membersAddress(LEAGUE), FIND_YOURSELF);
    expect(await screen.findByRole("table", { name: members.caption(NAME) })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: picker.title })).toBeNull();
  });
});

describe("the step's crossfade in a forwarded league", () => {
  let started: Array<Promise<void> | void> = [];
  let startedAt: number[] = [];
  beforeEach(() => {
    started = [];
    startedAt = [];
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      writable: true,
      value: vi.fn((update: () => Promise<void> | void) => {
        startedAt.push(performance.now());
        started.push(update());
        return {};
      }),
    });
  });
  afterEach(() => {
    delete (document as { startViewTransition?: unknown }).startViewTransition;
  });

  it("lets the new picture go once the visitor's own page, behind its own gate, is drawn", async () => {
    site();
    open("tr", membersAddress(LEAGUE), FIND_YOURSELF);
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: new RegExp(ROW.entry_name) }));
    expect(document.startViewTransition).toHaveBeenCalledOnce();
    let settledAt = Number.POSITIVE_INFINITY;
    await act(async () => {
      await started[0];
      settledAt = performance.now();
    });
    expect(screen.getByRole("heading", { level: 1, name: `Own page ${ROW.entry}` })).toBeVisible();
    // The step left as the page arrived, which ends the wait; the transition's own limit does not.
    expect(settledAt - startedAt[0]!).toBeLessThan(MOTION_MS.data);
  });
});

/**
 * Oyuncular for a league the site does not publish: the players beside the table's first page
 * of teams, behind the member step, and what the address shows where no capture's table stands
 * above it.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { STANDINGS_EXAMPLES } from "../../../fixtures/forwarder";
import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import {
  XRAY_CAPTURE,
  XRAY_ENTRIES,
  XRAY_NOW,
  xrayBundle,
  xrayCalendar,
  xrayForwarder,
  xrayTable,
} from "../../../testSupport/xrayLeague";
import { FIXTURES_QUERY } from "../../fixtures/data";
import type { DevicePlanTableRef } from "../directory";
import { ForwardedLeagueContext } from "../forwarded/ForwardedLeagueContext";
import { ForwardedTreeProvider } from "../forwarded/ForwardedTreeProvider";
import { standingsMembers } from "../forwarded/forwardedTree";
import { forwardedKeys } from "../forwarded/reads";
import type { FplLeagueStandings } from "../forwarder/documents";
import { squadFromBundle } from "../forwarder/squadReads";
import { leagueKeys } from "../queries";
import { ForwardedPlayersPage } from "./ForwardedPlayersPage";
import { PlayersPage } from "./PlayersPage";

const EXAMPLE = STANDINGS_EXAMPLES.first_page as FplLeagueStandings;
const LEAGUE = EXAMPLE.league.id;
const TABLE: DevicePlanTableRef = {
  path: `device/${XRAY_CAPTURE}/device-plan.json`,
  sha256: "0".repeat(64),
};
const table = { ...mockLeagueMembersEnvelope, payload: xrayTable() };
/** A visitor from the second page of a longer table. */
const FURTHER_DOWN = 42_000;

/** A first page of `teams` teams, of a table that goes on past it or does not. */
function page(teams: number, has_next: boolean): FplLeagueStandings {
  const [pattern] = EXAMPLE.results;
  return {
    ...EXAMPLE,
    has_next,
    results: Array.from({ length: teams }, (_, at) => ({
      ...pattern!,
      entry: 41_000 + at,
      entry_name: `Team ${at}`,
      player_name: `Manager ${at}`,
      rank: at + 1,
      rank_sort: at + 1,
    })),
  };
}

afterEach(() => {
  cleanup();
  forgetIdentity();
  sessionStorage.clear();
  localStorage.clear();
});

function mount({
  first,
  tree = true,
  fromFurtherDown = false,
}: {
  first: FplLeagueStandings;
  tree?: boolean;
  /** The visitor comes from their own team's page, which listed the second page's teams. */
  fromFurtherDown?: boolean;
}) {
  // Every team holds the synthetic league's base fifteen, and the visitor from further down
  // its last member's.
  const entryBundle = vi.fn<ReturnType<typeof xrayForwarder>["entryBundle"]>(
    async (entry, week) => ({
      ok: true,
      copy: null,
      document: {
        ...xrayBundle(XRAY_ENTRIES[entry === FURTHER_DOWN ? 9 : 0]!, week),
        entry_id: entry,
      },
    }),
  );
  const forwarder = {
    entryBundle,
    weekSquad: vi.fn(squadFromBundle(entryBundle)),
    liveWeek: xrayForwarder().liveWeek,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(leagueKeys.directory(), { leagues: [] });
  client.setQueryData(forwardedKeys.standings(LEAGUE, 1), first);
  if (first.has_next) {
    const [row] = first.results;
    const second = {
      ...first,
      page: 2,
      has_next: false,
      results: [{ ...row!, entry: FURTHER_DOWN, player_name: "Further Down", rank: 51 }],
    };
    client.setQueryData(forwardedKeys.standings(LEAGUE, 2), second);
    if (fromFurtherDown) {
      client.setQueryData(leagueKeys.members(LEAGUE), {
        ...mockLeagueMembersEnvelope,
        payload: { ...mockLeagueMembersEnvelope.payload, members: standingsMembers([second]) },
      });
    }
  }
  client.setQueryData(forwardedKeys.table(TABLE), table);
  client.setQueryData(FIXTURES_QUERY.queryKey, xrayCalendar());
  const drawn = (
    <ForwardedPlayersPage>
      <PlayersPage dependencies={{ forwarder, now: () => XRAY_NOW, players: async () => null }} />
    </ForwardedPlayersPage>
  );
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/${LEAGUE}/players`]}>
          <ForwardedLeagueContext.Provider
            value={{ leagueId: LEAGUE, leagueName: EXAMPLE.league.name, scoring: "classic" }}
          >
            {tree ? (
              <ForwardedTreeProvider
                leagueId={LEAGUE}
                leagueName={EXAMPLE.league.name ?? ""}
                tableRef={TABLE}
                table={table}
                fixtures={xrayCalendar()}
                pages={[first]}
              >
                {drawn}
              </ForwardedTreeProvider>
            ) : (
              drawn
            )}
          </ForwardedLeagueContext.Provider>
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return forwarder;
}

const headings = () =>
  screen.getAllByRole("columnheader").map((header) => header.textContent?.replace(/\s+/g, " "));
const rowOf = (name: RegExp) => screen.getByRole("rowheader", { name }).closest("tr")!;

/** The squads are read: every team counted holds Player 1. */
const counted = (count: string) =>
  waitFor(() => expect(within(rowOf(/^Player 1\b/)).getByText(count)).toBeTruthy(), {
    timeout: 4000,
  });

describe("Oyuncular in a league the site does not publish", () => {
  it("counts every team of a table that fits on one page", async () => {
    const first = page(12, false);
    claimIn(first.results[0]!.entry, LEAGUE, { managerName: "Manager 0" });
    mount({ first });
    await counted("12/12");
    expect(headings()).toContain("Ligde OH2");
  });

  it("names the first fifty teams of a longer table, and counts them alone", async () => {
    const first = page(50, true);
    // The visitor from further down the table, whose fifteen carries element 27.
    claimIn(FURTHER_DOWN, LEAGUE, { managerName: "Further Down" });
    mount({ first });
    await counted("50/50");
    expect(headings()).toContain("İlk 50 OH2");
    expect(headings()).not.toContain("Ligde OH2");
    // Their own player is marked as theirs, though none of the fifty holds him.
    expect(within(rowOf(/^Player 27\b/)).getByText("0/50")).toBeTruthy();
    expect(rowOf(/^Player 27\b/)).toHaveAttribute("data-mine");
  });

  it("counts the first fifty for a visitor who comes from a team on a later page, too", async () => {
    const first = page(50, true);
    claimIn(FURTHER_DOWN, LEAGUE, { managerName: "Further Down" });
    const forwarder = mount({ first, fromFurtherDown: true });
    await counted("50/50");
    // The fifty and the visitor, whose own fifteen marks the list.
    expect(new Set(forwarder.weekSquad.mock.calls.map(([entry]) => entry))).toEqual(
      new Set([...first.results.map((row) => row.entry), FURTHER_DOWN]),
    );
  });

  it("asks who the visitor is before a squad is read", async () => {
    const forwarder = mount({ first: page(12, false) });
    expect(await screen.findByText("Manager 0")).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 1, name: "Oyuncular" })).toBeNull();
    expect(forwarder.entryBundle).not.toHaveBeenCalled();
  });

  it("says the players cannot be read where no capture's table stands above the page", () => {
    const forwarder = mount({ first: page(12, false), tree: false });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Oyuncular okunamadı");
    expect(screen.getByRole("button", { name: "Yeniden oku" })).toBeTruthy();
    expect(forwarder.entryBundle).not.toHaveBeenCalled();
  });
});

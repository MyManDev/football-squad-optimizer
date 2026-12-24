/**
 * Lig Röntgeni for a league the site does not publish: the table's first page as the
 * league's teams, behind the member step, and what the address shows where no capture's
 * table stands above it.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { STANDINGS_EXAMPLES } from "../../../fixtures/forwarder";
import { mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { stubFetchByUrl } from "../../../testSupport/fetchByUrl";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import {
  XRAY_CAPTURE,
  XRAY_NOW,
  xrayCalendar,
  xrayForwarder,
  xrayTable,
} from "../../../testSupport/xrayLeague";
import { FIXTURES_QUERY } from "../../fixtures/data";
import type { DevicePlanTableRef } from "../directory";
import { ForwardedLeagueContext } from "../forwarded/ForwardedLeagueContext";
import { ForwardedTreeProvider } from "../forwarded/ForwardedTreeProvider";
import { forwardedKeys } from "../forwarded/reads";
import type { FplLeagueStandings } from "../forwarder/documents";
import { squadFromBundle } from "../forwarder/squadReads";
import { leagueKeys } from "../queries";
import { ForwardedXrayPage } from "./ForwardedXrayPage";
import { XRAY_COPY } from "./xrayCopy";
import { XrayPage } from "./XrayPage";

const FIRST = STANDINGS_EXAMPLES.first_page as FplLeagueStandings;
const LEAGUE = FIRST.league.id;
const TEAMS = FIRST.results.map((row) => row.entry);
const TABLE: DevicePlanTableRef = {
  path: `device/${XRAY_CAPTURE}/device-plan.json`,
  sha256: "0".repeat(64),
};
const table = { ...mockLeagueMembersEnvelope, payload: xrayTable() };

afterEach(() => {
  cleanup();
  forgetIdentity();
  sessionStorage.clear();
  localStorage.clear();
});

function mount({ tree = true }: { tree?: boolean } = {}) {
  const base = xrayForwarder();
  const entryBundle = vi.fn(base.entryBundle);
  const forwarder = {
    entryBundle,
    weekSquad: vi.fn(squadFromBundle(entryBundle)),
    liveWeek: vi.fn(base.liveWeek),
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(leagueKeys.directory(), { leagues: [] });
  client.setQueryData(forwardedKeys.standings(LEAGUE, 1), FIRST);
  client.setQueryData(forwardedKeys.table(TABLE), table);
  client.setQueryData(FIXTURES_QUERY.queryKey, xrayCalendar());
  const page = (
    <ForwardedXrayPage>
      <XrayPage
        dependencies={{
          forwarder,
          now: () => XRAY_NOW,
          figures: async () => null,
          players: async () => null,
        }}
      />
    </ForwardedXrayPage>
  );
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/${LEAGUE}/xray`]}>
          <ForwardedLeagueContext.Provider
            value={{ leagueId: LEAGUE, leagueName: FIRST.league.name, scoring: "classic" }}
          >
            {tree ? (
              <ForwardedTreeProvider
                leagueId={LEAGUE}
                leagueName={FIRST.league.name ?? ""}
                tableRef={TABLE}
                table={table}
                fixtures={xrayCalendar()}
                pages={[FIRST]}
              >
                {page}
              </ForwardedTreeProvider>
            ) : (
              page
            )}
          </ForwardedLeagueContext.Provider>
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return forwarder;
}

describe("Lig Röntgeni in a league the site does not publish", () => {
  it("counts the teams of the table's first page once the visitor has said who they are", async () => {
    claimIn(TEAMS[0]!, LEAGUE, { managerName: FIRST.results[0]!.player_name });
    const forwarder = mount();
    const rows = within(await screen.findByRole("table")).getAllByRole("row");
    expect(screen.getByRole("heading", { level: 1, name: "Lig Röntgeni" })).toBeTruthy();
    expect(within(rows[1]!).getByText(`${TEAMS.length}/${TEAMS.length}`)).toBeTruthy();
    const read = new Set(forwarder.entryBundle.mock.calls.map(([entry]) => entry));
    expect([...read].sort()).toEqual([...TEAMS].sort());
  });

  it("asks who the visitor is before a squad is read", async () => {
    const forwarder = mount();
    expect(await screen.findByText(FIRST.results[0]!.player_name)).toBeTruthy();
    expect(screen.queryByRole("heading", { level: 1, name: "Lig Röntgeni" })).toBeNull();
    expect(forwarder.entryBundle).not.toHaveBeenCalled();
  });

  it("says the squads cannot be read where no capture's table stands above the page, and reads the directory again when asked", async () => {
    const fetcher = stubFetchByUrl([]);
    const forwarder = mount({ tree: false });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(XRAY_COPY.tr.unreadable);
    expect(fetcher).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Yeniden oku" }));
    expect(fetcher.mock.calls.map(([url]) => url)).toContainEqual(
      expect.stringMatching(/data\/leagues\.json$/),
    );
    expect(forwarder.entryBundle).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });
});

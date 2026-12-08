import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../../fixtures/league";
import { LanguageProvider } from "../../i18n/LanguageProvider";
import { MESSAGES } from "../../i18n/messages";
import {
  claimIn,
  EXAMPLE_LEAGUE,
  forgetIdentity,
  stubTree,
  withLeague,
} from "../../testSupport/league";
import { LeagueDataMissing } from "../league/dataErrors";
import { LeagueMemberPage } from "../league/pages/LeagueMemberPage";
import { leagueKeys } from "../league/queries";
import type { LeagueViewEnvelope, Scoreboard } from "../league/types";
import { FIXTURES_QUERY } from "./data";
import { FixtureCalendarPage as FixturesPage } from "../league/pages/FixtureCalendarPage";
import { FIXTURES_COPY } from "./fixturesCopy";
import type { Fixture, FixturesPayload } from "./types";
import { clubWeeksAhead, weeksAhead } from "./weeks";

const ENTRY = 35249001;
const LEAGUE = EXAMPLE_LEAGUE.leagueId;
const NOW = Date.parse("2026-11-24T10:00:00Z");
const team = (team_id: number, short_name: string) => ({ team_id, short_name, name: short_name });
const fixture = (fixture_id: number, kickoff_utc: string | null): Fixture => ({
  fixture_id,
  kickoff_utc,
  finished: false,
  home: team(1, "ARS"),
  away: team(2, "AVL"),
  home_score: null,
  away_score: null,
});
const CALENDAR: FixturesPayload = {
  season: "2026-27",
  source_snapshot_id: "synthetic-review-calendar",
  captured_at_utc: "2026-11-24T09:00:00Z",
  current_gameweek: 11,
  unscheduled_count: 1,
  gameweeks: [
    {
      gameweek: 11,
      deadline_utc: "2026-11-21T11:00:00Z",
      fixtures: [fixture(1, "2026-11-21T12:30:00Z"), fixture(2, null)],
    },
    {
      gameweek: 12,
      deadline_utc: "2026-11-28T11:00:00Z",
      fixtures: [fixture(3, "2026-11-28T12:30:00Z")],
    },
  ],
};

function scoreboard(finished = true, checked = true): LeagueViewEnvelope<Scoreboard> {
  return {
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: "2026-11-24T09:00:00Z",
    source_kind: "live",
    payload: {
      season: "2026-27",
      league_id: LEAGUE,
      source_snapshot_id: "synthetic-review-scoreboard",
      captured_at_utc: "2026-11-24T09:00:00Z",
      cohort_snapshot_id: null,
      cohort_picks_snapshot_id: null,
      gameweeks: [
        {
          gameweek: 11,
          deadline_utc: CALENDAR.gameweeks[0]!.deadline_utc,
          finished,
          data_checked: checked,
          average_entry_score: null,
          highest_score: null,
          ours: null,
          top100: null,
          members: [],
          members_mean_net: null,
          members_counted: 0,
        },
      ],
      cumulative: {
        through_gameweek: null,
        gameweeks: [],
        members_mean_total_points: null,
        members_counted: 0,
        average_entry_score: null,
      },
    },
  };
}

const clients: QueryClient[] = [];
beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(NOW);
  claimIn(ENTRY);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("Not found", { status: 404 })),
  );
});
afterEach(() => {
  cleanup();
  for (const client of clients.splice(0)) client.clear();
  forgetIdentity();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function open(held: LeagueViewEnvelope<Scoreboard> | null, member = false, view = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  client.setQueryData(FIXTURES_QUERY.queryKey, CALENDAR);
  if (held) client.setQueryData(leagueKeys.scoreboard(LEAGUE), held);
  const squad = structuredClone(mockEntrySquadEnvelopes[ENTRY]!);
  squad.payload.gameweek = 11;
  const members = structuredClone(mockLeagueMembersEnvelope);
  members.payload.gameweek = 11;
  client.setQueryData(leagueKeys.entrySquad(LEAGUE, ENTRY), squad);
  client.setQueryData(leagueKeys.members(LEAGUE), members);
  stubTree({
    entrySquad: async () => squad,
    members: async () => members,
    entryAdviceIndex: async () => {
      throw new LeagueDataMissing("synthetic-review-index");
    },
    scoreboard: async () => held ?? scoreboard(),
  });
  const shown = render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="en">
        <MemoryRouter initialEntries={[`/league/${LEAGUE}/members/${ENTRY}${view}`]}>
          <FixturesPage />
          {member && (
            <Routes>
              <Route
                path="/league/:leagueId/members/:entryId"
                element={withLeague(<LeagueMemberPage />, { ...EXAMPLE_LEAGUE, gameweek: 11 })}
              />
            </Routes>
          )}
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return { ...shown, client };
}

const matrix = () => screen.getByRole("table", { name: FIXTURES_COPY.en.generalView });
const fixtureWeek = (week: number) =>
  within(matrix()).queryByRole("columnheader", {
    name: MESSAGES.en.common.gameweekShort(week),
  });
function railWeek(container: HTMLElement, week: number) {
  const rail = container.querySelector<HTMLElement>('[data-zone="fixtures-rail"]');
  return (
    rail &&
    within(rail).queryAllByRole("columnheader", {
      name: MESSAGES.en.leagueMembers.railWeekColumn(week),
    }).length > 0
  );
}

it("lands both real pages on GW12 for checked GW11 with an assigned undated fixture", async () => {
  const held = scoreboard();
  expect(weeksAhead(CALENDAR, NOW, held.payload.gameweeks).map((week) => week.gameweek)).toEqual([
    12,
  ]);
  expect(
    clubWeeksAhead(CALENDAR, "ARS", NOW, held.payload.gameweeks).map((week) => week.gameweek),
  ).toEqual([12]);
  const shown = open(held, true);
  await waitFor(() => expect(railWeek(shown.container, 12)).toBe(true));
  expect(fixtureWeek(12)).toBeInTheDocument();
  expect(fixtureWeek(11)).not.toBeInTheDocument();
  expect(railWeek(shown.container, 11)).toBe(false);
});

it("updates both visible weeks when the held completion flags arrive without a remount", async () => {
  const shown = open(scoreboard(false, false), true);
  await waitFor(() => expect(railWeek(shown.container, 11)).toBe(true));
  expect(fixtureWeek(11)).toBeInTheDocument();
  await act(async () => {
    shown.client.setQueryData(leagueKeys.scoreboard(LEAGUE), scoreboard());
  });
  await waitFor(() => expect(fixtureWeek(12)).toBeInTheDocument());
  expect(fixtureWeek(11)).not.toBeInTheDocument();
  expect(railWeek(shown.container, 12)).toBe(true);
  expect(railWeek(shown.container, 11)).toBe(false);
});

it("passes the same held flags through the fixture page's team view", async () => {
  const shown = open(scoreboard(), false, "?view=team&team=ARS");
  const card = shown.container.querySelector('[data-zone="fixtures-team"]')!;
  expect(card).toHaveTextContent(MESSAGES.en.common.gameweekShort(12));
  expect(card).not.toHaveTextContent(MESSAGES.en.common.gameweekShort(11));
});

it.each(["missing", "other-season", "other-league"] as const)(
  "retains the calendar week with %s held flags and issues no scoreboard request",
  async (kind) => {
    const held = kind === "missing" ? null : scoreboard();
    if (held && kind === "other-season") held.payload.season = "2024-25";
    if (held && kind === "other-league") held.payload.league_id = LEAGUE + 1;
    open(held);
    expect(fixtureWeek(11)).toBeInTheDocument();
    const calls = vi.mocked(fetch).mock.calls.map(([input]) => String(input));
    expect(calls.some((path) => path.includes("scoreboard.json"))).toBe(false);
  },
);

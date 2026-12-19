import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";

import { exampleBundle } from "../fixtures/forwarder";
import { mockEntryAdviceIndex } from "../fixtures/league";
import fixture from "../fixtures/weeklySuggestionHistory.json";
import { LanguageProvider } from "../i18n/LanguageProvider";
import { MESSAGES } from "../i18n/messages";
import { memberHistoryAddress } from "../lib/leagueAddresses";
import type { ReactElement } from "react";
import { EXAMPLE_LEAGUE, stubTree, withLeague } from "./league";
import { TEST_WEEK, testFixtures, testPicks, testWeek } from "./liveWeek";
import { FIXTURES_QUERY } from "../features/fixtures/data";
import type { LeagueTree } from "../features/league/data";
import { forwardedKeys } from "../features/league/forwarded/reads";
import { forwarder } from "../features/league/forwarder/client";
import type { SuggestionHistory } from "../features/league/history/historyData";
import { leagueKeys } from "../features/league/queries";
import type { EntryAdvice, LeagueViewEnvelope } from "../features/league/types";

export function openPlayedReview(
  page: ReactElement,
  scenario: "played" | "recorded" | "open" | "later" | "wrong" | "failed",
  startOnMember?: (inputs: ReturnType<typeof testWeek>) => ReactElement,
) {
  const inputs = testWeek({
    picks: testPicks().map((pick) => ({
      ...pick,
      minutes: pick.id === 10 ? 0 : 90,
      points: ({ 7: 5, 8: 3, 13: 4 } as Record<number, number>)[pick.id] ?? 0,
    })),
    fixtures: testFixtures().map((match) => ({ ...match, finished: true })),
    member: { transfer_cost: 8 },
  });
  const { member, fixtures, live } = inputs;
  const table = { ...inputs.table, gameweek: TEST_WEEK };
  const deadline = fixtures.gameweeks[0]!.deadline_utc;
  const next = fixtures.gameweeks[1]!.deadline_utc;
  vi.spyOn(Date, "now").mockReturnValue(
    scenario === "later"
      ? Date.parse(next)
      : Date.parse(deadline) + (scenario === "open" ? -60_000 : 60_000),
  );
  const league = {
    ...EXAMPLE_LEAGUE,
    season: live.season,
    gameweek: TEST_WEEK,
    devicePlan: {
      path: `device/${table.source_snapshot_id}/device-plan.json`,
      sha256: "a".repeat(64),
    },
  };
  const history = structuredClone(fixture) as unknown as SuggestionHistory;
  const previous = { ...history.payload.weeks[0]!, gameweek: TEST_WEEK - 1 };
  const current = {
    ...previous,
    gameweek: TEST_WEEK,
    status: "unsettled" as const,
    reason: "not_settled",
    deadline_utc: deadline,
    suggested: null,
    actual: null,
    net_difference: null,
    players: [],
    ...(scenario === "recorded"
      ? {
          advice_snapshot_id: table.source_snapshot_id,
          recorded_lineup: {
            starting_xi: table.players.slice(0, 11).map((player) => player.id),
            bench: table.players.slice(11).map((player) => player.id),
            captain: table.players[9]!.id,
            vice_captain: table.players[7]!.id,
            chip: null,
            transfer_hit_points: 4,
            moves: [],
          },
        }
      : {}),
  };
  history.payload = {
    ...history.payload,
    season: league.season,
    entry_id: member.entry_id,
    league_id: league.leagueId,
    weeks: [current, previous],
  };
  const envelope = <T,>(payload: T): LeagueViewEnvelope<T> => ({
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: deadline,
    source_kind: "live",
    payload,
  });
  const players = testPicks().map((pick, index) => {
    const player = table.players[index]!;
    return {
      player_id: player.id,
      name: player.name,
      short_name: player.short_name,
      team: player.team,
      position: pick.position,
    };
  });
  const plan: EntryAdvice = {
    league_id: league.leagueId,
    season: league.season,
    gameweek: TEST_WEEK,
    entry_id: member.entry_id,
    mode: "saf-puan",
    window: 1,
    source_snapshot_id: table.source_snapshot_id,
    moves: [],
    transfer_hit_points: 4,
    starting_xi: players.slice(0, 11),
    bench: players.slice(11),
    captain: players[9],
    vice_captain: players[7],
    data_quality: "complete",
    missing_fields: [],
  };
  const index = mockEntryAdviceIndex(member.entry_id).payload;
  const indexRead = vi
    .fn<LeagueTree["entryAdviceIndex"]>()
    .mockResolvedValue(envelope({ ...index, season: league.season, gameweek: TEST_WEEK }));
  const adviceRead = vi.fn<LeagueTree["entryAdvice"]>().mockResolvedValue(envelope(plan));
  stubTree({
    entryAdviceIndex: indexRead,
    entryAdvice: adviceRead,
    devicePlan: async () => envelope(table),
  });
  const readBundle = vi.spyOn(forwarder, "entryBundle").mockResolvedValue({
    ok: true,
    document: exampleBundle(member.entry_id, TEST_WEEK, {
      ...member,
      gameweek: scenario === "wrong" ? TEST_WEEK - 1 : TEST_WEEK,
    }),
    copy: null,
  });
  const readLive = vi
    .spyOn(forwarder, "liveWeek")
    .mockResolvedValue(
      scenario === "failed"
        ? { ok: false, reason: "network" }
        : { ok: true, document: live, copy: null },
    );
  const client = new QueryClient();
  client.setQueryData(leagueKeys.suggestionHistory(league.leagueId, member.entry_id), history);
  if (scenario !== "open") client.setQueryData(FIXTURES_QUERY.queryKey, fixtures);
  client.setQueryData(forwardedKeys.table(league.devicePlan), envelope(table));
  const network = vi.spyOn(globalThis, "fetch");
  render(
    <QueryClientProvider client={client}>
      <LanguageProvider initialLanguage="en">
        <MemoryRouter initialEntries={["/101"]}>
          {withLeague(
            <Routes>
              <Route
                path="/:entryId"
                element={
                  startOnMember ? (
                    <>
                      {startOnMember(inputs)}
                      {/* The menu's way to the history, which the shell draws around a page. */}
                      <Link to={memberHistoryAddress(league.leagueId, member.entry_id)}>
                        {MESSAGES.en.suggestionHistory.title}
                      </Link>
                    </>
                  ) : (
                    page
                  )
                }
              />
              <Route path="/league/:leagueId/members/:entryId/history" element={page} />
            </Routes>,
            league,
          )}
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
  return { readBundle, readLive, indexRead, adviceRead, network, client };
}

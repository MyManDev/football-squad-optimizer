/**
 * What the latest-week card may say, decided from the documents alone: the latest finished
 * week in whatever order the scoreboard lists it, the rank movement only as a count or as
 * unchanged, and the suggestion's score only from the member's own settled week.
 */

import { describe, expect, it } from "vitest";

import fixture from "../../../fixtures/weeklySuggestionHistory.json";
import { mockEntryAdviceEnvelope, mockEntrySquadEnvelopes } from "../../../fixtures/league";
import {
  exampleCalendar,
  exampleMember,
  exampleTable,
  forwardedLive,
} from "../../../fixtures/forwarder";
import { memberLiveScore } from "../live/memberLiveScore";
import type { SuggestionHistory } from "../history/historyData";
import type { EntrySquad, RankMovement, Scoreboard, ScoreboardGameweek } from "../types";
import { lastWeekResult, playedWeekResult } from "./lastWeekResult";
import type { TableNow } from "./tableNow";

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!.payload;

it("scores the advice with the member's held LIVE figures and its own hit, only for the played week", () => {
  const { gameweek, season } = SQUAD;
  const member = exampleMember(ENTRY, gameweek);
  const read = memberLiveScore({
    member,
    table: exampleTable({ season, gameweek, capture: SQUAD.source_snapshot_id! }),
    fixtures: exampleCalendar({ season, gameweek, deadline: "2026-08-21T17:30:00Z" }),
    live: forwardedLive("finished", gameweek),
  });
  if (!read.ok) throw new Error(read.reason);
  const { starting_xi, bench } = read.live.lineup;
  const plan = {
    ...mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1).payload,
    starting_xi,
    bench,
    source_snapshot_id: SQUAD.source_snapshot_id,
    transfer_hit_points: member.transfer_cost + 4,
    captain: starting_xi.find((p) => p.is_captain),
    vice_captain: starting_xi.find((p) => p.is_vice_captain),
  };
  expect(playedWeekResult(SQUAD, read.live, null, plan)).toMatchObject({
    gameweek,
    live: true,
    net: read.live.score.net,
    suggested: read.live.score.net - 4,
  });
  expect(playedWeekResult({ ...SQUAD, gameweek: gameweek + 1 }, read.live, null, plan)).toBeNull();
  expect(
    playedWeekResult(SQUAD, read.live, null, { ...plan, gameweek: gameweek - 1 })?.suggested,
  ).toBeNull();
  expect(playedWeekResult(SQUAD, null, null, plan)).toBeNull();
  const archived = history(gameweek, "unsettled");
  const saved = archived.payload.weeks[0]!;
  saved.advice_snapshot_id = SQUAD.source_snapshot_id;
  saved.recorded_lineup = {
    starting_xi: starting_xi.map((p) => p.player_id),
    bench: bench.map((p) => p.player_id),
    captain: plan.captain!.player_id,
    vice_captain: plan.vice_captain!.player_id,
    chip: null,
    transfer_hit_points: plan.transfer_hit_points,
    moves: [],
  };
  expect(playedWeekResult(SQUAD, read.live, null, null, archived)?.suggested).toBe(
    read.live.score.net - 4,
  );
  saved.recorded_lineup.vice_captain = -1;
  expect(playedWeekResult(SQUAD, read.live, null, null, archived)?.suggested).toBeNull();
});

function week(gameweek: number, patch: Partial<ScoreboardGameweek> = {}): ScoreboardGameweek {
  return {
    gameweek,
    deadline_utc: "2026-08-15T17:30:00Z",
    finished: true,
    data_checked: true,
    average_entry_score: 50,
    highest_score: 100,
    ours: null,
    top100: null,
    members: [
      { entry_id: ENTRY, points: 60 + gameweek, hit_cost: 0, net: 60 + gameweek, total_points: 0 },
    ],
    members_mean_net: 55,
    members_counted: 10,
    ...patch,
  };
}

function board(weeks: ScoreboardGameweek[]): Scoreboard {
  return {
    season: SQUAD.season,
    league_id: SQUAD.league_id,
    source_snapshot_id: "fpl-live-test",
    captured_at_utc: "2026-08-22T04:00:00Z",
    cohort_snapshot_id: null,
    cohort_picks_snapshot_id: null,
    gameweeks: weeks,
    cumulative: {
      through_gameweek: null,
      gameweeks: [],
      members_mean_total_points: null,
      members_counted: 0,
      average_entry_score: null,
    },
  };
}

function standing(movement: RankMovement, places: number | null, scored = 1): EntrySquad {
  return {
    ...SQUAD,
    scored_gameweek: scored,
    entry: { ...SQUAD.entry, movement, movement_places: places },
  };
}

function history(gameweek: number, status: "available" | "unsettled" = "available") {
  const value = structuredClone(fixture) as SuggestionHistory;
  value.payload.entry_id = ENTRY;
  // The fixture's suggestion: 24 gross less a 4-point hit, 20 net.
  Object.assign(value.payload.weeks[0]!, { gameweek, status });
  return value;
}

describe("the latest finished week", () => {
  it("keeps the current result when the new finished phase has no member data row", () => {
    const old = week(1);
    const newer = week(2, { data_checked: false, members: [] });
    expect(lastWeekResult(SQUAD, board([old, newer]), null)).toMatchObject({
      gameweek: 1,
      net: 61,
    });
    const landed = week(2, { data_checked: false });
    expect(lastWeekResult(SQUAD, board([old, landed]), null)).toMatchObject({
      gameweek: 2,
      net: 62,
    });
  });

  it("is the highest finished gameweek, whatever order the scoreboard lists them in", () => {
    const result = lastWeekResult(
      standing("up", 1, 3),
      board([week(3), week(1), week(4, { finished: false }), week(2)]),
      null,
    );
    expect(result).toMatchObject({ gameweek: 3, net: 63 });
  });

  it.each<[RankMovement, number | null, number, unknown]>([
    ["up", 2, 1, { movement: "up", places: 2 }],
    ["down", 1, 1, { movement: "down", places: 1 }],
    ["same", 0, 1, { movement: "same", places: 0 }],
    // Not a count of places, or not this week's standing: no movement is said.
    ["up", null, 1, null],
    ["same", null, 1, null],
    ["new", null, 1, null],
    ["unknown", null, 1, null],
    ["up", 2, 0, null],
  ])("says the movement %s %s (scored week %s) as %j", (movement, places, scored, expected) => {
    const result = lastWeekResult(standing(movement, places, scored), board([week(1)]), null);
    expect(result?.movement).toEqual(expected);
  });

  it("takes a forwarded league's movement from its table's row for the same week", () => {
    // A forwarded league's squad document scores no week; its table's row states the game's
    // movement for the week the table is of.
    const forwarded: EntrySquad = {
      ...SQUAD,
      scored_gameweek: null,
      entry: { ...SQUAD.entry, movement: "unknown", movement_places: null },
    };
    const table = (scored: number, movement: RankMovement, places: number | null): TableNow => ({
      scored_gameweek: scored,
      members: [{ ...SQUAD.entry, movement, movement_places: places }],
    });
    const at = (squad: EntrySquad, held: TableNow | null) =>
      lastWeekResult(squad, board([week(1)]), null, held)?.movement;
    expect(at(forwarded, table(1, "up", 3))).toEqual({ movement: "up", places: 3 });
    // Another week's table, or none, says nothing of this week's movement.
    expect(at(forwarded, table(2, "up", 3))).toBeNull();
    expect(at(forwarded, null)).toBeNull();
    // A squad document that scored this week states it itself.
    expect(at(standing("down", 1, 1), table(1, "up", 3))).toEqual({
      movement: "down",
      places: 1,
    });
  });

  it("takes the suggestion's net only from the member's own settled week", () => {
    const at = (value: SuggestionHistory | null) =>
      lastWeekResult(SQUAD, board([week(1)]), value)?.suggested;
    expect(at(history(1))).toBe(20);
    expect(at(history(2))).toBeNull();
    // Not settled is not a score, even with a figure left in the row.
    expect(at(history(1, "unsettled"))).toBeNull();
    const unscored = history(1);
    unscored.payload.weeks[0]!.suggested = null;
    expect(at(unscored)).toBeNull();
    const otherMember = history(1);
    otherMember.payload.entry_id = 35249002;
    expect(at(otherMember)).toBeNull();
    const otherSeason = history(1);
    otherSeason.payload.season = "2025-26";
    expect(at(otherSeason)).toBeNull();
    expect(at(null)).toBeNull();
  });

  it("states no mean that counts no member", () => {
    const result = lastWeekResult(SQUAD, board([week(1, { members_counted: 0 })]), null);
    expect(result?.leagueMean).toBeNull();
    expect(result?.gameAverage).toBe(50);
  });
});

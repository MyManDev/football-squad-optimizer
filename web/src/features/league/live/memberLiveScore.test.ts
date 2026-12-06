import { describe, expect, it } from "vitest";

import {
  exampleCalendar,
  exampleMember,
  exampleTable,
  forwardedLive,
  LIVE_EXAMPLES,
  type LiveExample,
} from "../../../fixtures/forwarder";
import { scoreMemberWeek } from "../../liveScore/officialScoring";
import { testFixtures, testPicks, testWeek } from "../../../testSupport/liveWeek";
import { memberLiveScore } from "./memberLiveScore";

const SEASON = "2026-27";
const inputs = (name: LiveExample) => ({
  live: forwardedLive(name, 6),
  member: exampleMember(101, 6),
  table: exampleTable({ season: SEASON, gameweek: 7, capture: "synthetic-capture" }),
  fixtures: exampleCalendar({ season: SEASON, gameweek: 6, deadline: "2026-10-10T10:00:00Z" }),
});

describe("the member's live week from the forwarder and the capture's table", () => {
  it.each(["in_progress", "finished"] as const)(
    "scores the %s example as the contract's own resolved form scores",
    (name) => {
      const result = memberLiveScore(inputs(name));
      if (!result.ok) throw new Error(result.reason);
      const { members, ...example } = LIVE_EXAMPLES[name];
      expect(result.live.score).toEqual(scoreMemberWeek(example, members![0]));
      expect(result.live.gameweek).toBe(6);
      expect(result.live.score.bonus_confirmed).toBe(name === "finished");
      expect(result.live.names.get(7)).toBe("Player 7");
      expect(result.live.names.size).toBe(15);
      const { live, member, table } = inputs(name);
      const picked = [...result.live.lineup.starting_xi, ...result.live.lineup.bench];
      expect(picked.map((player) => player.player_id)).toEqual(
        member.pick_order.map((id) => table.players.find((player) => player.element_id === id)!.id),
      );
      expect(picked.map((player) => player.event_points)).toEqual(
        member.pick_order.map(
          (id) => live.elements.find((player) => player.element_id === id)!.points,
        ),
      );
      // The forecast is the fielded eleven's expected points, captain doubled, less the hit.
      const starters = result.live.lineup.starting_xi;
      const expected =
        starters.reduce(
          (sum, player) => sum + player.expected_points * (player.is_captain ? 2 : 1),
          0,
        ) - member.transfer_cost;
      expect(result.live.forecast).toBeCloseTo(expected, 6);
    },
  );

  it("refuses a member week of another gameweek", () => {
    expect(memberLiveScore({ ...inputs("in_progress"), member: exampleMember(101, 5) })).toEqual({
      ok: false,
      reason: "other_week",
    });
  });

  it("refuses a table or a calendar of another season", () => {
    const base = inputs("in_progress");
    expect(memberLiveScore({ ...base, table: { ...base.table, season: "2025-26" } })).toEqual({
      ok: false,
      reason: "other_season",
    });
    expect(memberLiveScore({ ...base, fixtures: { ...base.fixtures, season: "2025-26" } })).toEqual(
      { ok: false, reason: "other_season" },
    );
  });

  it("refuses the tree's copy of the table, which names no element ids", () => {
    const base = inputs("finished");
    const copy = { ...base.table, contract_version: "league_device_plan_v1" as const };
    expect(memberLiveScore({ ...base, table: copy })).toEqual({
      ok: false,
      reason: "table_without_element_ids",
    });
  });

  it("refuses a pick the table does not name", () => {
    const base = inputs("finished");
    const table = {
      ...base.table,
      players: base.table.players.filter((player) => player.element_id !== 12),
    };
    expect(memberLiveScore({ ...base, table })).toEqual({
      ok: false,
      reason: "pick_not_in_table",
    });
  });

  it("refuses a pick whose club the calendar does not name", () => {
    const base = inputs("finished");
    const fixtures = {
      ...base.fixtures,
      gameweeks: base.fixtures.gameweeks.map((week) => ({
        ...week,
        fixtures: week.fixtures.slice(1),
      })),
    };
    expect(memberLiveScore({ ...base, fixtures })).toEqual({
      ok: false,
      reason: "club_not_in_calendar",
    });
  });

  it("passes the scorer's refusal on, for a pick the live week does not carry", () => {
    const base = inputs("finished");
    const live = {
      ...base.live,
      elements: base.live.elements.filter((row) => row.element_id !== 3),
    };
    expect(memberLiveScore({ ...base, live })).toEqual({
      ok: false,
      reason: "score_refused",
      detail: "missing_pick",
    });
  });
});

describe("the points of the pick that carries the armband", () => {
  // Every match over: the captain (10) scored 8, the vice (7) 5, another starter (6) 3.
  const week = (minutes: Record<number, number>, member: Parameters<typeof testWeek>[0]) =>
    testWeek({
      picks: testPicks().map((pick) => ({
        ...pick,
        minutes: minutes[pick.id] ?? 90,
        points: (minutes[pick.id] ?? 90) === 0 ? 0 : ({ 10: 8, 7: 5, 6: 3 }[pick.id] ?? 0),
      })),
      fixtures: testFixtures().map((fixture) => ({ ...fixture, finished: true })),
      sourceTime: "2026-11-21T22:00:00Z",
      ...member,
    });
  const shown = (input: ReturnType<typeof testWeek>) => {
    const result = memberLiveScore(input);
    if (!result.ok) throw new Error(result.reason);
    const { lineup } = result.live;
    return Object.fromEntries(
      [...lineup.starting_xi, ...lineup.bench].map((player) => [
        player.player_id - 9000,
        player.event_points,
      ]),
    );
  };

  it("doubles the captain's points and leaves every other pick's as scored", () => {
    expect(shown(week({}, {}))).toMatchObject({ 10: 16, 7: 5, 6: 3, 1: 0 });
  });

  it("triples them under the triple captain", () => {
    expect(shown(week({}, { member: { active_chip: "3xc" } }))).toMatchObject({ 10: 24, 7: 5 });
  });

  it("moves to the vice-captain when the captain did not play", () => {
    expect(shown(week({ 10: 0 }, {}))).toMatchObject({ 10: 0, 7: 10, 6: 3 });
  });
});

describe("the member's points being the week's own", () => {
  // The evening of a played day: every match is past its window and every pick has played.
  const played = (finished: readonly number[]) =>
    testWeek({
      picks: testPicks().map((pick) => ({ ...pick, minutes: 90 })),
      fixtures: testFixtures().map((fixture) => ({
        ...fixture,
        finished: finished.includes(fixture.id),
      })),
      sourceTime: "2026-11-21T22:00:00Z",
    });
  const final = (input: ReturnType<typeof played>) => {
    const result = memberLiveScore(input);
    if (!result.ok) throw new Error(result.reason);
    return result.live;
  };

  it("waits for FPL to finish every match of the member's clubs, whatever the windows say", () => {
    // Over by the window, but FPL has checked no bonus: the points are still live.
    expect(final(played([]))).toMatchObject({ matchesOver: 3, pointsFinal: false });
    expect(final(played([101, 102])).pointsFinal).toBe(false);
    const done = final(played([101, 102, 103]));
    expect(done.score.bonus_confirmed).toBe(true);
    expect(done.pointsFinal).toBe(true);
  });

  it("leaves out a match none of the member's clubs plays", () => {
    // A fourth match of two other clubs, still to be finished by FPL.
    const input = testWeek({
      picks: testPicks().map((pick) => ({ ...pick, minutes: 90 })),
      fixtures: [
        ...testFixtures().map((fixture) => ({ ...fixture, finished: true })),
        { id: 104, home: 7, away: 8, kickoff: "2026-11-21T20:00:00Z", finished: false },
      ],
      sourceTime: "2026-11-21T20:30:00Z",
    });
    const live = final(input);
    expect(live.score.bonus_confirmed).toBe(false);
    expect(live.pointsFinal).toBe(true);
  });
});

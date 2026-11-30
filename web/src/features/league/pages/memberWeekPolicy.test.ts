import { describe, expect, it } from "vitest";
import type { Fixture, FixturesPayload } from "../../fixtures/types";
import { livePhase, liveWindow } from "../../liveScore/liveWindow";
import { memberWeekPolicy, nextOpenWeek, topBarWeek } from "./memberWeekPolicy";

it("keeps published targets when the calendar is missing instead of treating it as season end", () => {
  const published = { gameweek: 11, season: "2026-27", league_id: 1 };
  const state = memberWeekPolicy(published, null, null, Date.parse("2026-11-27T12:00:00Z"));
  expect(state.phase).toBe("unavailable");
  expect(state.planClosed).toBeNull();
  expect(state.weeks).toMatchObject({ plan: 11, topBar: 11, resources: 11, memberRail: 11 });
});

it("does not close a published plan against another season's calendar", () => {
  const state = memberWeekPolicy(
    { gameweek: 11, season: "2026-27", league_id: 1 },
    {
      season: "2024-25",
      source_snapshot_id: "synthetic-other-season",
      captured_at_utc: "2024-11-01T00:00:00Z",
      current_gameweek: 11,
      unscheduled_count: 0,
      gameweeks: [{ gameweek: 11, deadline_utc: "2024-11-21T11:00:00Z", fixtures: [] }],
    },
    null,
    Date.parse("2026-11-27T12:00:00Z"),
  );
  expect(state.planClosed).toBeNull();
  expect(state.weeks.plan).toBe(11);
  expect(state.weeks.resources).toBe(11);
});

describe("the week the top bar names, against the week LIVE names", () => {
  const season = "2026-27";
  const match = (id: number, kickoff: string): Fixture => ({
    fixture_id: id,
    kickoff_utc: kickoff,
    home: { team_id: 2 * id - 1, name: `Club ${2 * id - 1}`, short_name: `C${2 * id - 1}` },
    away: { team_id: 2 * id, name: `Club ${2 * id}`, short_name: `C${2 * id}` },
    finished: false,
    home_score: null,
    away_score: null,
  });
  // A midweek round: week 12 over a weekend, week 13 from a Tuesday, week 14 on the Saturday.
  const calendar: FixturesPayload = {
    season,
    source_snapshot_id: "synthetic-midweek",
    captured_at_utc: "2026-11-27T10:00:00Z",
    current_gameweek: 12,
    unscheduled_count: 0,
    gameweeks: [
      {
        gameweek: 12,
        deadline_utc: "2026-11-27T18:30:00Z",
        fixtures: [
          match(1, "2026-11-28T12:30:00Z"),
          match(2, "2026-11-28T15:00:00Z"),
          match(3, "2026-11-29T16:30:00Z"),
        ],
      },
      {
        gameweek: 13,
        deadline_utc: "2026-12-01T18:30:00Z",
        fixtures: [match(4, "2026-12-01T19:30:00Z"), match(5, "2026-12-02T20:00:00Z")],
      },
      {
        gameweek: 14,
        deadline_utc: "2026-12-05T11:00:00Z",
        fixtures: [match(6, "2026-12-05T12:30:00Z")],
      },
    ],
  };
  /** The bar of a page whose published week is `tree`, at `time`, as the member page draws it. */
  const bar = (time: string, tree = 12, fixtures: FixturesPayload = calendar) => {
    const state = memberWeekPolicy(
      { gameweek: tree, season, league_id: 1 },
      fixtures,
      null,
      Date.parse(time),
    );
    return topBarWeek(state, fixtures, season, {
      gameweek: tree,
      deadline: state.planDeadline,
      passed: state.planClosed === true,
    });
  };
  /**
   * LIVE's own week from the same calendar and clock, as its page names it: the week it
   * follows while one is being played, and otherwise the week it waits for.
   */
  const live = (time: string, fixtures: FixturesPayload = calendar) => {
    const phase = livePhase(fixtures, Date.parse(time));
    return phase.on ? liveWindow(fixtures, Date.parse(time)).gameweek : phase.nextGameweek;
  };

  it("is the published week, counting down, while its deadline is open", () => {
    const time = "2026-11-27T12:00:00Z";
    expect(bar(time)).toEqual({ gameweek: 12, deadline: "2026-11-27T18:30:00Z", passed: false });
    expect(live(time)).toBe(12);
  });

  it("stays on the published week from its deadline to its first kickoff, as LIVE does", () => {
    const time = "2026-11-27T20:00:00Z";
    expect(bar(time)).toEqual({ gameweek: 12, deadline: "2026-11-27T18:30:00Z", passed: true });
    expect(live(time)).toBe(12);
  });

  it("stays on the published week while its matches are played, as LIVE does", () => {
    for (const time of ["2026-11-28T13:00:00Z", "2026-11-28T22:00:00Z", "2026-11-29T18:00:00Z"]) {
      expect(bar(time)).toEqual({ gameweek: 12, deadline: "2026-11-27T18:30:00Z", passed: true });
      expect(live(time)).toBe(12);
    }
  });

  it("moves on to the coming week with LIVE once the week's last match is over", () => {
    // The last match kicked off at 16:30; LIVE follows it until three hours after.
    expect(bar("2026-11-29T19:29:59Z").gameweek).toBe(12);
    expect(live("2026-11-29T19:29:59Z")).toBe(12);
    const time = "2026-11-29T19:30:00Z";
    expect(bar(time)).toEqual({ gameweek: 13, deadline: "2026-12-01T18:30:00Z", passed: false });
    expect(live(time)).toBe(13);
  });

  it("names the next week, its deadline passed, when that deadline comes before the publish", () => {
    // Week 13's deadline has passed and the tree is still on week 12: before its first
    // kickoff, while it is played, and once it is over.
    for (const time of ["2026-12-01T19:00:00Z", "2026-12-01T21:00:00Z"]) {
      expect(bar(time)).toEqual({ gameweek: 13, deadline: "2026-12-01T18:30:00Z", passed: true });
      expect(live(time)).toBe(13);
    }
    const time = "2026-12-03T09:00:00Z";
    expect(bar(time)).toEqual({ gameweek: 14, deadline: "2026-12-05T11:00:00Z", passed: false });
    expect(live(time)).toBe(14);
  });

  it("names the published week before its deadline, though LIVE still plays the week before", () => {
    // Week 13 published on the Sunday, before week 12's last match: the page decides week 13.
    const time = "2026-11-29T17:00:00Z";
    expect(bar(time, 13)).toEqual({
      gameweek: 13,
      deadline: "2026-12-01T18:30:00Z",
      passed: false,
    });
    expect(live(time)).toBe(12);
  });

  it("keeps the passed week where the calendar names none after the one played", () => {
    const short = { ...calendar, gameweeks: calendar.gameweeks.slice(0, 1) };
    const time = "2026-11-30T12:00:00Z";
    expect(bar(time, 12, short)).toEqual({
      gameweek: 12,
      deadline: "2026-11-27T18:30:00Z",
      passed: true,
    });
    expect(live(time, short)).toBeNull();
  });

  it("leaves the published week as it is without a calendar of the same season", () => {
    const other = { ...calendar, season: "2025-26" };
    expect(bar("2026-11-30T12:00:00Z", 12, other)).toEqual({
      gameweek: 12,
      deadline: null,
      passed: false,
    });
  });
});

describe("the next week whose deadline is ahead", () => {
  const calendar = {
    season: "2026-27",
    source_snapshot_id: "synthetic-midweek",
    captured_at_utc: "2026-11-27T10:00:00Z",
    current_gameweek: 12,
    unscheduled_count: 0,
    gameweeks: [
      { gameweek: 14, deadline_utc: "2026-12-05T11:00:00Z", fixtures: [] },
      { gameweek: 12, deadline_utc: "2026-11-27T18:30:00Z", fixtures: [] },
      { gameweek: 13, deadline_utc: "2026-12-01T18:30:00Z", fixtures: [] },
    ],
  };

  it("is the first week by number whose deadline the clock has not reached", () => {
    const at = (time: string) => nextOpenWeek(calendar, "2026-27", Date.parse(time));
    expect(at("2026-11-30T12:00:00Z")).toEqual({
      gameweek: 13,
      deadline: "2026-12-01T18:30:00Z",
    });
    expect(at("2026-12-01T18:30:00Z")).toEqual({
      gameweek: 14,
      deadline: "2026-12-05T11:00:00Z",
    });
    expect(at("2026-12-06T12:00:00Z")).toBeNull();
    expect(nextOpenWeek(calendar, "2025-26", Date.parse("2026-11-30T12:00:00Z"))).toBeNull();
    expect(nextOpenWeek(null, "2026-27", Date.parse("2026-11-30T12:00:00Z"))).toBeNull();
  });
});

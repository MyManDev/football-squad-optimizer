import { describe, expect, it } from "vitest";
import { memberWeekPolicy, topBarWeek } from "./memberWeekPolicy";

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

describe("the week the top bar names", () => {
  const published = { gameweek: 12, season: "2026-27", league_id: 1 };
  const calendar = {
    season: "2026-27",
    source_snapshot_id: "synthetic-midweek",
    captured_at_utc: "2026-11-27T10:00:00Z",
    current_gameweek: 12,
    unscheduled_count: 0,
    gameweeks: [
      { gameweek: 12, deadline_utc: "2026-11-27T18:30:00Z", fixtures: [] },
      { gameweek: 13, deadline_utc: "2026-12-01T18:30:00Z", fixtures: [] },
      { gameweek: 14, deadline_utc: "2026-12-05T11:00:00Z", fixtures: [] },
    ],
  };
  const at = (time: string) => {
    const state = memberWeekPolicy(published, calendar, null, Date.parse(time));
    return topBarWeek(state, calendar, "2026-27", {
      gameweek: 12,
      deadline: state.planDeadline,
      passed: state.planClosed === true,
    });
  };

  it("is the published week while its deadline is open", () => {
    expect(at("2026-11-27T12:00:00Z")).toEqual({
      gameweek: 12,
      deadline: "2026-11-27T18:30:00Z",
      passed: false,
    });
  });

  it("is the coming week, with its open deadline, once the published one has passed", () => {
    expect(at("2026-11-30T12:00:00Z")).toEqual({
      gameweek: 13,
      deadline: "2026-12-01T18:30:00Z",
      passed: false,
    });
    // The publish waits on week 13 too: the bar moves on to week 14.
    expect(at("2026-12-02T12:00:00Z")).toEqual({
      gameweek: 14,
      deadline: "2026-12-05T11:00:00Z",
      passed: false,
    });
  });

  it("keeps the passed week where the calendar names none after it", () => {
    const state = memberWeekPolicy(published, calendar, null, Date.parse("2026-12-06T12:00:00Z"));
    expect(
      topBarWeek(state, calendar, "2026-27", {
        gameweek: 12,
        deadline: state.planDeadline,
        passed: true,
      }),
    ).toEqual({ gameweek: 12, deadline: "2026-11-27T18:30:00Z", passed: true });
  });
});

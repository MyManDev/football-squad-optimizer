import { describe, expect, it } from "vitest";

import type { Fixture, FixturesPayload } from "../../../fixtures/types";
import type { ChipName } from "../../chipShape";
import { keptChips, outlook, type Outlook } from "./secondHalf";

const SEASON = "2026-27";
const ALL: ChipName[] = ["wildcard", "freehit", "bboost", "3xc"];
const span = (first: number, last: number) =>
  Array.from({ length: last - first + 1 }, (_, index) => first + index);

const team = (club: string) => ({ team_id: club.charCodeAt(0), name: club, short_name: club });
const match = (home: string, away: string): Fixture => ({
  fixture_id: 1,
  kickoff_utc: null,
  home: team(home),
  away: team(away),
  finished: false,
  home_score: null,
  away_score: null,
});
const EVEN = [match("A", "B"), match("C", "D"), match("E", "F")];
/** Six clubs with a match each in every week, but for the weeks a case changes. */
const list = (odd: Record<number, Fixture[]> = {}, unscheduled = 0): FixturesPayload => ({
  season: SEASON,
  source_snapshot_id: "capture",
  captured_at_utc: "2027-01-02T02:00:00Z",
  current_gameweek: 20,
  unscheduled_count: unscheduled,
  gameweeks: span(19, 38).map((gameweek) => ({
    gameweek,
    deadline_utc: "2027-01-05T18:00:00Z",
    fixtures: odd[gameweek] ?? EVEN,
  })),
});
/** Both cup weekends shown, with the matches they took away back in other weeks. */
const CUPS = { 30: [match("A", "B"), match("C", "D")], 33: [match("A", "B")] };

describe("the rest of a second half", () => {
  it("holds the cups' weeks until the fixture list shows them", () => {
    const seen = outlook(SEASON, 20, list())!;
    expect(Object.fromEntries(seen.expected)).toEqual({
      30: "blank",
      32: "double",
      33: "blank",
      35: "double",
      36: "double",
    });
    expect(seen.waits).toEqual({ freehit: [33, 35], wildcard: [34], bboost: [36] });
    // One weekend shown, the other not: what is shown is no longer expected.
    const half = outlook(SEASON, 27, list({ 30: CUPS[30], 32: [...EVEN, match("E", "A")] }))!;
    expect([...half.expected.keys()].sort()).toEqual([33, 35, 36]);
    // A weekend already behind is nobody's to wait for.
    expect([...outlook(SEASON, 31, list())!.expected.keys()].sort()).toEqual([32, 33, 35, 36]);
  });

  it("is what the list says once it shows both weekends and every match has a date", () => {
    const back = {
      ...CUPS,
      35: [...EVEN, match("E", "A")],
      37: [...EVEN, match("C", "F"), match("D", "E")],
    };
    const seen = outlook(SEASON, 28, list(back))!;
    expect(seen.expected.size).toBe(0);
    // The fullest double is the Bench Boost's, and the Wildcard comes the week before it.
    expect(seen.waits).toEqual({ freehit: [30, 33, 35], wildcard: [36], bboost: [37] });
    // A match still waiting for its date can make any of the free midweeks a double one.
    expect(outlook(SEASON, 28, list(back, 1))!.expected.get(36)).toBe("double");
    // With no double left ahead there is nothing to wait for but a blank.
    expect(outlook(SEASON, 28, list(CUPS))!.waits).toEqual({ freehit: [30, 33] });
  });

  it("has the Wildcard before all the double weeks in a row with the fullest, not a small one", () => {
    const one = [...EVEN, match("E", "A")];
    const two = [...EVEN, match("C", "F"), match("D", "E")];
    const waits = (odd: Record<number, Fixture[]>) =>
      outlook(SEASON, 31, list({ ...CUPS, ...odd }))!.waits;
    expect(waits({ 35: one, 36: two })).toEqual({
      freehit: [33, 35],
      wildcard: [34],
      bboost: [36],
    });
    // A small double of its own in 32 is no reason to rebuild now.
    expect(waits({ 32: one, 36: two })).toEqual({
      freehit: [32, 33],
      wildcard: [35],
      bboost: [36],
    });
  });

  it("names each later week once and in order, also one that is blank and double", () => {
    const mixed = {
      33: [match("A", "B"), match("A", "C")],
      36: [...EVEN, match("E", "A"), match("C", "F")],
    };
    const small = {
      35: [...EVEN, match("E", "A"), match("C", "F")],
      36: [...EVEN, match("E", "A")],
    };
    expect(outlook(SEASON, 31, list({ ...CUPS, ...mixed }))!.waits.freehit).toEqual([33]);
    const full = { 37: [...EVEN, match("A", "C"), match("B", "D"), match("E", "A")] };
    expect(outlook(SEASON, 31, list({ ...CUPS, ...small, ...full }))!.waits).toEqual({
      freehit: [33, 35, 36],
      wildcard: [34],
      bboost: [37],
    });
  });

  it("still expects a cup weekend that only holds somebody else's second match", () => {
    const early = list({ 30: CUPS[30], 33: [...EVEN, match("E", "A")] });
    const seen = outlook(SEASON, 31, early)!;
    expect(seen.expected.get(33)).toBe("blank");
    expect(seen.waits).toEqual({ freehit: [33, 35], wildcard: [34], bboost: [36] });
  });

  it("is not known in a first half, or in a season without its cup weeks", () => {
    expect(outlook(SEASON, 19, list())).toBeNull();
    expect(outlook("2025-26", 25, { ...list(), season: "2025-26" })).toBeNull();
  });
});

describe("the chips a calendar can keep", () => {
  const ahead = outlook(SEASON, 20, list())!;
  const kept = (
    weeks: number[],
    chips = ALL,
    captain: (gameweek: number) => number = () => 8,
    seen: Outlook = ahead,
  ) => keptChips(SEASON, seen, { chips, weeks }, captain);

  it("wait for the cups' weeks, the Wildcard for the one before the doubles", () => {
    expect(kept(span(20, 24))).toMatchObject({
      freehit: [
        { gameweek: 33, worth: 15 },
        { gameweek: 35, worth: 15 },
      ],
      wildcard: [{ gameweek: 34, worth: 20 }],
      bboost: [{ gameweek: 36, worth: 20 }],
    });
    // Past the blank week a Free Hit still has a double one to wait for.
    expect(kept(span(32, 33)).freehit).toEqual([{ gameweek: 35, worth: 15 }]);
  });

  it("keep a Triple Captain for his captain's best weeks, less dearly every week", () => {
    const captain = (gameweek: number) =>
      ({ 27: 9, 32: 10, 33: 20, 36: 9.5, 37: 8.5, 38: 8.2 })[gameweek] ?? 8;
    // Eighteen points' hope over eighteen weeks, four of them gone when these are over. The
    // blank week is not his.
    expect(kept(span(20, 24), ALL, captain)["3xc"]).toEqual([
      { gameweek: 27, worth: 13 },
      { gameweek: 32, worth: 14 },
      { gameweek: 36, worth: 13.5 },
      { gameweek: 37, worth: 12.5 },
      { gameweek: 38, worth: expect.closeTo(12.2) as number },
    ]);
    // Once the hope of a better week is less than the best of them, they count as they are.
    expect(kept(span(26, 29), ["3xc"], captain)["3xc"]).toContainEqual({ gameweek: 32, worth: 10 });
  });

  it("are none once a chip's week is inside the calendar, or the season ends with it", () => {
    expect(Object.keys(kept(span(32, 36)))).toEqual(["3xc"]);
    expect(kept(span(34, 38))).toEqual({});
  });
});

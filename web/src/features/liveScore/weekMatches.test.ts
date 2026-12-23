import { describe, expect, it } from "vitest";

import { testActivity, testWeek } from "../../testSupport/liveWeek";
import { WeekLiveError } from "./weekLive";
import { weekMatches, type LiveMatch } from "./weekMatches";

const input = testWeek();
const MATCHES: LiveMatch[] = [
  { id: 101, started: true, full_time: true, minute: 90, home_score: 2, away_score: 1 },
  { id: 102, started: true, full_time: false, minute: 40, home_score: 0, away_score: 1 },
  { id: 103, started: false, full_time: false, minute: 0, home_score: null, away_score: null },
];

function view(matches: unknown = MATCHES, extra: Record<string, unknown> = {}) {
  return {
    contract_version: "week_matches_v1",
    week: input.live,
    activity: testActivity(input),
    matches,
    ...extra,
  };
}

describe("the live week's matches view", () => {
  it("reads the score, the activity and each match as they stand", () => {
    const read = weekMatches(view());
    expect(read.week).toEqual(input.live);
    expect(read.activity).not.toBeNull();
    expect(read.matches).toEqual(MATCHES);
  });

  it("is a view without matches where the forwarder names none", () => {
    expect(weekMatches(view(null)).matches).toBeNull();
  });

  it.each([
    ["a match of another fixture", [...MATCHES.slice(0, 2), { ...MATCHES[2]!, id: 999 }]],
    ["a fixture without its match", MATCHES.slice(0, 2)],
    ["a fixture twice", [...MATCHES.slice(0, 2), MATCHES[1]]],
    ["one side's score alone", [{ ...MATCHES[0]!, away_score: null }, ...MATCHES.slice(1)]],
    ["a negative score", [{ ...MATCHES[0]!, home_score: -1 }, ...MATCHES.slice(1)]],
    ["a minute that is not whole", [{ ...MATCHES[0]!, minute: 45.5 }, ...MATCHES.slice(1)]],
    ["a score before the kickoff", [...MATCHES.slice(0, 2), { ...MATCHES[2]!, home_score: 0 }]],
    [
      "a match over before the kickoff",
      [...MATCHES.slice(0, 2), { ...MATCHES[2]!, full_time: true }],
    ],
    ["a field FPL writes", [{ ...MATCHES[0]!, team_h_score: 2 }, ...MATCHES.slice(1)]],
    ["a missing field", [{ ...MATCHES[0]!, minute: undefined }, ...MATCHES.slice(1)]],
    ["no list", { 101: MATCHES[0] }],
  ])("keeps the score and the activity but names no matches with %s", (_, matches) => {
    const read = weekMatches(view(matches));
    expect(read.week).toEqual(input.live);
    expect(read.activity).not.toBeNull();
    expect(read.matches).toBeNull();
  });

  it.each([
    ["another contract", { contract_version: "week_activity_v1" }],
    ["a field of its own", { raw: "unexpected" }],
  ])("refuses a document of %s", (_, extra) => {
    expect(() => weekMatches(view(MATCHES, extra))).toThrow(WeekLiveError);
  });

  it("refuses a document without its matches field, and a score the live reader refuses", () => {
    const { matches: _, ...missing } = view();
    expect(() => weekMatches(missing)).toThrow(WeekLiveError);
    expect(() => weekMatches(view(MATCHES, { week: { ...input.live, gameweek: 0 } }))).toThrow(
      WeekLiveError,
    );
  });
});

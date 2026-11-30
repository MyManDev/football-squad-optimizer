import { describe, expect, it } from "vitest";

import { testFixtures, testPicks, testWeek } from "../../../testSupport/liveWeek";
import { liveBoard } from "./liveBoard";
import { matchesOver } from "./matchPhase";
import { memberLiveScore } from "./memberLiveScore";

describe("the week's matches that are over", () => {
  // The evening of a played day: every match is past its window and every pick has played,
  // but FPL has checked no bonus yet, so none of its fixtures says `finished`.
  const input = testWeek({
    picks: testPicks().map((pick) => ({ ...pick, minutes: 90 })),
    sourceTime: "2026-11-21T22:00:00Z",
  });

  it("are counted by their window, not by FPL's bonus check", () => {
    expect(input.live.fixtures.every((fixture) => !fixture.finished)).toBe(true);
    expect(matchesOver(input)).toBe(3);
  });

  it("are one count on the member's live card and on the LIVE board", () => {
    const result = memberLiveScore(input);
    if (!result.ok) throw new Error(result.reason);
    // The score's own count waits for the bonus and stays what says the bonus is in.
    expect(result.live.score.fixtures_finished).toBe(0);
    expect(result.live.score.bonus_confirmed).toBe(false);
    expect(result.live.matchesOver).toBe(3);
    expect(liveBoard(input)!.matchesOver).toBe(result.live.matchesOver);
  });

  it("leave a match that has not kicked off out", () => {
    const early = testWeek({
      picks: testPicks().map((pick) => ({ ...pick, minutes: 0 })),
      sourceTime: "2026-11-21T12:00:00Z",
    });
    expect(matchesOver(early)).toBe(0);
  });
});

describe("the member's own matches being over", () => {
  it("holds once every match of the member's clubs is past its window, before FPL's bonus check", () => {
    const result = memberLiveScore(
      testWeek({
        picks: testPicks().map((pick) => ({ ...pick, minutes: 90 })),
        sourceTime: "2026-11-21T22:00:00Z",
      }),
    );
    if (!result.ok) throw new Error(result.reason);
    expect(result.live.score.bonus_confirmed).toBe(false);
    expect(result.live.matchesDone).toBe(true);
  });

  it("does not hold while one of the member's clubs still has a match on", () => {
    // 17:00: the 12:30 match is over, the 15:00 one is being played and the 17:30 one is to come.
    const result = memberLiveScore(
      testWeek({
        picks: testPicks().map((pick) => ({ ...pick, minutes: pick.club <= 4 ? 60 : 0 })),
        sourceTime: "2026-11-21T17:00:00Z",
      }),
    );
    if (!result.ok) throw new Error(result.reason);
    expect(result.live.matchesOver).toBe(1);
    expect(result.live.matchesDone).toBe(false);
  });

  it("leaves out a match none of the member's clubs plays", () => {
    // A fourth match of two other clubs, kicking off late: the member's own are all over.
    const input = testWeek({
      picks: testPicks().map((pick) => ({ ...pick, minutes: 90 })),
      fixtures: [
        ...testFixtures(),
        { id: 104, home: 7, away: 8, kickoff: "2026-11-21T20:00:00Z", finished: false },
      ],
      sourceTime: "2026-11-21T20:30:00Z",
    });
    const result = memberLiveScore(input);
    if (!result.ok) throw new Error(result.reason);
    expect(result.live.matchesOver).toBe(3);
    expect(result.live.matchesDone).toBe(true);
  });
});

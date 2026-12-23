/**
 * The line under a LIVE row's name: the opponent, then the kickoff before the match or the
 * minutes once it has started, and in a double week read without event detail, never the
 * week's minutes on one of its matches.
 */

import { describe, expect, it } from "vitest";

import { MESSAGES } from "../../../i18n/messages";
import type { MemberWeek } from "../../liveScore/weekLive";
import { testActivity, testFixtures, testPicks, testWeek } from "../../../testSupport/liveWeek";
import { liveBoard } from "./liveBoard";
import { kickoffShort } from "./liveFormat";
import { rowLabel, subLine } from "./liveRowText";

const copy = MESSAGES.tr.live;
const LATE = "2026-11-21T19:45:00Z";

/** Player 1, of club 1, at `sourceTime`: 90 minutes in the 12:30 match, and club 1 plays again. */
function keeper(sourceTime: string, double = true) {
  const fixtures = double
    ? [...testFixtures(), { id: 104, home: 1, away: 6, kickoff: LATE, finished: false }]
    : testFixtures();
  const board = liveBoard(
    testWeek({
      sourceTime,
      fixtures,
      picks: testPicks().map((pick) =>
        pick.id === 1 ? { ...pick, points: 2, minutes: 90 } : pick,
      ),
    }),
  );
  return board!.rows.find((row) => row.elementId === 1)!;
}

describe("the line under a row's name", () => {
  it("gives the minutes of a single match once it has started", () => {
    expect(subLine(keeper("2026-11-21T13:30:00Z", false), copy, "tr-TR")).toBe(
      `C2 · ${copy.minutes("90")}`,
    );
  });

  it("gives a double week's second match its kickoff before it, without detail", () => {
    const row = keeper("2026-11-21T15:30:00Z");
    expect(row.fixture?.id).toBe(104);
    expect(subLine(row, copy, "tr-TR")).toBe(`C6 · ${kickoffShort(LATE, "tr-TR")}`);
  });

  it("gives a double week's match no minutes while it is played, without detail", () => {
    const row = keeper("2026-11-21T20:15:00Z");
    expect(row.fixture?.phase).toBe("playing");
    expect(subLine(row, copy, "tr-TR")).toBe("C6");
  });
});

describe("a row's points in English", () => {
  it("are one point, or more points", () => {
    expect(MESSAGES.en.live.points("1")).toBe("1 point");
    expect(MESSAGES.en.live.points("+1")).toBe("+1 point");
    expect(MESSAGES.en.live.points("2")).toBe("2 points");
    expect(MESSAGES.en.live.points("11")).toBe("11 points");
  });
});

describe("a row's name for a screen reader", () => {
  it("tells the row's match as the line under the name shows it: the opponent and the minutes", () => {
    const label = rowLabel(keeper("2026-11-21T13:30:00Z", false), MESSAGES.tr, "tr-TR");
    expect(label).toContain(`C2, ${copy.minutes("90")}`);
  });
});

describe("a row's events", () => {
  /** Every pick played; reserve 14, not brought on, scored. */
  function reserveScored(chip: MemberWeek["active_chip"]) {
    const input = testWeek({
      sourceTime: LATE,
      picks: testPicks().map((pick) => ({ ...pick, minutes: 90, points: pick.id === 14 ? 7 : 2 })),
      member: { active_chip: chip },
    });
    const board = liveBoard({ ...input, activity: testActivity(input, { goals: { 14: 1 } }) });
    return board!.rows.find((row) => row.elementId === 14)!;
  }

  it("tells no goal and no state of a reserve the scorer does not count", () => {
    const row = reserveScored(null);
    expect(row.counted).toBe(false);
    const label = rowLabel(row, MESSAGES.tr, "tr-TR");
    expect(label).not.toContain(copy.goal);
    expect(label).not.toContain(copy.doingWell);
  });

  it("tells the bench's goals under the bench boost, which counts it", () => {
    const row = reserveScored("bboost");
    expect(row.counted).toBe(true);
    expect(rowLabel(row, MESSAGES.tr, "tr-TR")).toContain(`${copy.goal} 1`);
  });
});

describe("a row's match once the read names the week's matches", () => {
  const MATCHES = [
    { id: 101, started: true, full_time: true, minute: 90, home_score: 2, away_score: 1 },
    { id: 102, started: true, full_time: false, minute: 40, home_score: 0, away_score: 1 },
    { id: 103, started: false, full_time: false, minute: 0, home_score: null, away_score: null },
  ];
  function rows(matches: typeof MATCHES | null = MATCHES) {
    const input = testWeek({
      sourceTime: "2026-11-21T15:40:00Z",
      picks: testPicks().map((pick) =>
        pick.id === 4
          ? { ...pick, points: 1, minutes: 40 }
          : pick.id === 3
            ? { ...pick, points: 2, minutes: 90 }
            : pick,
      ),
    });
    const board = liveBoard({ ...input, matches });
    return (id: number) => board!.rows.find((row) => row.elementId === id)!;
  }

  it("names the clubs and the score, the pick's side and the minute while it is played", () => {
    const row = rows()(4);
    expect(row.fixture?.score).toEqual({
      home: "C3",
      away: "C4",
      homeGoals: 0,
      awayGoals: 1,
      own: "home",
      minute: 40,
    });
    expect(subLine(row, copy, "tr-TR")).toBe(`C3 0-1 C4 · ${copy.matchMinute("40")}`);
    expect(rowLabel(row, MESSAGES.tr, "tr-TR")).toContain(
      `C3 0-1 C4, ${copy.matchMinuteSpoken("40")}`,
    );
  });

  it("names his minutes after the final whistle, from the away side", () => {
    const row = rows()(3);
    expect(row.fixture?.score?.own).toBe("away");
    expect(row.fixture?.score?.minute).toBeNull();
    expect(subLine(row, copy, "tr-TR")).toBe(`C1 2-1 C2 · ${copy.minutes("90")}`);
  });

  it("leaves a match to come, and every match of a read without them, as the line was", () => {
    expect(rows()(9).fixture?.score).toBeNull();
    expect(subLine(rows()(9), copy, "tr-TR")).toBe(subLine(rows(null)(9), copy, "tr-TR"));
    for (const id of [3, 4]) {
      expect(rows(null)(id).fixture?.score).toBeNull();
      expect(subLine(rows(null)(id), copy, "tr-TR")).not.toContain("-");
    }
  });
});

describe("a match FPL calls finished", () => {
  it("shows no minute, whatever its full-time flag says", () => {
    const input = testWeek({
      sourceTime: "2026-11-21T15:40:00Z",
      fixtures: testFixtures().map((fixture) =>
        fixture.id === 102 ? { ...fixture, finished: true } : fixture,
      ),
      picks: testPicks().map((pick) =>
        pick.id === 4 ? { ...pick, points: 2, minutes: 90 } : pick,
      ),
    });
    const board = liveBoard({
      ...input,
      matches: [
        { id: 101, started: true, full_time: true, minute: 90, home_score: 2, away_score: 1 },
        { id: 102, started: true, full_time: false, minute: 93, home_score: 0, away_score: 1 },
        {
          id: 103,
          started: false,
          full_time: false,
          minute: 0,
          home_score: null,
          away_score: null,
        },
      ],
    });
    const row = board!.rows.find((each) => each.elementId === 4)!;
    expect(row.fixture?.score?.minute).toBeNull();
    expect(subLine(row, copy, "tr-TR")).toBe(`C3 0-1 C4 · ${copy.minutes("90")}`);
    // The name read aloud keeps the opponent first, then the score.
    expect(rowLabel(row, MESSAGES.tr, "tr-TR")).toContain("C4, C3 0-1 C4");
  });
});

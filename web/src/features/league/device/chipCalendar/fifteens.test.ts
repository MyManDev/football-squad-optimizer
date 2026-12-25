/** The calendar's fifteens, solved on the example document with the site's own solver. */

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { beforeAll, describe, expect, it } from "vitest";

import fixture from "../../../../fixtures/device-plan/instances.json";
import { memberWeekProblem } from "../lp/memberWeek";
import { EXACT, lpText, type LpSolver } from "../lp/problem";
import { DevicePlanRefused, inSolverOrder, solvePlan } from "../solve/week";
import type { DevicePlanDocument, DevicePlanEntry } from "../types";
import {
  calendarSolves,
  solveFifteens,
  wayTo,
  type CalendarFifteens,
  type CalendarQuery,
} from "./fifteens";

const require = createRequire(import.meta.url);
let highs: LpSolver;

beforeAll(async () => {
  const load = (await import("highs")).default;
  highs = (await load({
    wasmBinary: readFileSync(require.resolve("highs/runtime")),
  })) as unknown as LpSolver;
}, 60_000);

const document = fixture.document as unknown as DevicePlanDocument;
const entry = {
  ...(fixture.members[1]!.entry as unknown as DevicePlanEntry),
  free_transfers: 2,
};
const ALL: CalendarQuery = {
  chips: ["wildcard", "freehit", "bboost", "3xc"],
  weeks: [16, 17, 18, 19],
};
const held = { squad: entry.held, transfer_hit_points: 0 };
const players = new Map(document.players.map((player) => [player.id, player]));
const points = (ids: number[]) =>
  ids.reduce((total, id) => total + players.get(id)!.expected_points, 0);
/** The players of one fifteen who are not in another. */
const bought = (ids: number[], from = entry.held) => ids.filter((id) => !from.includes(id)).length;

/** A week's fifteen, where a Free Hit and a Bench Boost are played in these weeks. */
const reader = (query: CalendarQuery, { held: ways }: CalendarFifteens) => {
  const way = wayTo(query);
  return (week: number, freehit: number | null = null, bboost: number | null = null) =>
    ways.find((one) => one.way === way(week, freehit, bboost))!;
};

describe("the calendar's fifteens", () => {
  it("are as many solves as the page was told to count", () => {
    const plan = solvePlan(highs, document, entry, () => 0);
    const counted: number[] = [];
    const solved = solveFifteens(highs, document, entry, ALL, plan, (done) => counted.push(done));
    // One to four weeks with the Bench Boost in none or one of them, less the plan itself; one
    // for the Free Hit and the Wildcard, one for a Wildcard before a Bench Boost.
    const expected = calendarSolves(ALL);
    expect(expected).toBe(2 + 3 + 4 + 5 - 1 + 1 + 1);
    expect(counted).toEqual(Array.from({ length: expected }, (_, index) => index + 1));
    const at = reader(ALL, solved);
    expect(at(16).fifteen).toEqual(plan.squad);
    expect(solved.free).toBe(entry.free_transfers);
    // This week is the plan itself, the transfer it pays for included. Every later one starts
    // from the week before and pays for none: one free transfer a week, and any left over.
    const hit = plan.transfer_hit_points;
    expect(hit).toBeGreaterThan(0);
    for (const bboost of [null, ...ALL.weeks]) {
      let [free, squad] = [entry.free_transfers, entry.held];
      for (const week of ALL.weeks) {
        const { fifteen, left, paid } = at(week, null, bboost);
        const made = bought(fifteen, squad);
        if (week > 16 || bboost === 16) expect(made).toBeLessThanOrEqual(free);
        expect(paid).toBe(bboost === 16 ? 0 : hit);
        free = Math.min(5, Math.max(0, free - made) + 1);
        expect(left).toBe(free);
        squad = fifteen;
      }
    }
    // All fifteen counting, a Wildcard buys a better fifteen than one bought for an eleven.
    const [[, ordinary], [, full]] = [solved.wildcard[0]!, solved.wildcardBoost[0]!];
    expect(points(full)).toBeGreaterThanOrEqual(points(ordinary) - 1e-9);
    expect(points(full)).toBeGreaterThanOrEqual(
      Math.max(...ALL.weeks.map((week) => points(at(week, null, week).fifteen))) - 1e-9,
    );
  }, 60_000);

  it("put off the member's own way by a week after a Free Hit, with no solve of its own", () => {
    const solved = solveFifteens(highs, document, entry, ALL, held);
    const at = reader(ALL, solved);
    expect(at(18, 17)).toBe(at(17));
    expect(at(19, 16)).toBe(at(18));
    // A Bench Boost after it, and the week after both.
    expect(at(18, 16, 18)).toBe(at(17, null, 17));
    expect(at(19, 16, 18)).toBe(at(18, null, 17));
    expect(at(19, 18, 17)).toBe(at(18, null, 17));
    expect(solved.wildcard).toEqual(solved.freehit);
  }, 60_000);

  it("start the weeks after a Bench Boost from the fifteen it was played with", () => {
    const query: CalendarQuery = { chips: ["bboost"], weeks: [16, 17] };
    const at = reader(query, solveFifteens(highs, document, entry, query, held));
    const boosted = at(16, null, 16);
    const price = (ids: number[], of: (id: number) => number) =>
      ids.reduce((total, id) => total + of(id), 0);
    const buys = (id: number) => players.get(id)!.buy_tenths;
    const sells = (id: number) => entry.sell_tenths[String(id)] ?? buys(id);
    const money =
      entry.bank_tenths +
      price(
        entry.held.filter((id) => !boosted.fifteen.includes(id)),
        sells,
      ) -
      price(
        boosted.fifteen.filter((id) => !entry.held.includes(id)),
        buys,
      );
    // It buys what a bench is worth this week, and the next week is the plan of who holds that.
    expect(bought(boosted.fifteen)).toBeGreaterThan(0);
    const next = solvePlan(
      highs,
      document,
      {
        held: boosted.fifteen,
        bank_tenths: money,
        free_transfers: boosted.left,
        sell_tenths: Object.fromEntries(boosted.fifteen.map((id) => [String(id), sells(id)])),
      },
      () => 0,
    );
    expect(points(at(17, null, 16).fifteen)).toBeCloseTo(points(next.squad), 6);
  }, 60_000);

  it("solve nothing the held chips do not need", () => {
    const only = (chips: CalendarQuery["chips"], weeks = ALL.weeks) =>
      calendarSolves({ chips, weeks });
    // The weeks after the plan's, and what each chip needs beside them.
    expect(only(["3xc"])).toBe(3);
    expect(only(["freehit"])).toBe(3 + 1);
    expect(only(["bboost"])).toBe(3 + 4 + (3 + 2 + 1));
    expect(only(["wildcard", "bboost"])).toBe(3 + 4 + (3 + 2 + 1) + 2);
    expect(only(["3xc"], [19])).toBe(0);
    expect(only([])).toBe(0);
    const solved = solveFifteens(highs, document, entry, { chips: ["3xc"], weeks: [19] }, held);
    expect(solved).toEqual({
      free: 2,
      held: [{ way: "0", fifteen: entry.held, paid: 0, left: 3 }],
      freehit: [],
      wildcard: [],
      wildcardBoost: [],
    });
  });

  it("carry the money and the free transfers from week to week", () => {
    const query: CalendarQuery = { ...ALL, chips: ["3xc"] };
    const at = reader(query, solveFifteens(highs, document, entry, query, held));
    const fifteens = query.weeks.map((week) => at(week).fifteen);
    // Holding this week leaves three free transfers for the next: it is the plan of a member
    // who has three, and the week after that starts from it.
    const next = (from: DevicePlanEntry) =>
      solvePlan(highs, document, from, () => 0).squad.toSorted((a, b) => a - b);
    expect(fifteens[1]!.toSorted((a, b) => a - b)).toEqual(next({ ...entry, free_transfers: 3 }));
    const price = (ids: number[], of: (id: number) => number) =>
      ids.reduce((total, id) => total + of(id), 0);
    const buys = (id: number) => players.get(id)!.buy_tenths;
    const sells = (id: number) => entry.sell_tenths[String(id)] ?? buys(id);
    let [money, squad] = [entry.bank_tenths, entry.held];
    for (const ids of fifteens) {
      money += price(
        squad.filter((id) => !ids.includes(id)),
        sells,
      );
      money -= price(
        ids.filter((id) => !squad.includes(id)),
        buys,
      );
      expect(money).toBeGreaterThanOrEqual(0);
      squad = ids;
    }
    expect(bought(squad)).toBeGreaterThan(0);
  }, 60_000);

  it("are refused together when one of them is not proved", () => {
    let calls = 0;
    const stopped: LpSolver = {
      solve(problem, options) {
        calls += 1;
        const result = highs.solve(problem, options);
        return calls === 3 ? { ...result, Status: "Time limit reached" } : result;
      },
    };
    expect(() => solveFifteens(stopped, document, entry, ALL, held)).toThrow(DevicePlanRefused);
  }, 60_000);
});

describe("weeks in which clubs play unlike matches", () => {
  const clubs = [...new Set(document.players.map((player) => player.team))];
  /** Half the clubs have no match in the second week, and one plays twice in the third. */
  const idle = new Set(clubs.slice(0, Math.floor(clubs.length / 2)));
  const twice = clubs.at(-1)!;
  const query: CalendarQuery = {
    chips: ["wildcard", "freehit", "bboost", "3xc"],
    weeks: [17, 18, 19],
    shares: {
      ...Object.fromEntries([...idle].map((club) => [club, [1, 0, 1]])),
      [twice]: [1, 1, 2],
    },
  };
  const of = (id: number) => players.get(id)!;

  it("are solved on each week's own points, as many solves as counted", () => {
    const counted: number[] = [];
    const solved = solveFifteens(highs, document, entry, query, held, (done) => counted.push(done));
    // Every run of the three weeks that skips none or one, with the Bench Boost in none or one
    // of them, less the plan; three kinds of week for the Free Hit and for the Boost after a
    // Wildcard, and a Wildcard for each week.
    expect(calendarSolves(query)).toBe(2 + 3 + 4 + (2 + 3) + 3 - 1 + 3 + 3 + 3);
    expect(counted).toHaveLength(calendarSolves(query));
    const free = new Map(solved.freehit);
    const resting = (week: number) => free.get(week)!.filter((id) => idle.has(of(id).team)).length;
    // The Free Hit of the idle week buys players who have a match in it.
    expect(resting(18)).toBeLessThan(resting(17));
    expect(free.get(19)!.filter((id) => of(id).team === twice).length).toBeGreaterThanOrEqual(
      free.get(17)!.filter((id) => of(id).team === twice).length,
    );
    // After a Free Hit the member's way starts again from where it was played.
    const way = wayTo(query);
    expect(way(19, 18, null)).not.toBe(way(18, null, null));
    expect(solved.held.map((one) => one.way)).toContain(way(19, 18, null));
  }, 120_000);

  it("keep every optimum with the players no fifteen could need left out", () => {
    // The solver is handed the few; the same week on the whole table is worth as much.
    const seen: number[] = [];
    const watched: LpSolver = {
      solve(problem, options) {
        const result = highs.solve(problem, options);
        seen.push(result.ObjectiveValue);
        return result;
      },
    };
    solveFifteens(watched, document, entry, { chips: ["freehit"], weeks: [19] }, held);
    const whole = highs.solve(
      lpText(memberWeekProblem(inSolverOrder(document), entry, { chip: "wildcard" })),
      EXACT,
    );
    expect(seen).toHaveLength(1);
    expect(seen[0]).toBeCloseTo(whole.ObjectiveValue, 6);
  }, 60_000);
});

describe("a club with no match in the week being decided", () => {
  const clubs = [...new Set(document.players.map((player) => player.team))];
  const idle = new Set(clubs.slice(0, Math.floor(clubs.length / 2)));
  const of = (id: number) => players.get(id)!;
  /** Their players are worth nothing now, and their next match what the example says. */
  const resting = {
    ...document,
    players: document.players.map((player) =>
      idle.has(player.team)
        ? {
            ...player,
            expected_points: 0,
            coefficients: [0, 0, 0] as [number, number, number],
            next_match_expected_points: player.expected_points,
          }
        : player,
    ),
  } as DevicePlanDocument;
  const query: CalendarQuery = {
    chips: ["freehit"],
    weeks: [16, 17],
    shares: Object.fromEntries([...idle].map((club) => [club, [0, 1]])),
    idle: [...idle],
  };

  it("is read from its next match in the weeks after, and not before", () => {
    const solved = solveFifteens(highs, resting, entry, query, held);
    const free = new Map(solved.freehit);
    const count = (week: number) => free.get(week)!.filter((id) => idle.has(of(id).team)).length;
    // Nobody worth anything plays for them this week; the next week they are themselves again.
    expect(count(17)).toBeGreaterThan(count(16));
    // Without its next match an idle club stays at nothing in the week after too.
    const unread = solveFifteens(highs, resting, entry, { ...query, idle: [] }, held);
    const unreadCount = new Map(unread.freehit).get(17)!.filter((id) => idle.has(of(id).team));
    expect(unreadCount.length).toBeLessThan(count(17));
  }, 60_000);
});

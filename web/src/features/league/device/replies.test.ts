/**
 * What the worker posts for a request: one answer for every request but a chip calendar; for
 * a calendar the plain plan first, with its own solving time, a count as each of its fifteens
 * is solved, and the calendar after them from the same run. A plain plan that is refused sends
 * no calendar, and a failure after the plan loses the calendar, never the plan.
 */

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { beforeAll, describe, expect, it } from "vitest";

import fixture from "../../../fixtures/device-plan/instances.json";
import { checkedPreferences } from "../advice/decisionPreferences";
import type { LpSolver } from "./lp/problem";
import { replyTo, type DevicePlanReply } from "./replies";
import type { DevicePlanRequest } from "./requests";
import { solvePlan } from "./solve/week";
import { withinCeiling } from "./solve/ceiling";
import { calendarSolves, type CalendarQuery } from "./chipCalendar/fifteens";
import type { DevicePlanDocument, DevicePlanEntry } from "./types";

const require = createRequire(import.meta.url);
let highs: LpSolver;

beforeAll(async () => {
  const load = (await import("highs")).default;
  highs = (await load({
    wasmBinary: readFileSync(require.resolve("highs/runtime")),
  })) as unknown as LpSolver;
}, 60_000);

const document = fixture.document as unknown as DevicePlanDocument;
const entry = fixture.members[1]!.entry as unknown as DevicePlanEntry;
const QUERY: CalendarQuery = {
  chips: ["wildcard", "freehit", "bboost", "3xc"],
  weeks: [16, 17, 18, 19],
};
const FIFTEENS = calendarSolves(QUERY);
const PLAIN: DevicePlanRequest = { id: 7, document, entry };
const CALENDAR: DevicePlanRequest = { ...PLAIN, calendar: QUERY };

/**
 * HiGHS on a clock that moves one second for each solve, so a reply's seconds count the
 * solves it waited for. `broken` names the calls that throw, `stopped` those that reach
 * the ceiling.
 */
function clocked({
  broken = () => false,
  stopped = () => false,
}: { broken?: (call: number) => boolean; stopped?: (call: number) => boolean } = {}) {
  let calls = 0;
  const solver: LpSolver = {
    solve(problem, options) {
      const call = calls++;
      if (broken(call)) throw new Error("the solver broke");
      const result = highs.solve(problem, options);
      return stopped(call) ? { ...result, Status: "Time limit reached" } : result;
    },
  };
  return { solver, now: () => calls * 1000, calls: () => calls };
}

function replies(request: DevicePlanRequest, setup = clocked()): DevicePlanReply[] {
  const posted: DevicePlanReply[] = [];
  replyTo(setup.solver, request, (reply) => posted.push(reply), setup.now);
  return posted;
}

function plainSolves(): number {
  const setup = clocked();
  solvePlan(setup.solver, document, entry, setup.now);
  return setup.calls();
}

describe("the worker's replies", () => {
  it.each(["deadline", "inconsistent tie break"] as const)(
    "keeps the actual published main when an optional search ends by %s",
    (stop) => {
      const request = {
        ...PLAIN,
        alternatives: true,
        preferences: checkedPreferences({ net_points_priority: true }),
      };
      const main = solvePlan(highs, document, entry, () => 0, null, {
        preferences: request.preferences,
      });
      const posted: DevicePlanReply[] = [];
      const granted: number[] = [];
      let clock = 0;
      const solver: LpSolver = {
        solve(problem, options) {
          if (!posted.length) return highs.solve(problem, options);
          granted.push(Number(options?.time_limit));
          if (stop === "inconsistent tie break" && granted.length === 2)
            return { Status: "Infeasible", Columns: {}, ObjectiveValue: 0 };
          const result = highs.solve(problem, options);
          clock += 5_000;
          return result;
        },
      };
      const now = () => clock;
      replyTo(withinCeiling(solver, 120, now), request, (reply) => posted.push(reply), now);
      expect(granted).toEqual(stop === "deadline" ? [15, 10, 5] : [15, 10]);
      const retained = { ...main, alternatives: [] };
      expect(posted).toEqual([
        { id: request.id, kind: "plan", answer: retained },
        { id: request.id, kind: "answer", answer: retained },
      ]);
    },
  );
  it("answer a request without a calendar once", () => {
    const posted = replies(PLAIN);
    expect(posted.map((reply) => reply.kind)).toEqual(["answer"]);
  });

  it("post the plain plan, then a count for each fifteen, then the calendar; the plan is the plain plan alone", () => {
    const setup = clocked();
    const posted: DevicePlanReply[] = [];
    const solvesAtPost: number[] = [];
    replyTo(
      setup.solver,
      CALENDAR,
      (reply) => {
        posted.push(reply);
        solvesAtPost.push(setup.calls());
      },
      setup.now,
    );
    // The plan is posted as soon as the plain plan is solved, before any of the fifteens.
    expect(solvesAtPost[0]).toBe(plainSolves());
    expect(posted.map((reply) => reply.kind)).toEqual([
      "plan",
      ...Array.from({ length: FIFTEENS }, () => "fifteen"),
      "calendar",
    ]);
    expect(new Set(posted.map((reply) => reply.id))).toEqual(new Set([7]));
    // Each is one solve, counted as it ends.
    expect(posted.slice(1, -1)).toEqual(
      Array.from({ length: FIFTEENS }, (_, index) => ({ id: 7, kind: "fifteen", done: index + 1 })),
    );
    expect(solvesAtPost.slice(1, -1)).toEqual(
      Array.from({ length: FIFTEENS }, (_, index) => plainSolves() + index + 1),
    );
    const plan = posted[0];
    const calendar = posted.at(-1);
    const [alone] = replies(PLAIN);
    if (plan?.kind !== "plan" || calendar?.kind !== "calendar" || alone?.kind !== "answer") {
      throw new Error("The replies are not a plan, its calendar and a plain answer.");
    }
    // The plan carries the plain plan's own solving time, as the plain request's answer
    // does; the calendar carries the whole run's.
    expect(plan.answer).toEqual(alone.answer);
    expect(plan.answer.seconds).toBe(plainSolves());
    expect(calendar.seconds).toBeGreaterThan(plan.answer.seconds);
    // Its first week is the plan itself.
    expect(calendar.fifteens!.held[0]!.fifteen).toEqual(plan.answer.squad);
  }, 60_000);

  it("send no calendar when the plain plan is refused", () => {
    const posted = replies(CALENDAR, clocked({ stopped: () => true }));
    expect(posted.map((reply) => reply.kind)).toEqual(["refused"]);
  });

  it("send no calendar when the plain plan fails", () => {
    const posted = replies(CALENDAR, clocked({ broken: () => true }));
    expect(posted.map((reply) => reply.kind)).toEqual(["failed"]);
  });

  it("keep the plan and send an empty calendar when the ceiling stops one of its solves", () => {
    const plain = plainSolves();
    const posted = replies(CALENDAR, clocked({ stopped: (call) => call >= plain }));
    expect(posted.map((reply) => reply.kind)).toEqual(["plan", "calendar"]);
    expect(posted.at(-1)).toMatchObject({ kind: "calendar", fifteens: null });
  });

  it("keep the plan and send an empty calendar when one of its solves breaks", () => {
    const plain = plainSolves();
    const posted = replies(CALENDAR, clocked({ broken: (call) => call === plain + 1 }));
    expect(posted.map((reply) => reply.kind)).toEqual(["plan", "fifteen", "calendar"]);
    expect(posted.at(-1)).toMatchObject({ kind: "calendar", fifteens: null });
  });
});

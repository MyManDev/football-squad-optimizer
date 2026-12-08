/** The stage-split arms answer as the product does, and the uniqueness model is sound. */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import loadHighs, { type Highs } from "highs";
import { beforeAll, describe, expect, it } from "vitest";

import small from "../../../../fixtures/device-plan/horizons.json";
import { horizonProblem } from "../lp/horizon";
import { EXACT, lpText, type LpRow, type Solution } from "../lp/problem";
import { holds } from "../priorityWitness";
import { inSolverOrder } from "../solve/week";
import type { DevicePlanDocument, DevicePlanEntry } from "../types";
import type { HorizonRequest } from "./horizonRequest";
import { anotherPlanProblem, horizonTiers } from "./reference";
import { holdStart } from "./holdStart";
import { LogSink, runStages } from "./stages";

const fixture = small as unknown as {
  document: DevicePlanDocument;
  members: Array<{ entry: DevicePlanEntry }>;
};
const require = createRequire(import.meta.url);
let highs: Highs;

beforeAll(async () => {
  highs = await loadHighs({ wasmBinary: readFileSync(require.resolve("highs/runtime")) });
}, 60_000);

describe("stage-split arms", () => {
  for (const window of [3, 5] as const) {
    it(`give one answer in every arm over ${window} weeks`, () => {
      const request: HorizonRequest = {
        id: 1,
        document: fixture.document,
        entry: fixture.members[0]!.entry,
        window,
      };
      const runs = (["A", "B0", "B"] as const).map((arm) =>
        runStages(highs, new LogSink(), { request, arm, seed: 0, cap_seconds: 60 }),
      );
      const [legacy, persistent, started] = runs;
      expect(runs.map((run) => run.reply.kind)).toEqual(["answer", "answer", "answer"]);
      expect(persistent!.reply).toEqual({ ...legacy!.reply, answer: expect.anything() });
      for (const run of [persistent!, started!]) {
        expect(run.tiers).toEqual(legacy!.tiers);
        if (run.reply.kind !== "answer" || legacy!.reply.kind !== "answer") throw new Error();
        expect(run.reply.answer.plan_weeks).toEqual(legacy!.reply.answer.plan_weeks);
      }
      // Four horizon stages, then the publication lineups; every start is used.
      expect(started!.records.slice(0, 4).map((record) => record.stage)).toEqual([
        "primary",
        "captain",
        "starter",
        "squad",
      ]);
      expect(started!.records.slice(0, 4).every((record) => record.start_accepted)).toBe(true);
      expect(persistent!.records.every((record) => !record.start_given)).toBe(true);
    });
  }

  it("finds no second plan with the same four integers when the answer is unique", () => {
    const request: HorizonRequest = {
      id: 2,
      document: fixture.document,
      entry: fixture.members[1]!.entry,
      window: 3,
    };
    const run = runStages(highs, new LogSink(), { request, arm: "A", seed: 0, cap_seconds: 60 });
    if (run.reply.kind !== "answer") throw new Error("The fixture plan was refused");
    expect(horizonTiers(request, run.reply.answer)).toEqual(run.tiers);
    const question = highs.solve(lpText(anotherPlanProblem(request, run.reply.answer)), {
      mip_rel_gap: 0,
      mip_abs_gap: 0,
      output_flag: false,
    });
    expect(question.Status).toBe("Infeasible");
  });
});

/** The budget rows' binaries at a plan: each stands at the positive part it bounds. */
function withBudgetColumns(rows: LpRow[], values: Record<string, { Primal: number }>) {
  const columns = { ...values };
  for (const row of rows) {
    if (!row.name.startsWith("transport") || row.name.startsWith("transport_budget")) continue;
    const [own, ...rest] = row.terms;
    const others = rest.reduce(
      (sum, term) => sum + term.coefficient * (values[term.variable]?.Primal ?? 0),
      0,
    );
    columns[own!.variable] = { Primal: Math.max(0, -others) };
  }
  return columns;
}

describe("budget rows", () => {
  for (const window of [3, 5] as const) {
    it(`keep every member's answer and plan over ${window} weeks`, () => {
      for (const [index, member] of fixture.members.entries()) {
        const request: HorizonRequest = {
          id: 10 + index,
          document: fixture.document,
          entry: member.entry,
          window,
        };
        const plain = runStages(highs, new LogSink(), {
          request,
          arm: "A",
          seed: 0,
          cap_seconds: 60,
        });
        const runs = (["A", "B"] as const).map((arm) =>
          runStages(highs, new LogSink(), {
            request,
            arm,
            seed: 0,
            cap_seconds: 60,
            budget: "transport",
          }),
        );
        for (const run of runs) {
          expect(run.tiers).toEqual(plain.tiers);
          if (run.reply.kind !== "answer" || plain.reply.kind !== "answer") throw new Error();
          expect(run.reply.answer.plan_weeks).toEqual(plain.reply.answer.plan_weeks);
        }
        expect(runs[1]!.records.slice(0, 4).every((record) => record.start_accepted)).toBe(true);
      }
    }, 60_000);

    it(`hold at the hold plan and at a plain optimum over ${window} weeks`, () => {
      const document = inSolverOrder(fixture.document);
      for (const member of fixture.members) {
        const plain = horizonProblem(document, member.entry, window);
        const budget = horizonProblem(document, member.entry, window, "reduced", "transport");
        const added = budget.rows.slice(plain.rows.length);
        expect(budget.rows.slice(0, plain.rows.length)).toEqual(plain.rows);
        expect(added.length).toBeGreaterThan(0);
        expect(budget.binaries.filter((name) => !plain.binaries.includes(name))).toEqual(
          budget.binaries.slice(plain.binaries.length),
        );
        const hold = Object.fromEntries(
          [...holdStart(document, member.entry, window, plain)].map(([name, value]) => [
            name,
            { Primal: value },
          ]),
        );
        const solution = highs.solve(lpText(plain), EXACT) as Solution;
        expect(solution.Status).toBe("Optimal");
        const optimum = Object.fromEntries(
          Object.entries(solution.Columns).map(([name, value]) => [
            name,
            { Primal: Math.round(value.Primal) },
          ]),
        );
        for (const values of [hold, optimum])
          expect(holds(added, withBudgetColumns(added, values))).toBe(true);
      }
    }, 60_000);
  }
});

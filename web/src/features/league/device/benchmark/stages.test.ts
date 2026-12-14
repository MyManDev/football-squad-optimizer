/** The stage-split arms answer as the product does, and the uniqueness model is sound. */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import loadHighs, { type Highs } from "highs";
import { beforeAll, describe, expect, it } from "vitest";

import small from "../../../../fixtures/device-plan/horizons.json";
import { lpText } from "../lp/problem";
import type { DevicePlanDocument, DevicePlanEntry } from "../types";
import type { HorizonRequest } from "./horizonRequest";
import { anotherPlanProblem, horizonTiers } from "./reference";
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

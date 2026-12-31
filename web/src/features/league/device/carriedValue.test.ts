import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { beforeAll, describe, expect, it } from "vitest";

import fixture from "../../../fixtures/device-plan/instances.json";
import { withCarriedValue } from "./carriedValue";
import type { LpSolver } from "./lp/problem";
import { solvePlan } from "./solve/week";
import type { DevicePlanDocument, DevicePlanEntry } from "./types";

const base = fixture.document as unknown as DevicePlanDocument;

function table(values: number[] | undefined, model?: number[]): DevicePlanDocument {
  return {
    ...base,
    rules: {
      ...base.rules,
      expected_points_scale: 1000,
      banked_values_scaled: values,
      banked_values_model_scaled: model,
    },
  };
}

const values = (document: DevicePlanDocument) => document.rules.banked_values_scaled;

describe("the member's own value for a kept transfer", () => {
  const MODEL = [0, 2900, 2480, 2110, 1650];

  it.each([
    [0, [0, 0, 0, 0, 0]],
    [1, [0, 1000, 1000, 1000, 1000]],
    [2, [0, 2000, 2000, 2000, 2000]],
    [3, [0, 3000, 3000, 3000, 3000]],
  ] as const)("prices every kept transfer after the first at %s points", (choice, expected) => {
    expect(values(withCarriedValue(table(MODEL), choice))).toEqual(expected);
  });

  it("gives the model's table where the capture publishes it beside the plan's values", () => {
    const flat = [0, 1000, 1000, 1000, 1000];
    expect(values(withCarriedValue(table(flat, MODEL), "model"))).toEqual(MODEL);
  });

  it("reads a capture from before the two were published apart as the model's own", () => {
    const document = table(MODEL);
    expect(withCarriedValue(document, "model")).toBe(document);
  });

  it("keeps the published table itself where the choice is what it carries", () => {
    const document = table([0, 1000, 1000, 1000, 1000], MODEL);
    expect(withCarriedValue(document, 1)).toBe(document);
  });

  it.each([[[0, 0, 0, 0, 0]], [[]], [undefined]])(
    "leaves a week that carries nothing as it is: %j",
    (zeros) => {
      const document = table(zeros, MODEL);
      for (const choice of ["model", 0, 1, 2, 3] as const) {
        expect(withCarriedValue(document, choice)).toBe(document);
      }
    },
  );

  it("changes nothing else on the table", () => {
    const document = table(MODEL);
    const changed = withCarriedValue(document, 0);
    expect(changed.players).toBe(document.players);
    expect({ ...changed.rules, banked_values_scaled: MODEL }).toEqual(document.rules);
  });
});

describe("the plan solved on the member's value", () => {
  const require = createRequire(import.meta.url);
  let solver: LpSolver;
  beforeAll(async () => {
    const wasm = readFileSync(require.resolve("highs/runtime"));
    const load = (await import("highs")).default;
    solver = (await load({ wasmBinary: wasm })) as unknown as LpSolver;
  }, 60_000);

  it("never advises more transfers at a higher value, for every member of the fixture", () => {
    const priced = table([0, 2900, 2480, 2110, 1650]);
    for (const member of fixture.members) {
      const entry = member.entry as unknown as DevicePlanEntry;
      const counts = ([0, 1, 2, 3] as const).map(
        (choice) => solvePlan(solver, withCarriedValue(priced, choice), entry).transfers_in.length,
      );
      expect(counts).toEqual([...counts].sort((a, b) => b - a));
    }
  }, 120_000);
});

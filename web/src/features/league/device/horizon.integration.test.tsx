import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { beforeAll, describe, expect, it } from "vitest";

import fixture from "../../../fixtures/device-plan/horizons.json";
import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { horizonAdviceEnvelope } from "./horizonAdvice";
import { horizonReply } from "./benchmark/horizonRequest";
import { deviceComputable } from "./computable";
import { deviceSelection } from "./selection";
import type { LpSolver } from "./lp/problem";
import type { DevicePlanDocument } from "./types";

const require = createRequire(import.meta.url);
const document = fixture.document as unknown as DevicePlanDocument;
const ENTRY = 35249001;
let highs: LpSolver;
beforeAll(async () => {
  const load = (await import("highs")).default;
  highs = (await load({
    wasmBinary: readFileSync(require.resolve("highs/runtime")),
  })) as unknown as LpSolver;
}, 60_000);

function sameFields(actual: unknown, expected: unknown) {
  if (typeof expected === "number") {
    expect(typeof actual).toBe("number");
    expect(Math.abs((actual as number) - expected)).toBeLessThanOrEqual(1e-6);
  } else if (Array.isArray(expected)) {
    expect(Array.isArray(actual)).toBe(true);
    expect(actual).toHaveLength(expected.length);
    expected.forEach((value, index) => sameFields((actual as unknown[])[index], value));
  } else if (expected !== null && typeof expected === "object") {
    expect(actual).not.toBeNull();
    for (const [key, value] of Object.entries(expected))
      sameFields((actual as Record<string, unknown>)[key], value);
  } else expect(actual).toEqual(expected);
}

describe.each(fixture.members)("member $entry_id presentation", (member) => {
  it.each([3, 5] as const)(
    "matches the service's H%i fields",
    (window) => {
      const reply = horizonReply(highs, { id: 7, document, entry: member.entry, window });
      expect(reply.kind).toBe("answer");
      if (reply.kind !== "answer") throw new Error("Missing the proved horizon answer");
      const { answer } = reply;
      const squad = {
        ...mockEntrySquadEnvelopes[ENTRY]!.payload,
        entry: { ...mockEntrySquadEnvelopes[ENTRY]!.payload.entry, entry_id: member.entry_id },
        purchase_prices_known: true,
        free_transfers_known: true,
      };
      const payload = horizonAdviceEnvelope(
        document,
        squad,
        answer,
        new Date("2026-09-02T10:00:00Z"),
        9,
      ).payload;
      const expected = member.reference[String(window) as "3" | "5"].presentation;
      sameFields(payload, expected);
      // A plain service window does not add a lineup section for every future week.
      expect(payload.plan_weeks?.every((week) => week.lineup === undefined)).toBe(true);
    },
    60_000,
  );
});

it("solves a plain longer window on the device where the member block names it", () => {
  const squad = {
    ...mockEntrySquadEnvelopes[ENTRY]!.payload,
    device_plan: fixture.members[0]!.entry,
  };
  expect(deviceComputable(squad)?.windows).toEqual([1, 3, 5]);
  for (const window of [3, 5] as const) {
    const request = {
      leagueId: squad.league_id,
      entryId: ENTRY,
      strategy: "saf-puan" as const,
      window,
    };
    expect(deviceSelection(request, squad)).toEqual({
      kind: "horizon",
      window,
      weight: 0,
      chip: null,
    });
    // A Top 100 weight these weeks do not carry, a rival or the club's word over a longer
    // window is the service's.
    for (const other of [
      { top100Weight: 10 },
      { rivalEntryId: 2 },
      { managersWord: true },
      { model: "football" as const },
    ])
      expect(deviceSelection({ ...request, ...other }, squad)).toBeNull();
    // A member block that names no window leaves it to the service.
    const { horizon: _named, ...unnamed } = squad.device_plan;
    expect(deviceSelection(request, { ...squad, device_plan: unnamed })).toBeNull();
    expect(
      horizonReply(highs, { id: 9, document, entry: squad.device_plan, window, chip: "3xc" }),
    ).toMatchObject({ id: 9, kind: "refused", stage: "plan" });
  }
});

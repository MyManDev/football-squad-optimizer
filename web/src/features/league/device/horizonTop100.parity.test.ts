/**
 * A longer window under a Top 100 weight: the device's plan, price and document against the
 * service's own (`advise_window_with_top100`), recorded by
 * `tests/unit/test_device_plan_horizon_top100.py`.
 */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { beforeAll, describe, expect, it } from "vitest";

import fixture from "../../../fixtures/device-plan/horizons-top100.json";
import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { deviceComputable } from "./computable";
import { horizonAdviceEnvelope } from "./horizonAdvice";
import { horizonOnTable } from "./horizonFile";
import type { HorizonInputs } from "./lp/horizon";
import type { LpSolver } from "./lp/problem";
import { solveRequest } from "./requests";
import { deviceSelection } from "./selection";
import { solveHorizon } from "./solve/horizon";
import { DevicePlanRefused } from "./solve/week";
import { solveHorizonTop100 } from "./strategies/top100Window";
import type { DevicePlanDocument, DevicePlanEntry } from "./types";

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

const cases = fixture.members.flatMap((member) =>
  Object.entries(member.reference).map(([key, reference]) => {
    const [window, weight] = key.split(":").map(Number) as [3 | 5, number];
    return { member, window, weight, reference };
  }),
);

describe.each(cases)(
  "member $member.entry_id, H$window at weight $weight",
  ({ member, window, weight, reference }) => {
    it("is the service's weighted window, priced and stated as it is", () => {
      const entry = member.entry as DevicePlanEntry;
      const answer = solveHorizonTop100(highs, document, entry, window, weight);
      const full = solveHorizon(highs, document, entry, window, undefined, "full", "plain", weight);
      // The plan is chosen on the weighted points: the server's own objective there.
      expect(answer.objective_scaled).toBe(reference.objective_scaled);
      expect(full.objective_scaled).toBe(reference.objective_scaled);
      const rank = new Map(document.players.map((player, index) => [player.id, index]));
      const tiers = (weeks: Array<{ squad: number[]; starting_xi: number[]; captain: number }>) => [
        weeks.reduce((sum, week) => sum + rank.get(week.captain)!, 0),
        weeks.reduce(
          (sum, week) => sum + week.starting_xi.reduce((part, id) => part + rank.get(id)!, 0),
          0,
        ),
        weeks.reduce(
          (sum, week) => sum + week.squad.reduce((part, id) => part + rank.get(id)!, 0),
          0,
        ),
      ];
      expect(tiers(answer.plan_weeks)).toEqual(tiers(full.plan_weeks));
      if (reference.tiebreak_completed) {
        expect(tiers(answer.plan_weeks)).toEqual(tiers(reference.weeks));
      }
      if (!reference.unique_moves) return;
      for (const [w, week] of answer.plan_weeks.entries()) {
        const expected = reference.weeks[w]!;
        expect(week.transfers_in).toEqual(expected.transfers_in);
        expect(week.transfers_out).toEqual(expected.transfers_out);
        expect(week.bank_after_tenths).toBe(expected.bank_after_tenths);
        expect(week.free_transfers_before).toBe(expected.free_transfers_before);
        expect(week.free_transfers_after).toBe(expected.free_transfers_after);
        expect(week.transfer_hit_points).toBe(expected.transfer_hit_points);
      }
      // The document the page draws: base points, the price, the rows' reasons, the block.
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
      sameFields(payload, reference.presentation);
    }, 120_000);
  },
);

it("prices a weight that favours nobody at nothing and keeps the window's own reasons", () => {
  // With every weighted point the base point, the weighted window is the member's own.
  const flat = structuredClone(fixture.document);
  for (const player of flat.players) player.top100_scaled["5"] = player.coefficients[2]!;
  for (const week of flat.horizon.weeks)
    for (const player of week.players) player.top100_scaled["5"] = player.coefficients[2]!;
  const entry = fixture.members[1]!.entry as DevicePlanEntry;
  const answer = solveHorizonTop100(highs, flat as unknown as DevicePlanDocument, entry, 3, 5);
  expect(answer.top100).toMatchObject({
    weight: 5,
    changed: false,
    expected_points_cost: 0,
    expected_points_cost_ceiling: 0,
  });
  expect(answer.moves.length).toBeGreaterThan(0);
  expect(new Set(answer.top100!.reasons)).toEqual(new Set(["window_value"]));
}, 120_000);

it("refuses a weight the weeks do not state, and a first week that is not the table's", () => {
  const entry = fixture.members[0]!.entry as DevicePlanEntry;
  const bare = structuredClone(fixture.document) as unknown as {
    horizon: { weeks: Array<{ players: Array<{ top100_scaled?: Record<string, number> }> }> };
  };
  delete bare.horizon.weeks[2]!.players[0]!.top100_scaled;
  expect(() =>
    solveHorizonTop100(highs, bare as unknown as DevicePlanDocument, entry, 3, 50),
  ).toThrow(DevicePlanRefused);
  const moved = structuredClone(fixture.document);
  moved.horizon.weeks[0]!.players[0]!.top100_scaled["50"] += 10;
  expect(() =>
    solveHorizonTop100(highs, moved as unknown as DevicePlanDocument, entry, 3, 50),
  ).toThrow(DevicePlanRefused);
  expect(() => solveHorizonTop100(highs, document, entry, 3, 15)).toThrow(DevicePlanRefused);
}, 120_000);

it("takes the first week's weighted points from a table FPL's newer word changed", () => {
  const table = structuredClone(fixture.document) as unknown as DevicePlanDocument;
  table.players[0]!.top100_scaled = { ...table.players[0]!.top100_scaled, "50": 0 };
  const weeks = horizonOnTable(fixture.document.horizon as unknown as HorizonInputs, table);
  expect(weeks.weeks[0]!.players[0]!.top100_scaled).toEqual(table.players[0]!.top100_scaled);
  expect(weeks.weeks[1]!.players[0]!.top100_scaled).toEqual(
    fixture.document.horizon.weeks[1]!.players[0]!.top100_scaled,
  );
});

it("offers a weight over a longer window where the member block says the weeks carry it", () => {
  const squad = {
    ...mockEntrySquadEnvelopes[ENTRY]!.payload,
    device_plan: fixture.members[0]!.entry as DevicePlanEntry,
  };
  expect(deviceComputable(squad)?.top100Windows).toEqual([1, 3, 5]);
  const request = {
    leagueId: squad.league_id,
    entryId: ENTRY,
    strategy: "saf-puan" as const,
    window: 3 as const,
  };
  expect(deviceSelection({ ...request, top100Weight: 50 }, squad)).toEqual({
    kind: "horizon",
    window: 3,
    weight: 50,
    chip: null,
  });
  // A weight the table does not carry, a chip beside the weight, and weeks without the
  // weighted points all stay the service's.
  expect(deviceSelection({ ...request, top100Weight: 15 }, squad)).toBeNull();
  expect(deviceSelection({ ...request, top100Weight: 50, chip: "3xc" }, squad)).toBeNull();
  const plainWeeks = { ...squad.device_plan, horizon: { windows: [3, 5] } };
  expect(
    deviceSelection({ ...request, top100Weight: 50 }, { ...squad, device_plan: plainWeeks }),
  ).toBeNull();
  expect(deviceComputable({ ...squad, device_plan: plainWeeks })?.top100Windows).toEqual([1]);
  // The worker's request for it is the weighted window, and a chip beside it is refused.
  const asked = { document, entry: squad.device_plan, window: 3 as const, top100Weight: 50 };
  expect(solveRequest(highs, asked).top100?.weight).toBe(50);
  expect(() => solveRequest(highs, { ...asked, chip: "3xc" })).toThrow(DevicePlanRefused);
}, 120_000);

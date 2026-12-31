/**
 * A longer window with a chip played in its first week: the device's plan and document
 * against the service's own (`advise_chip_strategy` with a named chip), recorded by
 * `tests/unit/test_device_plan_horizon_chip.py`.
 */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { beforeAll, describe, expect, it } from "vitest";

import fixture from "../../../fixtures/device-plan/horizons-chip.json";
import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { deviceComputable } from "./computable";
import { horizonAdviceEnvelope } from "./horizonAdvice";
import { horizonProblem } from "./lp/horizon";
import type { LpSolver } from "./lp/problem";
import { solveRequest } from "./requests";
import { deviceSelection } from "./selection";
import { solveHorizon, type DeviceHorizonAnswer } from "./solve/horizon";
import { DevicePlanRefused } from "./solve/week";
import type { DeviceChip, DevicePlanDocument, DevicePlanEntry } from "./types";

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
    const [window, chip] = key.split(":") as [string, DeviceChip];
    return { member, window: Number(window) as 3 | 5, chip, reference };
  }),
);

describe.each(cases)(
  "member $member.entry_id, H$window with $chip",
  ({ member, window, chip, reference }) => {
    it("is the service's chip window, stated as it is", () => {
      const entry = member.entry as DevicePlanEntry;
      const solve = (pool: "reduced" | "full") =>
        solveHorizon(highs, document, entry, window, undefined, pool, "plain", 0, chip);
      const answer = solve("reduced");
      const full = solve("full");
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
        expect(tiers(answer.plan_weeks)).toEqual(reference.tiers);
      }
      expect(answer.plan_weeks.map((week) => week.chip)).toEqual(reference.chips);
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
      // Where the moves are not unique the fixture states only what every optimal plan
      // shares, and the document is held to that.
      sameFields(payload, reference.presentation);
      expect(payload).not.toHaveProperty("expected_points_cost");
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
    }, 120_000);
  },
);

it("solves a chip over a longer window where the member can still play it", () => {
  const entry = fixture.members[1]!.entry as DevicePlanEntry;
  const squad = { ...mockEntrySquadEnvelopes[ENTRY]!.payload, device_plan: entry };
  expect(deviceComputable(squad)?.chipWindows).toEqual([1, 3, 5]);
  const request = {
    leagueId: squad.league_id,
    entryId: ENTRY,
    strategy: "saf-puan" as const,
    window: 5 as const,
  };
  for (const chip of ["bboost", "3xc", "wildcard", "freehit"] as const)
    expect(deviceSelection({ ...request, chip }, squad)).toEqual({
      kind: "horizon",
      window: 5,
      weight: 0,
      chip,
    });
  // A chip the member has played, a chip beside a weight, and a chip under the club's word
  // or the football model all stay the service's.
  const played = {
    ...squad,
    chips: {
      ...squad.chips!,
      states: {
        ...squad.chips!.states,
        bboost: {
          first_half: { state: "used" as const, gameweek: 1, start_event: 1, stop_event: 19 },
          second_half: null,
        },
      },
    },
  };
  expect(deviceSelection({ ...request, chip: "bboost" }, played)).toBeNull();
  expect(deviceSelection({ ...request, chip: "3xc", top100Weight: 50 }, squad)).toBeNull();
  expect(deviceSelection({ ...request, chip: "3xc", managersWord: true }, squad)).toBeNull();
  expect(deviceSelection({ ...request, chip: "3xc", model: "football" }, squad)).toBeNull();
  // The worker's request for it is the chip window; a weight beside the chip is refused.
  const asked = { document, entry, window: 3 as const, chip: "freehit" as const };
  const answer = solveRequest(highs, asked) as DeviceHorizonAnswer;
  expect(answer.plan_weeks.map((week) => week.chip)).toEqual(["freehit", null, null]);
  expect(() => solveRequest(highs, { ...asked, top100Weight: 50 })).toThrow(DevicePlanRefused);
}, 120_000);

it("refuses a squad rebuilt in the first week where a club is held over the limit", () => {
  const entry = fixture.members[0]!.entry as DevicePlanEntry;
  const first = document.players.find((player) => player.id === entry.held[0])!;
  // Every held player in one club: more than the limit, as a mid-season move can leave it.
  const crowded = {
    ...document,
    players: document.players.map((player) =>
      entry.held.includes(player.id) ? { ...player, team: first.team } : player,
    ),
  } as DevicePlanDocument;
  for (const chip of ["wildcard", "freehit"] as const)
    expect(() => horizonProblem(crowded, entry, 3, "reduced", "plain", chip)).toThrow(
      DevicePlanRefused,
    );
  // A chip that only changes the week's points keeps the plain window's handling of it.
  expect(() => horizonProblem(crowded, entry, 3, "reduced", "plain", "bboost")).not.toThrow();
});

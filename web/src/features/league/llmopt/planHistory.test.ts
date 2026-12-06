import { webcrypto } from "node:crypto";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mockEntryAdviceEnvelope, mockEntrySquadEnvelopes } from "../../../fixtures/league";
import {
  addHistory,
  checkedHistory,
  EMPTY_HISTORY,
  planIdentity,
  retainedPlan,
  selectHistory,
  verifiedHistory,
} from "./planHistory";

const ENTRY = 35249001;
const squad = mockEntrySquadEnvelopes[ENTRY]!.payload;
const make = (window: 1 | 3 = 1) => ({
  ...mockEntryAdviceEnvelope(ENTRY, "saf-puan", window).payload,
  plan_data_id: "a".repeat(64),
});
beforeEach(() => vi.stubGlobal("crypto", webcrypto));
afterEach(() => vi.unstubAllGlobals());

it("keeps a content identity across reload, recomputation, timing, names and unordered starters", async () => {
  const p = make();
  const id = await planIdentity(p);
  const clone = structuredClone(p);
  clone.solver_status = "FEASIBLE";
  clone.optimality_gap = 123;
  clone.starting_xi?.reverse();
  clone.moves.reverse();
  clone.captain!.name = "Translated";
  expect(await planIdentity(clone)).toBe(id);
  expect(await planIdentity(JSON.parse(JSON.stringify(p)))).toBe(id);
});
it("changes identity for resources, scores, bench order, later transfers and data", async () => {
  const p = make(3),
    id = await planIdentity(p);
  for (const change of [
    (p: ReturnType<typeof make>) => {
      p.bank_after_tenths = (p.bank_after_tenths ?? 0) + 1;
    },
    (p: ReturnType<typeof make>) => {
      p.plan_weeks![2]!.expected_points += 0.1;
    },
    (p: ReturnType<typeof make>) => {
      p.bench!.reverse();
    },
    (p: ReturnType<typeof make>) => {
      p.plan_weeks![2]!.chip = "wildcard";
    },
    (p: ReturnType<typeof make>) => {
      p.plan_data_id = "b".repeat(64);
    },
  ]) {
    const clone = structuredClone(p);
    change(clone);
    expect(await planIdentity(clone)).not.toBe(id);
  }
});
it("retains only known computed fields and rejects a corrupted saved content identity", async () => {
  const p = make();
  Object.assign(p, { api_key: "sentinel", provider: "sentinel" });
  Object.assign(p.captain!, { api_key: "sentinel" });
  const safe = retainedPlan(p);
  expect(JSON.stringify(safe)).not.toContain("sentinel");
  const h = addHistory(EMPTY_HISTORY, [{ id: await planIdentity(p), plan: safe }]);
  expect(await verifiedHistory(checkedHistory(JSON.parse(JSON.stringify(h)), squad))).toEqual(h);
  h.items[0]!.plan.bank_after_tenths = 999;
  expect(await verifiedHistory(h)).toEqual(EMPTY_HISTORY);
});
it("retains at most twelve plans and permits selection, undo and returning without a calculation", async () => {
  const plans = await Promise.all(
    Array.from({ length: 14 }, async (_, i) => {
      const plan = make();
      plan.bank_after_tenths = i;
      return { id: await planIdentity(plan), plan };
    }),
  );
  const h = addHistory(EMPTY_HISTORY, plans);
  expect(h.items).toHaveLength(12);
  const first = selectHistory(h, plans[2]!.id),
    second = selectHistory(first, plans[7]!.id);
  const restored = await verifiedHistory(checkedHistory(JSON.parse(JSON.stringify(second)), squad));
  expect(restored.navigation[restored.cursor]).toBe(plans[7]!.id);
  expect(restored.navigation[restored.cursor - 1]).toBe(plans[2]!.id);
  expect(selectHistory(restored, plans[2]!.id).items).toEqual(restored.items);
});

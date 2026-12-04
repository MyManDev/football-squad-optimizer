import { describe, expect, it } from "vitest";

import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { checkedPreferences } from "../advice/decisionPreferences";
import type { AdviceRequest } from "../advice/adviceClient";
import { deviceSelection } from "./selection";

const squad = mockEntrySquadEnvelopes[35249001]!.payload;
const plain: AdviceRequest = {
  leagueId: squad.league_id,
  entryId: squad.entry.entry_id,
  strategy: "saf-puan",
  window: 1,
};

describe("what the device solves", () => {
  it("is the plain plan or a held chip over one week", () => {
    expect(deviceSelection(plain, squad)).toEqual({ kind: "plain" });
    expect(deviceSelection({ ...plain, chip: "3xc" }, squad)).toEqual({
      kind: "chip",
      chip: "3xc",
    });
  });

  it("reserves device preferences for a confirmed local run", () => {
    const preferences = checkedPreferences({ no_hits: true });
    const ask = { ...plain, preferences };
    const run = {
      contract_version: "llmopt_run_v1",
      run_id: "a".repeat(32),
      stage: "base",
    } as const;
    expect(deviceSelection(ask, squad)).toBeNull();
    expect(deviceSelection({ ...ask, deviceRun: true }, squad)).toBeNull();
    expect(deviceSelection({ ...ask, run }, squad)).toBeNull();
    expect(deviceSelection({ ...ask, run, deviceRun: false }, squad)).toBeNull();
    expect(deviceSelection({ ...ask, run, deviceRun: true }, squad)).toEqual({ kind: "plain" });
  });

  it("leaves every other selection to the service", () => {
    expect(deviceSelection({ ...plain, window: 3 }, squad)).toBeNull();
    expect(deviceSelection({ ...plain, top100Weight: 20 }, squad)).toBeNull();
    expect(deviceSelection({ ...plain, managersWord: true }, squad)).toBeNull();
    expect(deviceSelection({ ...plain, model: "football" }, squad)).toBeNull();
    // The device plans for the most points only: a rival strategy is never its own.
    expect(deviceSelection({ ...plain, strategy: "fark-yarat" }, squad)).toBeNull();
    expect(
      deviceSelection({ ...plain, strategy: "ortak-koru", rivalEntryId: 35249002 }, squad),
    ).toBeNull();
    // The plain plan names no rival.
    expect(deviceSelection({ ...plain, rivalEntryId: 35249002 }, squad)).toBeNull();
    // A chip the squad document does not hold, or the automatic chip, is not the device's.
    expect(deviceSelection({ ...plain, chip: "auto" }, squad)).toBeNull();
  });

  it("takes a named weight for the pure-points plan at one week", () => {
    const named = {
      ...squad,
      device_plan: {
        held: squad.starting_xi.map((p) => p.player_id),
        bank_tenths: 0,
        free_transfers: 1,
        sell_tenths: {},
        top100_weights: [20, 50],
      },
    };
    expect(deviceSelection({ ...plain, top100Weight: 20 }, named)).toEqual({
      kind: "top100",
      weight: 20,
    });
    expect(deviceSelection({ ...plain, top100Weight: 10 }, named)).toBeNull();
    expect(deviceSelection({ ...plain, top100Weight: 20, chip: "3xc" }, named)).toBeNull();
    expect(
      deviceSelection(
        { ...plain, top100Weight: 20, strategy: "fark-yarat", rivalEntryId: 35249002 },
        named,
      ),
    ).toBeNull();
    expect(
      deviceSelection({ ...plain, top100Weight: 20, rivalEntryId: 35249002 }, named),
    ).toBeNull();
    expect(deviceSelection({ ...plain, top100Weight: 20 }, squad)).toBeNull();
  });
});

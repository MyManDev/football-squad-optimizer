import { describe, expect, it } from "vitest";

import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import type { EntrySquad } from "../types";
import { deviceComputable } from "./computable";

const SNAPSHOT = "fpl-live-20261002T104314Z-8b70515b9b31";

const own: EntrySquad = {
  ...mockEntrySquadEnvelopes[35249001]!.payload,
  source_snapshot_id: SNAPSHOT,
  device_plan: {
    held: [],
    bank_tenths: 0,
    free_transfers: 1,
    sell_tenths: {},
    top100_weights: [20, 7, 50],
  },
};

describe("the device's statement", () => {
  it("is the one-week pure-points plan at the Top 100 weights the member block names", () => {
    const statement = deviceComputable(own);
    expect(statement?.strategies).toEqual(["saf-puan"]);
    expect(statement?.windows).toEqual([1]);
    // Zero always, then the named weights the page knows; a weight it does not know is left out.
    expect(statement?.top100Weights).toEqual([0, 20, 50]);
  });

  it("is absent without the device inputs or a capture to hold them to", () => {
    expect(deviceComputable({ ...own, device_plan: null })).toBeUndefined();
    expect(deviceComputable({ ...own, source_snapshot_id: null })).toBeUndefined();
  });
});

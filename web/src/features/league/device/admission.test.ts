import { expect, it } from "vitest";
import { admittedHorizonWindows } from "./admission";
import { deviceHorizonWindows, type DevicePlanEntry } from "./types";

it("recognizes published windows in canonical order and admits both", () => {
  const entry: DevicePlanEntry = {
    held: [],
    bank_tenths: 0,
    free_transfers: 1,
    sell_tenths: {},
    horizon: { windows: [5, 1, 3, 5] },
  };
  expect(deviceHorizonWindows(entry)).toEqual([3, 5]);
  expect(admittedHorizonWindows(entry)).toEqual([3, 5]);
  expect(admittedHorizonWindows({ ...entry, horizon: { windows: [3] } })).toEqual([3]);
  expect(admittedHorizonWindows({ ...entry, horizon: undefined })).toEqual([]);
});

it("tolerates absent or malformed window data from a capture", () => {
  for (const input of [
    null,
    {},
    { horizon: null },
    { horizon: {} },
    { horizon: { windows: "35" } },
  ]) {
    expect(deviceHorizonWindows(input as DevicePlanEntry | null)).toEqual([]);
  }
});

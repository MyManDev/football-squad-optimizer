import { expect, it } from "vitest";

import fixture from "../../../fixtures/device-plan/horizons.json";
import {
  DEVICE_HORIZON_CONTRACT_VERSION,
  deviceHorizonPath,
  horizonOnTable,
  readDeviceHorizon,
} from "./horizonFile";
import { horizonInputs, type HorizonInputs } from "./lp/horizon";
import type { DevicePlanDocument } from "./types";

const { horizon, ...rest } = fixture.document as unknown as DevicePlanDocument & {
  horizon: HorizonInputs;
};
const table = rest as DevicePlanDocument;
const capture = table.source_snapshot_id;
const file = { ...horizon, source_snapshot_id: capture };

it("lives beside the capture's table", () => {
  expect(deviceHorizonPath("fpl-live-x")).toBe("device/fpl-live-x/horizon.json");
});

it("reads only the capture's own weeks under their contract", () => {
  expect(readDeviceHorizon(file, capture)).toBe(file);
  expect(file.contract_version).toBe(DEVICE_HORIZON_CONTRACT_VERSION);
  expect(readDeviceHorizon(file, "another")).toBeNull();
  expect(
    readDeviceHorizon({ ...file, contract_version: "league_device_horizon_v2" }, capture),
  ).toBeNull();
  expect(readDeviceHorizon({ ...file, weeks: null }, capture)).toBeNull();
  expect(readDeviceHorizon(null, capture)).toBeNull();
});

it("leaves the weeks as published on a table no newer word changed", () => {
  const on = horizonOnTable(file, table);
  expect(on.weeks).toEqual(file.weeks);
  expect(horizonInputs({ ...table, horizon: on } as DevicePlanDocument, 5)).toEqual(on);
});

it("takes a changed table's first week and its prices, and keeps the later weeks' points", () => {
  const [first, second] = table.players;
  const changed: DevicePlanDocument = {
    ...table,
    players: table.players.map((player) =>
      player.id === first!.id
        ? { ...player, expected_points: 0, coefficients: [0, 0, 0] }
        : player.id === second!.id
          ? { ...player, buy_tenths: player.buy_tenths + 1 }
          : player,
    ),
  };
  const on = horizonOnTable(file, changed);
  const week = (index: number, id: number) => on.weeks[index]!.players.find((p) => p.id === id)!;
  const was = (index: number, id: number) => file.weeks[index]!.players.find((p) => p.id === id)!;
  expect(week(0, first!.id)).toMatchObject({ expected_points: 0, coefficients: [0, 0, 0] });
  expect(week(1, first!.id).expected_points).toBe(was(1, first!.id).expected_points);
  for (const index of on.weeks.keys()) {
    expect(week(index, second!.id).buy_tenths).toBe(second!.buy_tenths + 1);
  }
  // The weeks still hold to the changed table, so the solve reads them.
  expect(() => horizonInputs({ ...changed, horizon: on } as DevicePlanDocument, 5)).not.toThrow();
  // The published weeks do not hold to it.
  expect(() => horizonInputs({ ...changed, horizon: file } as DevicePlanDocument, 5)).toThrow();
});

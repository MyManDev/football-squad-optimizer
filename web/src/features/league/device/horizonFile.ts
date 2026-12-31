/**
 * The capture's longer windows for a device solve (`docs/contracts/league_device_plan_v1.md`,
 * "The capture's longer windows"): the weeks a three- or five-week plan is solved over, in
 * `data/device/<capture>/horizon.json` beside the capture's table. The page reads it only when
 * a member asks the device for such a plan. Anything but the capture's own document reads as
 * null, and the page then asks the service.
 */

import { isTimeoutError, type RequestOptions } from "../../../data/request";
import type { DevicePlanTableRef } from "../directory";
import { assertEnvelope } from "../publicationShape";
import { fetchPublishedJson } from "../publishedJson";
import type { HorizonInputs } from "./lp/horizon";
import type { DevicePlanDocument } from "./types";

export const DEVICE_HORIZON_CONTRACT_VERSION = "league_device_horizon_v1";

/** The file's path relative to `data/`, beside the capture's table. */
export function deviceHorizonPath(capture: string): string {
  return `device/${capture}/horizon.json`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * The payload as the longer windows of `capture`, or null where it is not that document. The
 * weeks themselves are held to the table when the solve reads them (`lp/horizon.ts`).
 */
export function readDeviceHorizon(payload: unknown, capture: string): HorizonInputs | null {
  if (
    !isRecord(payload) ||
    payload.contract_version !== DEVICE_HORIZON_CONTRACT_VERSION ||
    payload.source_snapshot_id !== capture ||
    !Array.isArray(payload.windows) ||
    !Array.isArray(payload.weeks) ||
    !isRecord(payload.rules)
  ) {
    return null;
  }
  return payload as unknown as HorizonInputs;
}

/**
 * The longer windows of `capture`. Where the league's directory names this capture's table,
 * its digest versions the address, so a republish of the capture replaces both. Anything but
 * the capture's own document reads as null; an abort is not an absence, and neither is a read
 * that ran out of time.
 */
export async function loadDeviceHorizon(
  capture: string,
  table?: DevicePlanTableRef,
  options?: RequestOptions,
): Promise<HorizonInputs | null> {
  const version =
    table !== undefined && table.path.split("/")[1] === capture ? `?v=${table.sha256}` : "";
  try {
    const envelope = assertEnvelope<unknown>(
      await fetchPublishedJson(
        `${import.meta.env.BASE_URL}data/`,
        `${deviceHorizonPath(capture)}${version}`,
        options,
      ),
    );
    return readDeviceHorizon(envelope.payload, capture);
  } catch (error) {
    options?.signal?.throwIfAborted();
    if (isTimeoutError(error)) throw error;
    return null;
  }
}

/**
 * The weeks on the table a solve reads. Where FPL's newest word changed the table
 * (`livePlayers/liveTable.ts`), the first week takes the table's points and coefficients (and
 * its points under each Top 100 weight) and every week the table's prices, as the contract
 * says; the later weeks keep their points. On
 * a table no word changed this returns the same weeks, so the solve is the published one.
 */
export function horizonOnTable(horizon: HorizonInputs, table: DevicePlanDocument): HorizonInputs {
  const byId = new Map(table.players.map((player) => [player.id, player]));
  return {
    ...horizon,
    weeks: horizon.weeks.map((week, index) => ({
      ...week,
      players: week.players.map((player) => {
        const now = byId.get(player.id);
        if (now === undefined) return player;
        return index === 0
          ? {
              ...player,
              buy_tenths: now.buy_tenths,
              expected_points: now.expected_points,
              coefficients: [now.coefficients[0], now.coefficients[1], now.coefficients[2]],
              ...(now.top100_scaled === undefined ? {} : { top100_scaled: now.top100_scaled }),
            }
          : { ...player, buy_tenths: now.buy_tenths };
      }),
    })),
  };
}

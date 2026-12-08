/**
 * Which selections the device can solve from the published inputs, and what each one
 * needs: the plain pure-points plan over one week; the same with a chip the member still
 * holds; the plan at a Top 100 weight the member block names. Nothing switched on beyond
 * that (the club's word, the football model, preferences, a longer window) is the service's.
 */

import type { AdviceRequest } from "../advice/adviceClient";
import type { EntrySquad } from "../types";
import { oneWeekPreferences } from "./preferences";
import { oneWeekBundle } from "./preferenceBundle";
import { isDeviceChip, isDevicePlanEntry, type DeviceChip } from "./types";

export type DeviceSelection =
  { kind: "plain" } | { kind: "chip"; chip: DeviceChip } | { kind: "top100"; weight: number };

/**
 * The chip the request asks to play, if it is one the device can solve: a chip the squad
 * document says the member can still play this gameweek, as the server reads the
 * member's chip menu (a half still available whose window holds the decided gameweek).
 * Null for no chip; undefined for a chip the device cannot take.
 */
export function deviceChip(
  request: Pick<AdviceRequest, "chip">,
  squad: Pick<EntrySquad, "chips">,
): DeviceChip | null | undefined {
  const chip = request.chip ?? null;
  if (chip === null) return null;
  if (!isDeviceChip(chip) || !squad.chips?.known) return undefined;
  const halves = squad.chips.states[chip];
  const gameweek = squad.chips.gameweek;
  const playable =
    halves !== undefined &&
    Object.values(halves).some(
      (half) =>
        half !== null &&
        half.state === "available" &&
        half.start_event <= gameweek &&
        gameweek <= half.stop_event,
    );
  return playable ? chip : undefined;
}

/** The selection the device would solve for this request, or null where it is the service's. */
export function deviceSelection(
  request: AdviceRequest,
  squad: Pick<EntrySquad, "chips" | "device_plan">,
  allowRunPreferences = request.deviceRun === true,
): DeviceSelection | null {
  if (
    // Ordinary member links have no confirmed run. Their preferences are served remotely.
    ((request.preferences || request.preferenceBundle) && (!request.run || !allowRunPreferences)) ||
    request.window !== 1 ||
    (request.managersWord ?? false) ||
    (request.model ?? "current") !== "current"
  ) {
    return null;
  }
  const chip = deviceChip(request, squad);
  if (chip === undefined) return null;
  if (request.preferences) {
    try {
      oneWeekPreferences(request.preferences);
    } catch {
      return null;
    }
    // These combinations have not passed the frozen twenty-member parity gate.
    if (chip !== null || request.strategy !== "saf-puan" || (request.top100Weight ?? 0) !== 0)
      return null;
  }
  if (request.preferenceBundle) {
    try {
      const bundle = oneWeekBundle(request.preferenceBundle, request.preferences);
      if (
        chip !== null ||
        [...bundle.slots, ...bundle.choices.map((choice) => choice.selection)].some(
          (selection) => selection?.chip != null,
        )
      )
        return null;
    } catch {
      return null;
    }
  }
  // The device plans for the most points, against no rival.
  if (request.strategy !== "saf-puan" || (request.rivalEntryId ?? null) !== null) return null;
  const weight = request.top100Weight ?? 0;
  if (weight !== 0) {
    // The entry block names the weights the shared document carries.
    const offered = isDevicePlanEntry(squad.device_plan)
      ? (squad.device_plan.top100_weights ?? [])
      : [];
    return offered.includes(weight) && chip === null ? { kind: "top100", weight } : null;
  }
  return chip === null ? { kind: "plain" } : { kind: "chip", chip };
}

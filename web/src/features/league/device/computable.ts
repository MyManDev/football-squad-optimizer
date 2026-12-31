/**
 * What the device can compute for a member, stated the way the service's capabilities
 * are: the strategy, the window, the Top 100 weights and the chips. The page's controls
 * offer a selection from any of its three sources (the publish, the service, the device);
 * this is the device's statement, made from the member's published inputs.
 */

import type { DeviceComputable } from "../advice/adviceSelection";
import { isTop100Weight } from "../types/top100";
import type { EntrySquad } from "../types";
import { admittedHorizonWindows, admittedTop100Windows } from "./admission";
import { deviceChip } from "./selection";
import { DEVICE_CHIPS, isDevicePlanEntry } from "./types";

/** The device's statement for this member, or undefined where the publish wrote no inputs. */
export function deviceComputable(
  squad: Pick<EntrySquad, "device_plan" | "source_snapshot_id" | "chips">,
): DeviceComputable | undefined {
  if (!isDevicePlanEntry(squad.device_plan) || squad.source_snapshot_id === null) return undefined;
  return {
    strategies: ["saf-puan"],
    // The longer windows plain, under a Top 100 weight, or with a chip in the first week.
    windows: [1, ...admittedHorizonWindows(squad.device_plan)],
    top100Weights: [0, ...(squad.device_plan.top100_weights ?? []).filter(isTop100Weight)],
    top100Windows: [1, ...admittedTop100Windows(squad.device_plan)],
    chips: DEVICE_CHIPS.filter((chip) => deviceChip({ chip }, squad) === chip),
    chipWindows: [1, ...admittedHorizonWindows(squad.device_plan)],
  };
}

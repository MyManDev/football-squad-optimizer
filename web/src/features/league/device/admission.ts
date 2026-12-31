/**
 * The longer windows a member's own device solves. The owner admitted both on 18 December
 * 2026, phones included, each under its own ceiling (`solve/ceiling.ts`): a device that does
 * not prove the plan within it hands the request to the service, which answers instead. The
 * three-week reading on a slowed desktop finished 90 runs of 90 under 60 seconds
 * (`docs/research/device_window_admission_w3.md`); five weeks and phones were not measured.
 */
import { deviceHorizonWindows, type DevicePlanEntry } from "./types";

const admittedWindows: readonly (3 | 5)[] = [3, 5];

export function admittedHorizonWindows(entry: DevicePlanEntry): Array<3 | 5> {
  return deviceHorizonWindows(entry).filter((window) => admittedWindows.includes(window));
}

/**
 * The longer windows the device solves under a Top 100 weight: the admitted ones, where the
 * capture's weeks state the weighted points (the owner's of 31 December 2026).
 */
export function admittedTop100Windows(entry: DevicePlanEntry): Array<3 | 5> {
  return entry.horizon?.top100 === true ? admittedHorizonWindows(entry) : [];
}

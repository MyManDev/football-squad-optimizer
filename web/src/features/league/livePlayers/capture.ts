/**
 * Whether FPL's newest word is newer than the capture a page shows. The forwarder serves its
 * last good copy, up to two days old, while FPL refuses or fails; a copy older than the morning's
 * capture would put back statuses and prices the capture had already moved past.
 */

import type { FplPlayers } from "../forwarder/documents";

/**
 * When the capture named by `snapshotId` was taken: 'fpl-live-20261218T020114Z-4b1780c16139'
 * was taken at 02:01:14 UTC on 18 December 2026. Null for a name without its time.
 */
export function captureTime(snapshotId: string | null | undefined): number | null {
  const match = /(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z/.exec(snapshotId ?? "");
  if (match === null) return null;
  const [, year, month, day, hour, minute, second] = match.map(Number);
  const time = Date.UTC(year!, month! - 1, day!, hour!, minute!, second!);
  return Number.isFinite(time) ? time : null;
}

/** The players document where it was read no earlier than the capture; null where it was. */
export function newerThanCapture(
  live: FplPlayers | null,
  snapshotId: string | null | undefined,
): FplPlayers | null {
  if (live === null) return null;
  const capture = captureTime(snapshotId);
  if (capture === null) return live;
  const read = Date.parse(live.source_time);
  return Number.isFinite(read) && read >= capture ? live : null;
}

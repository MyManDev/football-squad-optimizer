/** Whether the plan's week is still open at its deadline, as the plan page reads it. */

import { openPlanWeek } from "../../../lib/weekState";

export function deadlinePolicy(gameweek: number, deadline: string | null, now: number) {
  const time = deadline === null ? NaN : Date.parse(deadline);
  if (!Number.isSafeInteger(time) || !Number.isSafeInteger(now))
    return { open: false, closed: false };
  const open = openPlanWeek([{ gameweek, deadline: BigInt(time) }], BigInt(now)) === gameweek;
  return { open, closed: !open };
}

export function deadlineOpen(deadline: string | null, gameweek: number, now = Date.now()) {
  return deadlinePolicy(gameweek, deadline, now).open;
}

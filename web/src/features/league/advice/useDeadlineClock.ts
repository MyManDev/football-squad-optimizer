/** The deadline's clocks a page reads: hooks over the plain deadline reads of `deadline.ts`. */

import { useMinuteClock } from "../../../lib/useMinuteClock";
import { useFixtures } from "../../fixtures/useFixtures";
import { gameweekDeadline, passedDeadline } from "./deadline";

/** A clock that updates at the stated deadline as well as once a minute. */
export function useDeadlineClock(deadlineUtc: string | null): number {
  return useMinuteClock(Date.now, deadlineUtc === null ? null : Date.parse(deadlineUtc));
}

/** The gameweek's deadline if it has passed. */
export function useDeadlinePassed(
  season: string | undefined,
  gameweek: number | undefined,
): string | null {
  const { data } = useFixtures();
  const deadline = gameweekDeadline(data, season, gameweek);
  const now = useDeadlineClock(deadline);
  return passedDeadline(deadline, now);
}

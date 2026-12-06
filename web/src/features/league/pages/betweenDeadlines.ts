import type { FixturesPayload } from "../../fixtures/types";
import { gameweekDeadline } from "../advice/deadline";
import type { LeagueMembers } from "../types";

/** The published week's deadline is inclusive and the next deadline is exclusive. */
export function betweenDeadlines(
  week: Pick<LeagueMembers, "season" | "gameweek">,
  fixtures: FixturesPayload | null | undefined,
  now: number,
): boolean {
  const start = gameweekDeadline(fixtures, week.season, week.gameweek);
  const next = gameweekDeadline(fixtures, week.season, week.gameweek + 1);
  return (
    start !== null &&
    Date.parse(start) <= now &&
    (next !== null ? now < Date.parse(next) : week.gameweek === 38)
  );
}

/**
 * The calendar's clubs by the name the game displays them under, as the capture's table names a
 * player's club. Null where there is no calendar, and where a name stands for two clubs or a
 * club for two names: such a calendar cannot say whose match is whose.
 */

import type { FixturesPayload } from "../fixtures/types";

export function clubIdsByName(
  fixtures: FixturesPayload | null | undefined,
): ReadonlyMap<string, number> | null {
  if (!fixtures) return null;
  const names = new Map<number, string>();
  for (const week of fixtures.gameweeks) {
    for (const fixture of week.fixtures) {
      for (const team of [fixture.home, fixture.away]) {
        const known = names.get(team.team_id);
        if (known !== undefined && known !== team.name) return null;
        names.set(team.team_id, team.name);
      }
    }
  }
  const ids = new Map([...names].map(([club, name]) => [name, club]));
  return ids.size === names.size ? ids : null;
}

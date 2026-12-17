/** What the published fixture list says about the clubs' gameweeks: how often each one plays. */

import type { FixturesPayload } from "../../../fixtures/types";

/** Each club's matches in each of the weeks, by the name the game displays it under. */
export function clubMatches(
  fixtures: FixturesPayload,
  weeks: readonly number[],
): Map<string, number[]> {
  const matches = new Map<string, number[]>();
  for (const { gameweek, fixtures: played } of fixtures.gameweeks) {
    for (const club of played.flatMap(({ home, away }) => [home.name, away.name])) {
      const counts = matches.get(club) ?? weeks.map(() => 0);
      const index = weeks.indexOf(gameweek);
      if (index >= 0) counts[index]! += 1;
      matches.set(club, counts);
    }
  }
  return matches;
}

/** How many clubs play twice in a gameweek, and how many have no match in it. */
export function oddClubs(
  fixtures: FixturesPayload,
  gameweek: number,
): { twice: number; blank: number } {
  const counts = [...clubMatches(fixtures, [gameweek]).values()].map(([matches]) => matches!);
  return {
    twice: counts.filter((matches) => matches > 1).length,
    blank: counts.filter((matches) => matches === 0).length,
  };
}

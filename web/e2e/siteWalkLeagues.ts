import type { Publication } from "./liveVisit";

/**
 * The leagues the walk after a deploy opens, and the member it takes in each: read once, before
 * any page, by `siteWalk.setup.ts`, and handed to the walk's workers in `SITE_WALK_PICKS`.
 */

/**
 * The game's own public leagues, so that no private league is named here: a club league and a
 * country league, both past one page of members. `SITE_WALK_LEAGUES`, league ids separated by
 * commas or spaces, replaces them; the first published league is always walked.
 */
export const PUBLIC_LEAGUES = [1, 239];

/** Where the setup hands its picks to the workers. */
export const PICKS_VARIABLE = "SITE_WALK_PICKS";

export interface Walked {
  /** Names the league in titles and errors without its id. */
  label: string;
  /** None for the first league the site publishes, read from its directory. */
  leagueId: number | null;
}

export interface Pick {
  label: string;
  /** The member the walk visits as, or none when the pick failed. */
  member: Publication | null;
  /** Why the pick failed, naming no league or member; none when it did not. */
  failure: string | null;
}

export function walkedLeagues(value: string | undefined): Walked[] {
  const named = (value ?? "")
    .split(/[\s,]+/)
    .filter(Boolean)
    .map(Number)
    .filter((id) => Number.isSafeInteger(id) && id > 0);
  const forwarded = [...new Set(named.length > 0 ? named : PUBLIC_LEAGUES)];
  return [
    { label: "published league", leagueId: null },
    ...forwarded.map((leagueId, index) => ({
      label: `forwarded league ${String.fromCharCode(65 + index)}`,
      leagueId,
    })),
  ];
}

/** The picks the setup handed over, by label; an empty map outside a walk. */
export function readPicks(): Map<string, Pick> {
  const raw = process.env[PICKS_VARIABLE];
  const picks = raw ? (JSON.parse(raw) as Pick[]) : [];
  return new Map(picks.map((pick) => [pick.label, pick]));
}

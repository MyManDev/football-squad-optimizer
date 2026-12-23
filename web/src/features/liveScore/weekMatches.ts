/**
 * The live week's matches view, `week_matches_v1` (`docs/contracts/week_matches_v1.md`): the
 * activity view whole, and each of the week's fixtures as it stands at the read. The score and
 * the activity keep their own strict readers; matches that do not describe exactly the week's
 * fixtures are read as none, so a row then shows what it showed before and never loses its
 * points.
 */

import { weekActivity, type LiveActivity } from "./weekActivity";
import { WeekLiveError, type WeekLive } from "./weekLive";

export interface LiveMatch {
  id: number;
  started: boolean;
  /** The final whistle has gone; the fixture's `finished` waits for FPL's confirmed bonus. */
  full_time: boolean;
  /** The match minute FPL gives. */
  minute: number;
  home_score: number | null;
  away_score: number | null;
}

export interface WeekMatches {
  contract_version: "week_matches_v1";
  week: WeekLive;
  activity: LiveActivity | null;
  matches: LiveMatch[] | null;
}

const MATCH_FIELDS = ["id", "started", "full_time", "minute", "home_score", "away_score"];

const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const count = (value: unknown): value is number =>
  Number.isSafeInteger(value) && (value as number) >= 0;
const score = (value: unknown) => value === null || count(value);

/** The view's matches, or null where they are not exactly the week's fixtures as they can stand. */
function matchesOf(value: unknown, week: WeekLive): LiveMatch[] | null {
  if (!Array.isArray(value)) return null;
  const fixtures = new Set(week.fixtures.map((fixture) => fixture.id));
  const seen = new Set<number>();
  for (const row of value as unknown[]) {
    if (
      !record(row) ||
      !Object.keys(row).every((key) => MATCH_FIELDS.includes(key)) ||
      !MATCH_FIELDS.every((key) => key in row) ||
      !count(row.id) ||
      !fixtures.has(row.id) ||
      seen.has(row.id) ||
      typeof row.started !== "boolean" ||
      typeof row.full_time !== "boolean" ||
      !count(row.minute) ||
      !score(row.home_score) ||
      !score(row.away_score) ||
      (row.home_score === null) !== (row.away_score === null) ||
      (!row.started && (row.home_score !== null || row.full_time))
    ) {
      return null;
    }
    seen.add(row.id);
  }
  return seen.size === fixtures.size ? (value as LiveMatch[]) : null;
}

export function weekMatches(value: unknown): WeekMatches {
  if (
    !record(value) ||
    value.contract_version !== "week_matches_v1" ||
    !("matches" in value) ||
    !Object.keys(value).every((key) =>
      ["contract_version", "week", "activity", "matches"].includes(key),
    )
  ) {
    throw new WeekLiveError("invalid_matches");
  }
  const { week, activity } = weekActivity({
    contract_version: "week_activity_v1",
    week: value.week,
    activity: value.activity,
  });
  return {
    contract_version: "week_matches_v1",
    week,
    activity,
    matches: matchesOf(value.matches, week),
  };
}

import { weekState } from "../../../lib/weekState";
import type { FixturesPayload } from "../../fixtures/types";
import type { EntrySquad, Scoreboard } from "../types";

/** Same-season inputs and published row identities for the member page and league bar. */
export function memberWeekPolicy(
  squad: Pick<EntrySquad, "gameweek" | "season" | "league_id">,
  fixtures: FixturesPayload | null | undefined,
  scoreboard: Scoreboard | null | undefined,
  now: number,
) {
  const calendar = fixtures?.season === squad.season ? fixtures : null;
  const events =
    scoreboard?.season === squad.season && scoreboard.league_id === squad.league_id
      ? scoreboard.gameweeks
      : [];
  const published = [squad.gameweek];
  return weekState({
    treeGameweek: squad.gameweek,
    events,
    fixtures: calendar,
    now,
    current: {
      topBar: squad.gameweek,
      plan: squad.gameweek,
      resources: squad.gameweek,
      memberRail: squad.gameweek,
    },
    available: {
      topBar: published,
      plan: published,
      resources: published,
      memberRail: calendar?.gameweeks.map((week) => week.gameweek) ?? [],
    },
  });
}

/** The week a top bar names, with its deadline and whether that deadline has passed. */
export interface TopBarWeek {
  gameweek: number;
  deadline: string | null;
  passed: boolean;
}

/**
 * The week a top bar names. While the published week's deadline is open, it is that week. Once
 * it has passed, the published week stays until the next publish, but the member's next
 * decision is the calendar's coming week: the first week whose deadline is still ahead of the
 * clock. The bar names that week and its deadline, as LIVE names the week to come, so the two
 * never disagree. With no such week in the calendar the bar keeps the passed one.
 */
export function topBarWeek(
  state: ReturnType<typeof memberWeekPolicy>,
  fixtures: FixturesPayload | null | undefined,
  season: string,
  published: { gameweek: number; deadline: string | null; passed: boolean },
): TopBarWeek {
  if (!published.passed || state.nextGameweek === null) return published;
  const coming = fixtures?.season === season ? fixtures : null;
  const deadline =
    coming?.gameweeks.find((week) => week.gameweek === state.nextGameweek)?.deadline_utc ?? null;
  const time = deadline === null ? NaN : Date.parse(deadline);
  if (!Number.isFinite(time) || time <= state.clock) return published;
  return { gameweek: state.nextGameweek, deadline, passed: false };
}

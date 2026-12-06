import { weekState, type WeekState } from "../../../lib/weekState";
import type { FixturesPayload } from "../../fixtures/types";
import { gameweekDeadline } from "../advice/deadline";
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
  deadlineGameweek?: number;
}

/**
 * Once play moves past the published week, its heading stays with the published figures.
 * The next week's own deadline is named separately until that week's publication arrives.
 */
export function topBarWeek(
  state: WeekState,
  fixtures: FixturesPayload | null | undefined,
  season: string,
  published: TopBarWeek,
): TopBarWeek {
  const deadlineGameweek = state.topBarDeadlineGameweek;
  if (deadlineGameweek === null || deadlineGameweek === published.gameweek) return published;
  const deadline = gameweekDeadline(fixtures, season, deadlineGameweek);
  if (deadline === null) return published;
  return {
    gameweek: published.gameweek,
    deadlineGameweek,
    deadline,
    passed: Date.parse(deadline) <= state.clock,
  };
}

/**
 * The member page's top bar: the week policy it is drawn from and the week it names. Given no
 * clock it presents the caller's closed or open state and reads no calendar.
 */
export function memberTopBar(
  squad: Pick<EntrySquad, "gameweek" | "season" | "league_id">,
  fixtures: FixturesPayload | null | undefined,
  scoreboard: Scoreboard | null | undefined,
  deadlinePassed: string | null,
  now: number | undefined,
): { state: WeekState; week: TopBarWeek } {
  const state = memberWeekPolicy(squad, now === undefined ? null : fixtures, scoreboard, now ?? 0);
  const deadline =
    deadlinePassed ??
    state.planDeadline ??
    gameweekDeadline(fixtures, squad.season, squad.gameweek);
  const week = topBarWeek(state, fixtures, squad.season, {
    gameweek: state.weeks.topBar ?? squad.gameweek,
    deadline,
    passed: deadlinePassed !== null,
  });
  return { state, week };
}

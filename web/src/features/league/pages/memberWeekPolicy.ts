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
}

/**
 * The week a top bar names: the week LIVE names, once that is later than the published week.
 * LIVE names the week being played while one is (the policy's `live` week), and otherwise the
 * week it waits for (`liveWaiting`); `state` is the page's own week policy, so the bar reads
 * LIVE's week from the calendar, clock and scoreboard LIVE reads it from. Until LIVE moves past
 * the published week the bar names that week, counting down to its deadline and then saying it
 * has passed. From then on it names LIVE's week with that week's own deadline, counted down
 * while it is ahead and said to have passed once it is not. From the published week's deadline
 * on, LIVE never names an earlier week, so from then on the bar and LIVE never disagree. Before
 * that deadline the bar names the published week, the one the page decides, even where LIVE
 * still follows the week before it.
 */
export function topBarWeek(
  state: WeekState,
  fixtures: FixturesPayload | null | undefined,
  season: string,
  published: TopBarWeek,
): TopBarWeek {
  const live = state.targets.live ?? state.targets.liveWaiting;
  if (live === null || live <= published.gameweek) return published;
  const deadline = gameweekDeadline(fixtures, season, live);
  return {
    gameweek: live,
    deadline,
    passed: deadline !== null && Date.parse(deadline) <= state.clock,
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

/**
 * The calendar's next week whose deadline is still ahead of `clock`, with that deadline; null
 * where the calendar is another season's or names none.
 */
export function nextOpenWeek(
  fixtures: FixturesPayload | null | undefined,
  season: string,
  clock: number,
): { gameweek: number; deadline: string } | null {
  const calendar = fixtures?.season === season ? fixtures : null;
  const open = (calendar?.gameweeks ?? [])
    .filter((week) => Date.parse(week.deadline_utc) > clock)
    .sort((a, b) => a.gameweek - b.gameweek)[0];
  return open === undefined ? null : { gameweek: open.gameweek, deadline: open.deadline_utc };
}

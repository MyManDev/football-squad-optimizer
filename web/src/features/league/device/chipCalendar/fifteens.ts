/**
 * The fifteens the chip calendar weighs, each from one solve of the device's one-week model.
 *
 * Without a chip the member makes each week's plan as the site would advise it, so a week
 * starts from the squad, the bank and the free transfers the one before it left. Read on the
 * squad held now, the weeks ahead would look as if nobody ever used the transfers they save,
 * and a Wildcard worth all of them. A Bench Boost pays for the bench too, so its fifteen is
 * chosen with all of it counting, within the week's free transfers, and the weeks after it
 * start from it: the players bought for it stay, and the transfers it took are gone. The game
 * gives the squad and the transfers back after a Free Hit, so the weeks after one start from
 * where it was played. A Free Hit and a Wildcard buy the best fifteen money allows, for the
 * one week and for every week left.
 *
 * What a week starts from follows from the weeks played before it, which its way names
 * (`wayTo`). Where every club plays as many matches in every week as now, the weeks share this
 * week's points, and ways of the same length are one. Where a club's matches differ, each week
 * is solved on its own points. Either way the number of solves is known before the first one,
 * so the page can count them. Only a week's primary problem is solved: equal fifteens are
 * worth the same here, so no tie needs settling. This runs in the worker, after the plain plan
 * of the same request.
 */

import type { ChipName } from "../../chipShape";
import { memberWeekProblem, type MemberWeekOptions } from "../lp/memberWeek";
import { chosenIds, EXACT, lpText, type LpSolver } from "../lp/problem";
import { DevicePlanRefused, inSolverOrder } from "../solve/week";
import { benchCoefficient } from "../../types/devicePlan";
import type { DevicePlanAnswer, DevicePlanDocument, DevicePlanEntry } from "../types";

/** What the page asks the worker for: the chips to place and the weeks left to play them in. */
export interface CalendarQuery {
  chips: ChipName[];
  /** In order, from the gameweek being decided. */
  weeks: number[];
  /**
   * By club, its matches in each of those weeks over its matches now; for a club in `idle`, its
   * matches in each week. Absent where every club plays as many in every one of them.
   */
  shares?: Record<string, number[]>;
  /**
   * The clubs with no match in the week being decided. Their players are worth nothing in it,
   * and a later week reads them from their next match: `next_match_expected_points` times the
   * club's matches in that week.
   */
  idle?: string[];
  /** The gameweek a chip opens in, where it has to wait for it. */
  opens?: Partial<Record<ChipName, number>>;
}

/** A fifteen the member can hold in a week without a Free Hit or a Wildcard. */
export interface HeldFifteen {
  /** The weeks played up to it, its own the last (`wayTo`). */
  way: string;
  fifteen: number[];
  /** What the way has paid for transfers by then. */
  paid: number;
  /** The free transfers it leaves for the week after. */
  left: number;
}

/** The fifteens as the worker posts them. */
export interface CalendarFifteens {
  /** The free transfers the member has now. */
  free: number;
  held: HeldFifteen[];
  /** By the week the Free Hit is played in. */
  freehit: [week: number, fifteen: number[]][];
  /** By the week the Wildcard is played in, for every week from it on. */
  wildcard: [week: number, fifteen: number[]][];
  /** By the week of a Bench Boost after a Wildcard, with all fifteen counting in it. */
  wildcardBoost: [week: number, fifteen: number[]][];
}

/** For each week, the first one in which every club plays as many matches as in it. */
function firstAlike({ weeks, shares = {} }: CalendarQuery): number[] {
  const matches = weeks.map((_, index) =>
    Object.values(shares)
      .map((of) => of[index])
      .join(),
  );
  return matches.map((week) => matches.indexOf(week));
}

/** Between the weeks of a way, and after the one a Bench Boost is played in. */
const [NEXT, BOOST] = [".", "b"];

/**
 * The way to a week, where a Free Hit and a Bench Boost are played in these weeks or in none:
 * every week up to it by the first one like it, the Bench Boost's marked and the Free Hit's
 * left out, since the game gives the squad and the transfers back after it.
 */
export function wayTo(
  query: CalendarQuery,
): (week: number, freehit: number | null, bboost: number | null) => string {
  const first = firstAlike(query);
  return (week, freehit, bboost) =>
    query.weeks
      .flatMap((other, index) =>
        other > week || other === freehit
          ? []
          : [`${first[index]}${other === bboost ? BOOST : ""}`],
      )
      .join(NEXT);
}

/** Every way the plans of a query can take, a shorter one before the ones it leads to. */
function waysOf(query: CalendarQuery): string[] {
  const to = wayTo(query);
  const played = (chip: ChipName) => [null, ...(query.chips.includes(chip) ? query.weeks : [])];
  const ways = played("freehit").flatMap((freehit) =>
    played("bboost")
      .filter((bboost) => bboost === null || bboost !== freehit)
      .flatMap((bboost) =>
        query.weeks.filter((week) => week !== freehit).map((week) => to(week, freehit, bboost)),
      ),
  );
  const length = (way: string) => way.split(NEXT).length;
  return [...new Set(ways)].sort((a, b) => length(a) - length(b));
}

/** The solves a query makes beside the plain plan, whose fifteen is this week's own. */
export function calendarSolves(query: CalendarQuery): number {
  const count = query.weeks.length;
  if (query.chips.length === 0 || count === 0) return 0;
  const one = (chip: ChipName) => (query.chips.includes(chip) ? 1 : 0);
  const [freehit, wildcard, boost] = [one("freehit"), one("wildcard"), one("bboost")];
  const kinds = new Set(firstAlike(query)).size;
  const built =
    kinds === 1
      ? Math.max(freehit, wildcard) + wildcard * boost
      : freehit * kinds + wildcard * count + wildcard * boost * kinds;
  return waysOf(query).length - 1 + built;
}

/**
 * The table with each player's points times his club's share, scaled as the server scales. A
 * player of an idle club is read from his next match instead of from this week's nothing.
 */
function tableTimes(
  document: DevicePlanDocument,
  share: (club: string) => number,
  idle: ReadonlySet<string>,
): DevicePlanDocument {
  return {
    ...document,
    players: document.players.map((player) => {
      const times = share(player.team);
      const resting = idle.has(player.team);
      if (times === 1 && !resting) return player;
      const points =
        (resting ? (player.next_match_expected_points ?? 0) : player.expected_points) * times;
      const scaled = Math.round(points * document.rules.expected_points_scale);
      const bench = benchCoefficient(scaled);
      return { ...player, expected_points: points, coefficients: [bench, scaled - bench, scaled] };
    }),
  };
}

/**
 * The players a fifteen of this table could need. One who is not held is left out where
 * players of his position from enough clubs cost no more and score no less: the rest of a
 * fifteen fills at most four clubs and takes at most the other places of his position, so one
 * of them can always stand in for him. The optimum is the same, two to three times sooner.
 */
function contenders(document: DevicePlanDocument, held: readonly number[]): DevicePlanDocument {
  const { players, rules } = document;
  const filled = Math.floor((rules.squad_size - 1) / rules.max_players_per_team);
  const needed = new Set(held);
  for (const [position, places] of Object.entries(rules.squad_position_limits)) {
    const ranked = players
      .filter((player) => player.position === position)
      .sort(
        (a, b) =>
          b.expected_points - a.expected_points || a.buy_tenths - b.buy_tenths || a.id - b.id,
      );
    ranked.forEach((player, index) => {
      const clubs = new Set<string>();
      for (const other of ranked.slice(0, index)) {
        if (other.buy_tenths <= player.buy_tenths) clubs.add(other.team);
        if (clubs.size === filled + places) return;
      }
      needed.add(player.id);
    });
  }
  return { ...document, players: players.filter((player) => needed.has(player.id)) };
}

/**
 * What the member holds a week after they moved to `fifteen`: what the sales left in the bank,
 * the new players at the price they were bought for, and one more free transfer.
 */
function weekLater(
  entry: DevicePlanEntry,
  fifteen: readonly number[],
  { players, rules }: Pick<DevicePlanDocument, "players" | "rules">,
): DevicePlanEntry {
  const buys = new Map(players.map((player) => [player.id, player.buy_tenths]));
  const sells = (id: number) => entry.sell_tenths[String(id)] ?? buys.get(id)!;
  const total = (ids: number[], of: (id: number) => number) =>
    ids.reduce((sum, id) => sum + of(id), 0);
  const bought = fifteen.filter((id) => !entry.held.includes(id));
  const sold = entry.held.filter((id) => !fifteen.includes(id));
  const unused = Math.max(0, entry.free_transfers - bought.length);
  return {
    ...entry,
    held: [...fifteen],
    bank_tenths: entry.bank_tenths + total(sold, sells) - total(bought, (id) => buys.get(id)!),
    free_transfers: Math.min(rules.max_free_transfers, unused + 1),
    sell_tenths: Object.fromEntries(fifteen.map((id) => [String(id), sells(id)])),
  };
}

/** The last week of a way: what it starts from, the fifteen made of it and the way's hits. */
interface Step {
  from: DevicePlanEntry;
  fifteen: number[];
  paid: number;
}

/**
 * Every fifteen of a query. Throws `DevicePlanRefused` where a solve is not proved: a
 * calendar with a week missing would compare weeks it did not read.
 */
export function solveFifteens(
  solver: LpSolver,
  published: DevicePlanDocument,
  entry: DevicePlanEntry,
  query: CalendarQuery,
  planned: Pick<DevicePlanAnswer, "squad" | "transfer_hit_points">,
  onSolve?: (done: number) => void,
): CalendarFifteens {
  const { chips, weeks, shares = {} } = query;
  const idle = new Set(query.idle ?? []);
  const document = inSolverOrder(published);
  const { rules } = document;
  const has = (chip: ChipName) => chips.includes(chip);
  const first = firstAlike(query);
  const alike = first.every((index) => index === 0);
  const tables = weeks.map((_, index) =>
    index === 0 ? document : tableTimes(document, (club) => shares[club]?.[index] ?? 1, idle),
  );
  let done = 0;
  const solve = (
    table: DevicePlanDocument,
    from: DevicePlanEntry,
    options: MemberWeekOptions,
  ): number[] => {
    const few = contenders(table, from.held);
    const result = solver.solve(lpText(memberWeekProblem(few, from, options)), EXACT);
    if (result.Status !== "Optimal") throw new DevicePlanRefused(result.Status, "plan");
    done += 1;
    onSolve?.(done);
    const ids = few.players.map((player) => player.id);
    return chosenIds(result, ids, "s");
  };

  const [thisWeek, ...ways] = waysOf(query);
  // This week without a chip is the plan on the page, its hit included. No later week takes one.
  const steps = new Map<string, Step>([
    [thisWeek!, { from: entry, fifteen: planned.squad, paid: planned.transfer_hit_points }],
  ]);
  for (const way of ways) {
    const end = way.lastIndexOf(NEXT);
    const before = end < 0 ? undefined : steps.get(way.slice(0, end))!;
    const from = before ? weekLater(before.from, before.fifteen, document) : entry;
    const week = way.slice(end + 1);
    const fifteen = solve(tables[Number.parseInt(week, 10)]!, from, {
      ...(week.endsWith(BOOST) ? { chip: "bboost" } : {}),
      transferCap: from.free_transfers,
    });
    steps.set(way, { from, fifteen, paid: before?.paid ?? 0 });
  }
  const held = [...steps].map(([way, { from, fifteen, paid }]): HeldFifteen => ({
    way,
    fifteen,
    paid,
    left: weekLater(from, fifteen, document).free_transfers,
  }));

  /** One fifteen for each week; weeks that are alike share theirs. */
  const perWeek = (wanted: boolean, one: (index: number) => number[]) => {
    const solved = new Map<number, number[]>();
    return (wanted ? weeks : []).map((week, index): [week: number, fifteen: number[]] => {
      const like = first[index]!;
      const fifteen = solved.get(like) ?? one(like);
      solved.set(like, fifteen);
      return [week, fifteen];
    });
  };
  const rebuild = (table: DevicePlanDocument) => solve(table, entry, { chip: "wildcard" });
  const freehit = perWeek(has("freehit"), (index) => rebuild(tables[index]!));
  const wildcard =
    alike && freehit.length > 0 && has("wildcard")
      ? freehit
      : alike
        ? perWeek(has("wildcard"), () => rebuild(document))
        : // Built for all the weeks it is kept in: each player's points over every one of them.
          (has("wildcard") ? weeks : []).map((week, from): [week: number, fifteen: number[]] => [
            week,
            rebuild(
              tableTimes(
                document,
                (club) =>
                  weeks.reduce(
                    (sum, _, index) => sum + (index < from ? 0 : (shares[club]?.[index] ?? 1)),
                    0,
                  ),
                idle,
              ),
            ),
          ]);
  // All fifteen places free to change and all of them counting. What a saved transfer is worth
  // has no place in it.
  const wildcardBoost = perWeek(has("wildcard") && has("bboost"), (index) =>
    solve(
      { ...tables[index]!, rules: { ...rules, banked_values_scaled: [] } },
      { ...entry, free_transfers: rules.squad_size },
      { chip: "bboost" },
    ),
  );
  return { free: entry.free_transfers, held, freehit, wildcard, wildcardBoost };
}

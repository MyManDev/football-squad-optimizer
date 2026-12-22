/**
 * Squads of one week asked for together are read together. Lig Röntgeni asks for every
 * member's fifteen of the week it shows, and then of the week before, each in one turn. Read
 * from a bundle each, a full table page spent about a hundred requests, each bundle six or
 * more of FPL's documents, and the zone's rate rule spread them over several windows. The asks
 * of one turn are gathered here by week and sent up to ten to a request (`fpl_week_squads_v1`);
 * each caller still gets its own entry's answer and keeps its own stop signal, and a request
 * waits in the page lane when any of its asks would.
 *
 * A Worker from before the route answers 404, and where none runs the site's shell answers:
 * those asks, and every later one of the tab, are read from each entry's bundle one by one, as
 * they were before, each in its own lane. A Worker that serves the route refuses a week that
 * has not started by its clock with a word of its own (`week_not_started`): each caller gets
 * that refusal, and the tab keeps the route.
 */

import type { BundleReason, ForwarderReadOptions, ForwarderResult, LiveReason } from "./client";
import {
  LAST_GAMEWEEK,
  MAX_SQUADS_PER_READ,
  type FplEntryBundle,
  type FplSquadRow,
  type FplWeekSquads,
} from "./documents";
import type { RequestLane } from "./requestBudget";

/** One entry's fifteen at a week's deadline, by element id, in the order FPL lists them. */
export type WeekSquad = number[];

type SquadAnswer = ForwarderResult<WeekSquad, BundleReason>;
type BundleRead = (
  entry: number,
  gameweek: number,
  options?: ForwarderReadOptions,
) => Promise<ForwarderResult<FplEntryBundle, BundleReason>>;

/** The table gameweek whose bundle holds the picks of `week`. */
export function bundleGameweek(week: number): number {
  return Math.min(week + 1, LAST_GAMEWEEK);
}

/**
 * The fifteen a bundle names for `week`: the picks frozen at that week's deadline, or the
 * member's current week when it is that week. Null where the bundle holds neither, as for a
 * member who joined later.
 */
export function squadOfWeek(bundle: FplEntryBundle, week: number): number[] | null {
  const picks = bundle.picks.find((document) => document.entry_history.event === week);
  if (picks !== undefined) return picks.picks.map((pick) => pick.element);
  const current = bundle.current_week;
  return current !== null && current.gameweek === week ? [...current.pick_order] : null;
}

/**
 * One entry's squad of a week read from its bundle, as a page read it before the squads
 * route: a bundle that holds no squad of that week answers `not_found`.
 */
export function squadFromBundle(read: BundleRead) {
  return async function weekSquad(
    entry: number,
    gameweek: number,
    options?: ForwarderReadOptions,
  ): Promise<SquadAnswer> {
    const answer = await read(entry, bundleGameweek(gameweek), options);
    if (!answer.ok) return answer;
    const squad = squadOfWeek(answer.document, gameweek);
    return squad === null
      ? { ok: false, reason: "not_found" }
      : { ok: true, document: squad, copy: answer.copy };
  };
}

export interface SquadRoutes {
  /** One entry's bundle for a table gameweek, by the single route. */
  bundle: BundleRead;
  /** The squads of one to `MAX_SQUADS_PER_READ` different entries of one week, in one request. */
  several(
    entries: readonly number[],
    gameweek: number,
    options: { signal: AbortSignal; lane: RequestLane },
  ): Promise<ForwarderResult<FplWeekSquads, LiveReason>>;
}

interface Ask {
  entry: number;
  gameweek: number;
  options: ForwarderReadOptions;
  answer: (result: SquadAnswer) => void;
}

const ABORTED: SquadAnswer = { ok: false, reason: "aborted" };

/** A row as one entry's own read would have answered. */
function answerOf(row: FplSquadRow): SquadAnswer {
  if (row.status === "ok") {
    return { ok: true, document: row.picks.picks.map((pick) => pick.element), copy: row.copy };
  }
  return {
    ok: false,
    reason: row.status === "not_found" ? "entry_not_found" : "upstream_unavailable",
  };
}

export function gatherSquads({ bundle, several }: SquadRoutes) {
  const fromBundle = squadFromBundle(bundle);
  /** What the running turn has asked for so far. */
  let asked: Ask[] = [];
  /** The Worker here does not answer for several at once, as the first such read found. */
  let oneByOne = false;

  function send(): void {
    const turn = asked;
    asked = [];
    const asks = turn.filter(({ options }) => !options.signal?.aborted);
    for (const ask of turn) if (!asks.includes(ask)) ask.answer(ABORTED);
    for (const gameweek of new Set(asks.map((ask) => ask.gameweek))) {
      const ofWeek = asks.filter((ask) => ask.gameweek === gameweek);
      const entries = [...new Set(ofWeek.map((ask) => ask.entry))];
      for (let at = 0; at < entries.length; at += MAX_SQUADS_PER_READ) {
        const part = entries.slice(at, at + MAX_SQUADS_PER_READ);
        void readTogether(
          gameweek,
          part,
          ofWeek.filter((ask) => part.includes(ask.entry)),
        );
      }
    }
  }

  function readAlone(asks: readonly Ask[]): void {
    for (const { entry, gameweek, options, answer } of asks) {
      void fromBundle(entry, gameweek, options).then(answer);
    }
  }

  async function readTogether(
    gameweek: number,
    entries: readonly number[],
    asks: readonly Ask[],
  ): Promise<void> {
    // The request runs while any caller still wants its entry, and stops with the last one.
    const stop = new AbortController();
    const wanted = new Set(asks);
    const stopped = asks.map((ask) => () => {
      ask.answer(ABORTED);
      wanted.delete(ask);
      if (wanted.size === 0) stop.abort();
    });
    asks.forEach(({ options }, index) =>
      options.signal?.addEventListener("abort", stopped[index]!, { once: true }),
    );
    const lane: RequestLane = asks.some(({ options }) => (options.lane ?? "page") === "page")
      ? "page"
      : "bulk";
    const read = await several(entries, gameweek, { signal: stop.signal, lane });
    asks.forEach(({ options }, index) =>
      options.signal?.removeEventListener("abort", stopped[index]!),
    );
    if (read.ok) {
      const rows = new Map(read.document.squads.map((row) => [row.entry, row]));
      for (const ask of wanted) ask.answer(answerOf(rows.get(ask.entry)!));
    } else if (["not_found", "not_forwarder", "unreadable"].includes(read.reason)) {
      oneByOne = true;
      readAlone([...wanted]);
    } else {
      for (const ask of wanted) ask.answer({ ok: false, reason: read.reason });
    }
  }

  return function weekSquad(
    entry: number,
    gameweek: number,
    options: ForwarderReadOptions = {},
  ): Promise<SquadAnswer> {
    if (oneByOne || options.timeoutMs !== undefined) return fromBundle(entry, gameweek, options);
    return new Promise((answer) => {
      if (asked.length === 0) queueMicrotask(send);
      asked.push({ entry, gameweek, options, answer });
    });
  };
}

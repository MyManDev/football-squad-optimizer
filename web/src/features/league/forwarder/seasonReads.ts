/**
 * Seasons asked for together are read together. A league's board, and its column of chips
 * left, ask for every member's season in one turn; with a request each, a full table page
 * spent two windows of the zone's rate rule and its board came after about twenty seconds. The
 * asks of one turn are gathered here and sent up to ten to a request (`fpl_entry_seasons_v1`),
 * and each caller still gets its own entry's answer and keeps its own stop signal. An entry
 * asked for alone, or with a deadline or a lane of its own, is read by the single route.
 *
 * A Worker from before the route answers 404, and where none runs the site's shell answers:
 * those asks, and every later one of the tab, are read one by one as they were before.
 */

import type { BundleReason, ForwarderReadOptions, ForwarderResult, LiveReason } from "./client";
import {
  MAX_SEASONS_PER_READ,
  type FplEntrySeason,
  type FplEntrySeasons,
  type FplSeasonRow,
} from "./documents";

type SeasonAnswer = ForwarderResult<FplEntrySeason, BundleReason>;

export interface SeasonRoutes {
  /** One entry's season, by the single route. */
  one(entry: number, options?: ForwarderReadOptions): Promise<SeasonAnswer>;
  /** The seasons of two to `MAX_SEASONS_PER_READ` different entries, in one request. */
  several(
    entries: readonly number[],
    signal: AbortSignal,
  ): Promise<ForwarderResult<FplEntrySeasons, LiveReason>>;
}

interface Ask {
  entry: number;
  options: ForwarderReadOptions;
  answer: (result: SeasonAnswer) => void;
}

const ABORTED: SeasonAnswer = { ok: false, reason: "aborted" };

/** A row as the single route would have answered for its entry. */
function answerOf(row: FplSeasonRow): SeasonAnswer {
  if (row.status === "ok") return { ok: true, document: row.season, copy: row.copy };
  return {
    ok: false,
    reason: row.status === "not_found" ? "entry_not_found" : "upstream_unavailable",
  };
}

export function gatherSeasons({ one, several }: SeasonRoutes) {
  /** What the running turn has asked for so far. */
  let asked: Ask[] = [];
  /** The Worker here does not answer for several at once, as the first such read found. */
  let oneByOne = false;

  function send(): void {
    const turn = asked;
    asked = [];
    const asks = turn.filter(({ options }) => !options.signal?.aborted);
    for (const ask of turn) if (!asks.includes(ask)) ask.answer(ABORTED);
    const entries = [...new Set(asks.map((ask) => ask.entry))];
    for (let at = 0; at < entries.length; at += MAX_SEASONS_PER_READ) {
      const part = entries.slice(at, at + MAX_SEASONS_PER_READ);
      void readTogether(
        part,
        asks.filter((ask) => part.includes(ask.entry)),
      );
    }
  }

  function readAlone(asks: readonly Ask[]): void {
    for (const { entry, options, answer } of asks) void one(entry, options).then(answer);
  }

  async function readTogether(entries: readonly number[], asks: readonly Ask[]): Promise<void> {
    if (entries.length === 1) return readAlone(asks);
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
    const read = await several(entries, stop.signal);
    asks.forEach(({ options }, index) =>
      options.signal?.removeEventListener("abort", stopped[index]!),
    );
    if (read.ok) {
      const rows = new Map(read.document.seasons.map((row) => [row.entry, row]));
      for (const ask of wanted) ask.answer(answerOf(rows.get(ask.entry)!));
    } else if (["not_found", "not_forwarder", "unreadable"].includes(read.reason)) {
      oneByOne = true;
      readAlone([...wanted]);
    } else {
      for (const ask of wanted) ask.answer({ ok: false, reason: read.reason });
    }
  }

  return function entrySeason(
    entry: number,
    options: ForwarderReadOptions = {},
  ): Promise<SeasonAnswer> {
    if (oneByOne || options.timeoutMs !== undefined || options.lane !== undefined) {
      return one(entry, options);
    }
    return new Promise((answer) => {
      if (asked.length === 0) queueMicrotask(send);
      asked.push({ entry, options, answer });
    });
  };
}

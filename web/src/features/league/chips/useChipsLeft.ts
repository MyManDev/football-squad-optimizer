/**
 * The chips each listed team still has, by entry id, from the team's own season as the game
 * states it: a chip is in it from the moment its deadline passes. A team whose season is
 * still being read is absent, and one whose season cannot be read is null.
 */

import { useQueries } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";

import { chipsLeft, type ChipName } from "../chipShape";
import { entrySeasonQuery } from "../forwarded/reads";
import type { ForwarderResult } from "../forwarder/client";
import type { FplEntrySeason } from "../forwarder/documents";
import { LEAGUE_READ } from "../queries";

/**
 * How long until a season is asked for again whose answer was a copy from before the deadline:
 * the game is often closed for a while after one, and the forwarder then gives what it kept.
 */
export const OLD_COPY_AGAIN_MS = 5 * 60_000;

export type ChipsLeft = ReadonlyMap<number, readonly ChipName[] | null>;

export function useChipsLeft(
  entries: readonly number[],
  season: string,
  gameweek: number,
  /** The last deadline that has passed: a season read before it lacks the chips played at it. */
  deadline: string | null,
): ChipsLeft {
  const old = (answer: ForwarderResult<FplEntrySeason> | undefined) =>
    deadline !== null &&
    answer?.ok === true &&
    Date.parse(answer.document.source_time) < Date.parse(deadline);
  const reads = useQueries({
    queries: entries.map((entry) => ({
      ...entrySeasonQuery(season, entry),
      ...LEAGUE_READ,
      refetchInterval: ({ state }: { state: { data?: Parameters<typeof old>[0] } }) =>
        old(state.data) ? OLD_COPY_AGAIN_MS : (false as const),
    })),
    combine: (results) => ({
      data: results.map((read) => read.data),
      failed: results.map((read) => read.isError),
      readAt: results.map((read) => Math.max(read.dataUpdatedAt, read.errorUpdatedAt)),
      refetch: results.map((read) => read.refetch),
    }),
  });
  const { readAt, refetch } = reads;
  useEffect(() => {
    if (deadline === null) return;
    readAt.forEach((at, index) => {
      if (at > 0 && at < Date.parse(deadline)) void refetch[index]!({ cancelRefetch: false });
    });
  }, [deadline, readAt, refetch]);
  return useMemo(
    () =>
      new Map(
        entries.flatMap((entry, index) => {
          const read = reads.data[index];
          if (read === undefined) return reads.failed[index] ? [[entry, null] as const] : [];
          return [
            [entry, read.ok ? chipsLeft(season, gameweek, read.document.chips) : null] as const,
          ];
        }),
      ),
    [entries, reads, season, gameweek],
  );
}

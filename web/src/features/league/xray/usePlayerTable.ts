/**
 * The capture's player table as the pages that print it read it: every player's expected
 * points and price for the table's own gameweek, one table for Lig Röntgeni and Oyuncular, so
 * a player reads the same on both. While that gameweek's deadline is ahead, FPL's newest
 * status and price are laid over it (`livePlayers/liveTable.ts`), as they are before a member's plan is
 * solved. From the deadline on the table stands as it was published: FPL's word is about the
 * gameweek after by then.
 */

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { useMinuteClock } from "../../../lib/useMinuteClock";
import { weekState } from "../../../lib/weekState";
import { useFixtures } from "../../fixtures/useFixtures";
import type { DevicePlanDocument, DevicePlanEntry } from "../types/devicePlan";
import type { DevicePlanTableRef } from "../directory";
import type { FplPlayer } from "../forwarder/documents";
import { useCaptureTable } from "../forwarded/useForwardedReads";
import { leagueKeys } from "../queries";
import { newerThanCapture } from "../livePlayers/capture";
import type { Read } from "../livePlayers/livePlayers";
import { withLivePlayers } from "../livePlayers/liveTable";
import { useLivePlayers } from "../livePlayers/useLivePlayers";

export interface PlayerTableDependencies {
  /** The clock; the page's own unless a test injects one. */
  now?: () => number;
  /** The read of FPL's newest word on the players; the site's own unless a test injects one. */
  players?: Read;
}

export interface PlayerTable {
  /** The table; null until it is read, and where the capture has none that can be read. */
  document: DevicePlanDocument | null;
  /** FPL's newest row of each player by code; null once the deadline passed, and until read. */
  newest: ReadonlyMap<number, FplPlayer> | null;
  /** Whether the deadline of the table's gameweek has passed. */
  closed: boolean;
  /**
   * The gameweek a club's coming matches start from: the table's own while its deadline is
   * ahead, then the one being played until its matches are over.
   */
  matchesFrom: number | null;
  /** Whether the table is on its way. */
  pending: boolean;
  /**
   * Reads the table again, and the directory that names it: each publication takes the last
   * capture's table away, so a tab kept open over one asks for a table that is gone.
   */
  retry: () => void;
}

/** No member: the table is read for its players alone. */
const NO_ENTRY: DevicePlanEntry = {
  held: [],
  bank_tenths: 0,
  free_transfers: 0,
  sell_tenths: {},
};

export function usePlayerTable(
  reference: DevicePlanTableRef | null,
  { now: clock = Date.now, players: read }: PlayerTableDependencies = {},
  /** Whether the page prints the table's figures; one that does not asks FPL nothing. */
  printed = true,
): PlayerTable {
  const client = useQueryClient();
  const capture = useCaptureTable(reference);
  const fixtures = useFixtures();
  const published = capture.data?.payload ?? null;

  const calendar = fixtures.data ?? null;
  const gameweek = published?.gameweek ?? null;
  const deadline = calendar?.gameweeks.find((week) => week.gameweek === gameweek)?.deadline_utc;
  const now = useMinuteClock(clock, deadline === undefined ? null : Date.parse(deadline));
  const state = weekState({ treeGameweek: gameweek, events: [], fixtures: calendar, now });
  const closed = state.planClosed === true;

  // Asked for once the table and the calendar have answered: a page opened after the deadline
  // asks nothing.
  const ahead = published !== null && !fixtures.isPending && !closed;
  const live = useLivePlayers(read, printed && ahead);
  const word = closed ? null : newerThanCapture(live, published?.source_snapshot_id);
  const newest = useMemo(
    () => (word === null ? null : new Map(word.players.map((player) => [player.code, player]))),
    [word],
  );
  const document = useMemo(() => {
    if (published === null || word === null) return published;
    try {
      return withLivePlayers(published, NO_ENTRY, word).document;
    } catch {
      // As before a solve: a word the table cannot take leaves the published table.
      return published;
    }
  }, [published, word]);

  return {
    document,
    newest,
    closed,
    matchesFrom: state.weeks.memberRail,
    pending: reference !== null && capture.isPending,
    retry: () => {
      void client.refetchQueries({ queryKey: leagueKeys.directory() });
      void capture.refetch();
    },
  };
}

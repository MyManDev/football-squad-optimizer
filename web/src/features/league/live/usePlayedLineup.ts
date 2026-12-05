/**
 * The picks one team plays in a week whose deadline has passed, read once: the forwarder's
 * bundle names the picks, the capture's table names each pick's player and expected points.
 *
 * The published entry document is read before the deadline, so it holds the squad from
 * before the member's last transfers, armband and chip. A page that sets two teams side by
 * side after the deadline reads each team's played picks through this hook; the member's own
 * page reads its own through `useMemberLiveScore`, which also follows the matches.
 */

import { QueryClientContext } from "@tanstack/react-query";
import { useContext, useEffect, useRef, useState } from "react";

import { forwarder as siteForwarder } from "../forwarder/client";
import type { EntrySquad } from "../types";
import { useLeague } from "../useLeague";
import { sharedTable } from "./liveSources";
import { memberLineup, type PlayedLineup } from "./memberLineup";
import type { MemberLiveDependencies } from "./useMemberLiveScore";

export interface PlayedLineupRead {
  /** The played picks, or null while they are read and whenever there are none to show. */
  lineup: PlayedLineup | null;
  /** Whether the read is still on its way. */
  pending: boolean;
}

interface State {
  identity: string | null;
  lineup: PlayedLineup | null;
  answered: boolean;
}

/**
 * `squad` is the team's published entry document: its entry, its gameweek (the week the
 * bundle is asked for) and its capture (whose table names the element ids). Nothing is read
 * while `enabled` is false or the document is absent. A bundle that names another week than
 * the document's, or a pick the table does not hold, gives no lineup.
 */
export function usePlayedLineup(
  squad: EntrySquad | null,
  enabled: boolean,
  dependencies: MemberLiveDependencies = {},
): PlayedLineupRead {
  const { tree } = useLeague();
  const client = useContext(QueryClientContext);
  const capture = squad?.source_snapshot_id ?? null;
  const identity =
    squad === null || !enabled
      ? null
      : JSON.stringify([squad.entry.entry_id, squad.season, squad.gameweek, capture]);
  const latest = {
    entryId: squad?.entry.entry_id ?? null,
    gameweek: squad?.gameweek ?? null,
    forwarder: dependencies.forwarder ?? siteForwarder,
    loadTable:
      dependencies.loadTable ??
      (client === undefined
        ? (signal: AbortSignal) => tree.devicePlan(capture, { signal })
        : sharedTable(client, tree.league, capture, (signal) =>
            tree.devicePlan(capture, { signal }),
          )),
  };
  const sources = useRef(latest);
  useEffect(() => {
    sources.current = latest;
  });
  const [state, setState] = useState<State>({ identity, lineup: null, answered: false });
  if (state.identity !== identity) setState({ identity, lineup: null, answered: false });

  useEffect(() => {
    if (identity === null) return;
    const { entryId, gameweek, forwarder, loadTable } = sources.current;
    if (entryId === null || gameweek === null) return;
    const read = new AbortController();
    const played = async (): Promise<PlayedLineup | null> => {
      const bundle = await forwarder.entryBundle(entryId, gameweek, { signal: read.signal });
      if (!bundle.ok || bundle.document.current_week === null) return null;
      const member = bundle.document.current_week;
      if (member.gameweek !== gameweek) return null;
      const table = await loadTable(read.signal).then(
        (envelope) => envelope.payload,
        () => null,
      );
      return table === null ? null : memberLineup(member, table);
    };
    played()
      .catch(() => null)
      .then((lineup) => {
        if (read.signal.aborted) return;
        setState((current) =>
          current.identity === identity ? { identity, lineup, answered: true } : current,
        );
      });
    return () => read.abort();
  }, [identity]);

  const own = state.identity === identity;
  return {
    lineup: own ? state.lineup : null,
    pending: identity !== null && !(own && state.answered),
  };
}

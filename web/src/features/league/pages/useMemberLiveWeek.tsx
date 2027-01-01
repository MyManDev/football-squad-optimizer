import { QueryClientContext } from "@tanstack/react-query";
import { useContext, useMemo, useState } from "react";
import type { FixturesPayload } from "../../fixtures/types";
import { GoalMomentLayer } from "../../liveScore/GoalMoment";
import {
  FOLLOW_INTERVAL_MS,
  SLOW_FOLLOW_MS,
  type LiveWindowFilter,
} from "../../liveScore/liveWindow";
import { forwarder as siteForwarder } from "../forwarder/client";
import { useLiveCardPlace } from "../live/liveCardPlace";
import { cachedBundle } from "../live/liveSources";
import { squadWithPlayedWeek } from "../forwarded/memberLineup";
import { useBoardHold, useBoardMoments, useSettledRead } from "../live/useBoardMoments";
import { useGoalReplay } from "../live/useGoalReplay";
import { useLiveWindow } from "../live/useLiveWindow";
import { useMemberLiveScore, type MemberLiveDependencies } from "../live/useMemberLiveScore";
import type { EntrySquad, Scoreboard } from "../types";
import type { MemberCopy } from "./LeagueMemberView";

/**
 * The member's live week on their page: the window that follows their matches while one is
 * played, the live score, the GOL moments (or their replay from `?replay=1`) and the squad
 * drawn from what was played. One layer for the page and its tools, which share this mounted
 * page, so a moment already played never plays again on the way back.
 */
export function useMemberLiveWeek({
  searchParams,
  liveDependencies,
  scoreboard,
  view,
  fixtures,
  closed,
  copy,
  leagueId,
  tool,
  now,
  initialNow,
}: {
  searchParams: URLSearchParams;
  liveDependencies: MemberLiveDependencies | undefined;
  scoreboard: Scoreboard | null;
  view: EntrySquad;
  fixtures: FixturesPayload | null;
  closed: boolean;
  copy: MemberCopy;
  leagueId: number;
  tool: string | undefined;
  now: number | undefined;
  initialNow: number;
}) {
  // While one of the live week's matches is played the page follows it, whichever week it
  // shows: a goal by the member's players plays its moment on an open week's page too.
  // What the member's latest live read said (their clubs, the matches still unfinished), kept
  // while no read is made, so the window follows only their matches (the owner's decision 3).
  const [matchFilter, setMatchFilter] = useState<LiveWindowFilter>({});
  // The GOL replay opens from the address alone (`?replay=1`): it plays the member's live week's
  // goals, assists and automatic substitutions one by one, so the board can be seen when no
  // match is on.
  const replaying = searchParams.get("replay") === "1";
  // The member's bundle is read through the app's cache, under the forwarded gate's key, so
  // the phone bar's LIVE pill and LIVE itself read it no second time.
  const queryClient = useContext(QueryClientContext);
  const liveReads = useMemo<MemberLiveDependencies | undefined>(
    () =>
      liveDependencies ??
      (queryClient === undefined
        ? undefined
        : {
            forwarder: { ...siteForwarder, entryBundle: cachedBundle(siteForwarder, queryClient) },
          }),
    [liveDependencies, queryClient],
  );
  const liveEvents =
    scoreboard?.season === view.season && scoreboard.league_id === view.league_id
      ? scoreboard.gameweeks
      : [];
  const liveMatch = useLiveWindow(
    fixtures?.season === view.season ? fixtures : null,
    matchFilter,
    liveEvents,
  );
  const matchOn = closed && liveMatch.open;
  // A closed week's heading: the live mark while a match is on, the week's own name otherwise.
  const closedHeading = !closed
    ? undefined
    : matchOn
      ? copy.liveWeek
      : copy.weekLabel(view.gameweek);
  const liveWeek = useMemberLiveScore(
    view,
    fixtures,
    liveReads,
    (closed || liveMatch.open || liveMatch.slow) && view.league_id === leagueId && !tool,
    // The replay stands in for the page's own reads: nothing follows while it plays. A match
    // that may still be played (stalled) is read now and then until its limit.
    replaying || !(liveMatch.open || liveMatch.slow) ? null : liveMatch.gameweek,
    liveMatch.open ? FOLLOW_INTERVAL_MS : SLOW_FOLLOW_MS,
  );
  if (liveWeek.matches !== null && liveWeek.matches !== matchFilter) {
    setMatchFilter(liveWeek.matches);
  }
  // One GOL layer for the page and its tools, which share this mounted page: it stays as the
  // member moves between them, so a moment already played never plays again on the way back.
  const replay = useGoalReplay(view, fixtures, liveReads, replaying && view.league_id === leagueId);
  const board = useBoardMoments(liveWeek, view.entry.entry_id);
  // The live score holds the points of the board's queued moments until each one's run lands;
  // the replay brings no real points, so it holds nothing.
  const hold = useBoardHold(replaying ? null : board);
  const goalBatch = replaying
    ? replay === null
      ? null
      : { id: `replay:${replay.id}`, items: replay.items }
    : board === null
      ? null
      : { id: `live:${board.id}`, items: board.items };
  const goalMoments = (
    <GoalMomentLayer
      batch={goalBatch}
      source={replaying ? "replay" : "live"}
      scoring={!replaying}
      onLanded={hold.landed}
    />
  );
  // While the board plays, the page draws the read from before its first moment: the card and
  // the pitch take the newest one together once its last moment has landed.
  const drawnLive = useSettledRead(liveWeek.shown, hold.waiting, String(view.entry.entry_id));
  // Whether the live week's card is to be expected, by what the page holds before its first
  // read: the card's place is kept only then (liveCardPlace.ts).
  const livePlace = useLiveCardPlace(view, fixtures, now ?? initialNow);
  // One squad object for each read the page draws, so what is drawn from it is not taken for
  // new on the page's next render.
  // A bundle that still names the week before (the game has not moved on yet) is not this
  // week's squad, so it is not drawn as one.
  const playedLineup =
    drawnLive?.lineup != null && drawnLive.lineup.gameweek >= view.gameweek
      ? drawnLive.lineup
      : null;
  const displayedSquad = useMemo(
    () => (closed ? squadWithPlayedWeek(view, playedLineup) : view),
    [closed, view, playedLineup],
  );
  return {
    liveReads,
    displayedSquad,
    drawnLive,
    goalMoments,
    closedHeading,
    liveWeek,
    hold,
    livePlace,
    matchOn,
  };
}

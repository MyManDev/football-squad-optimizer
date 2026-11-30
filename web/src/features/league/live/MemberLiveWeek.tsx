import { useState } from "react";

import type { FixturesPayload } from "../../fixtures/types";
import { MemberLiveScoreCard, MemberLiveScoreHold } from "../../liveScore/MemberLiveScoreCard";
import type { EntrySquad } from "../types";
import { useLiveCardPlace, type LiveCardPlace } from "./liveCardPlace";
import {
  useMemberLiveScore,
  type MemberLive,
  type MemberLiveDependencies,
} from "./useMemberLiveScore";

/**
 * The member's live week on their page (#1008): the card of #1204, with its refresh, once a
 * week is read and scored; while the first read is on its way, the card's place, kept by quiet
 * blocks where what the page holds says a card is coming (liveCardPlace); nothing otherwise,
 * nor when there is none.
 */
export function MemberLiveWeek({
  squad,
  fixtures,
  dependencies,
}: {
  squad: EntrySquad;
  fixtures: FixturesPayload;
  dependencies?: MemberLiveDependencies;
}) {
  const live = useMemberLiveScore(squad, fixtures, dependencies);
  const [openedAt] = useState(Date.now);
  const place = useLiveCardPlace(squad, fixtures, openedAt);
  return <MemberLiveWeekView squad={squad} live={live} place={place} />;
}

/** The card and pitch can share one read and one refresh. */
export function MemberLiveWeekView({
  squad,
  live,
  brought = 0,
  place,
}: {
  squad: EntrySquad;
  /** The live week as the page draws it: while the GOL board plays, the read before. */
  live: MemberLive;
  /** What the GOL board's moments that have landed brought to that read's score. */
  brought?: number;
  /** The card's place by what the page holds now (liveCardPlace). */
  place: LiveCardPlace;
}) {
  // The place is decided once for the squad's week, as its first read begins: a bundle that
  // read brings into the cache never makes room for a card after the page is drawn.
  const identity = `${squad.entry.entry_id}:${squad.season}:${squad.gameweek}:${squad.source_snapshot_id}`;
  const [kept, setKept] = useState({ identity, place });
  if (kept.identity !== identity) setKept({ identity, place });
  const { shown, firstReading, refreshing, refresh } = live;
  // While the first read is on its way the card's place is kept where a card is expected, so
  // it does not push the page down when it arrives; a read that brings no week leaves nothing.
  if (shown === null) {
    return firstReading && kept.place.expected ? (
      <MemberLiveScoreHold players={kept.place.players} />
    ) : null;
  }
  return (
    <MemberLiveScoreCard
      key={`${squad.entry.entry_id}:${squad.season}:${shown.gameweek}`}
      entryId={squad.entry.entry_id}
      brought={brought}
      gameweek={shown.gameweek}
      score={shown.score}
      forecast={shown.forecast}
      names={shown.names}
      onRefresh={refresh}
      refreshing={refreshing}
      activity={shown.activity}
      matchesOver={shown.matchesOver}
      pointsFinal={shown.pointsFinal}
    />
  );
}

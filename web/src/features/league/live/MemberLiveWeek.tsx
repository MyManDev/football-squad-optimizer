import type { FixturesPayload } from "../../fixtures/types";
import { MemberLiveScoreCard, MemberLiveScoreHold } from "../../liveScore/MemberLiveScoreCard";
import type { EntrySquad } from "../types";
import {
  useMemberLiveScore,
  type MemberLive,
  type MemberLiveDependencies,
} from "./useMemberLiveScore";

/**
 * The member's live week on their page (#1008): the card of #1204, with its refresh, once a
 * week is read and scored; the card's place, kept by quiet blocks, while the first read is on
 * its way; nothing when there is none.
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
  return <MemberLiveWeekView squad={squad} live={live} />;
}

/** The card and pitch can share one read and one refresh. */
export function MemberLiveWeekView({
  squad,
  live,
  brought = 0,
}: {
  squad: EntrySquad;
  /** The live week as the page draws it: while the GOL board plays, the read before. */
  live: MemberLive;
  /** What the GOL board's moments that have landed brought to that read's score. */
  brought?: number;
}) {
  const { shown, firstReading, refreshing, refresh } = live;
  // While the first read is on its way the card's place is kept, so it does not push the
  // page down when it arrives; a read that brings no week leaves nothing.
  if (shown === null) return firstReading ? <MemberLiveScoreHold /> : null;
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
    />
  );
}

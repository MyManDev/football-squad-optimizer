/**
 * LIVE's league side: every member's week so far, scored from the read the member's own side
 * shows, as a race (`liveView/LeagueRace`). The members are the ones the page holds, their
 * picks and seasons are read when the side is first opened (`useLeagueWeeks`), and each
 * newer live read scores them all again with no read of its own. Yenile reads the live week
 * and the picks again.
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import { useLanguage } from "../../../i18n/context";
import type { FixturesPayload } from "../../fixtures/types";
import type { DevicePlanDocument } from "../device/types";
import type { EntryView } from "../types";
import { liveBoard, type LiveBoard } from "./liveBoard";
import { wholePoints } from "./liveFormat";
import { leagueRace, type RaceMember } from "./leagueRace";
import type { LiveLight } from "./liveLight";
import type { LiveReading } from "./liveSources";
import { LeagueRaceView } from "./liveView/LeagueRace";
import styles from "./liveView/LeagueRace.module.css";
import { Freshness } from "./liveView/ScoreCard";
import { useLeagueWeeks, type LeagueWeekForwarder } from "./useLeagueWeeks";

export type LiveSide = "mine" | "league";

/** The two sides of LIVE in a league: the member's own week, and the league's. */
export function LiveSides({
  side,
  onSelect,
}: {
  side: LiveSide;
  onSelect: (side: LiveSide) => void;
}) {
  const { messages } = useLanguage();
  const copy = messages.live;
  // Two pressed buttons, not tabs: each is reached and pressed as any button is.
  const tab = (name: LiveSide, label: string) => (
    <button
      type="button"
      className={styles.tab}
      aria-pressed={side === name}
      onClick={() => onSelect(name)}
      data-live-side={name}
    >
      {label}
    </button>
  );
  return (
    <div className={styles.tabs} role="group" aria-label={copy.title} data-live-sides="">
      {tab("mine", copy.mySquad)}
      {tab("league", copy.league)}
    </div>
  );
}

export function LiveLeague({
  forwarder,
  members,
  membersPending,
  season,
  gameweek,
  reading,
  table,
  fixtures,
  board,
  viewerEntry,
  own,
  unnamed,
  refreshing,
  refresh,
  classic,
  holding,
  pageLoading,
  light,
  windowOpen,
}: {
  forwarder: LeagueWeekForwarder;
  /** The members the page holds. */
  members: readonly EntryView[];
  /** The members are still being read: nothing is said of the league until they are. */
  membersPending: boolean;
  season: string;
  /** The live week, or null until the page knows it. */
  gameweek: number | null;
  reading: LiveReading | null;
  table: DevicePlanDocument | null;
  fixtures: FixturesPayload | null;
  /** The page's own member's board, for the week's matches and when it was read. */
  board: LiveBoard | null;
  viewerEntry: number;
  own: boolean;
  unnamed: string;
  refreshing: boolean;
  refresh: () => void;
  /** A classic league: its table is by total points, so a week can move a member in it. */
  classic: boolean;
  /** The GOL board is bringing a read's moments: the race stays on the read before. */
  holding: boolean;
  /** The page's own reads are still on their way. */
  pageLoading: boolean;
  light: LiveLight;
  /** The follow window of the member's matches is open. */
  windowOpen: boolean;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const humans = useMemo(
    () => members.filter((member) => member.member_kind === "human"),
    [members],
  );
  const entries = useMemo(() => humans.map((member) => member.entry_id!), [humans]);
  const league = useLeagueWeeks(forwarder, entries, season, gameweek, true);
  // While the GOL board plays a read's moments the race stays on the read before, as the
  // member's own side does, so no lane states points the board has not yet brought.
  const [settled, setSettled] = useState(reading);
  if (!holding && reading !== settled) setSettled(reading);
  const drawn = holding && settled !== null ? settled : reading;
  const scoredRace = useMemo(() => {
    const reading = drawn;
    if (reading === null || table === null || fixtures === null) return null;
    const scored: RaceMember[] = [];
    for (const member of humans) {
      const held = league.weeks.get(member.entry_id!);
      if (held === undefined || held.week.gameweek !== reading.week.gameweek) continue;
      const memberBoard = liveBoard({
        live: reading.week,
        activity: reading.activity,
        matches: reading.matches,
        member: held.week,
        table,
        fixtures,
      });
      if (memberBoard === null) continue;
      scored.push({
        entryId: member.entry_id!,
        name: member.team_name ?? member.manager_name ?? unnamed,
        board: memberBoard,
        totalBefore: held.totalBefore,
      });
    }
    return leagueRace(scored);
  }, [drawn, table, fixtures, humans, league.weeks, unnamed]);
  // The race is drawn once every member's reads have answered: a race of the first ten to
  // land would number them, and state their mean, as if they were the league.
  const race = league.pending ? null : scoredRace;
  // The heading's light, as the member's own side sets it: one of their matches is on.
  const playing = windowOpen && board !== null && board.rows.some((row) => row.phase === "playing");
  useEffect(
    () => light.set({ entryId: viewerEntry, playing, breath: null }),
    [light, viewerEntry, playing],
  );
  useEffect(() => () => light.set(null), [light]);
  const readPicks = league.refresh;
  const onRefresh = useCallback(() => {
    refresh();
    readPicks();
  }, [refresh, readPicks]);
  const waiting = race === null && (membersPending || league.pending || pageLoading);
  return (
    <div className={styles.league} data-live-league>
      {race !== null && board !== null ? (
        <dl className={styles.facts}>
          <div className={styles.fact}>
            <dt>{copy.matches}</dt>
            <dd>
              {wholePoints(board.matchesOver, locale)}/{wholePoints(board.matchesTotal, locale)}
            </dd>
          </div>
          <div className={styles.fact}>
            <dt>{copy.leagueMean}</dt>
            <dd>{wholePoints(race.mean, locale)}</dd>
          </div>
        </dl>
      ) : null}
      {board !== null ? (
        <Freshness board={board} refreshing={refreshing} onRefresh={onRefresh} />
      ) : null}
      {race !== null ? (
        <LeagueRaceView race={race} viewerEntry={viewerEntry} own={own} moves={classic} />
      ) : (
        <p className={styles.state} role="status">
          {waiting ? messages.common.loading : messages.leagueMembers.toolEmpty}
        </p>
      )}
    </div>
  );
}

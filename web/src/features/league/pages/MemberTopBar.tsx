import { useState } from "react";
import { Link } from "react-router";

import { useLanguage } from "../../../i18n/context";
import { deadlineLong, deadlineShort } from "../../../lib/format";
import { liveAddress } from "../../../lib/leagueAddresses";
import type { FixturesPayload } from "../../fixtures/types";
import { livePhase } from "../../liveScore/liveWindow";
import type { FplSeasonWeek } from "../forwarder/documents";
import { minutesLeft } from "../advice/deadline";
import type { EntrySquad, EntryView, LeagueViewEnvelope, Scoreboard } from "../types";
import { useLeagueId } from "../useLeague";
import { scoreBugCells, weekFigureLabel, type ScoreCell } from "./scoreBug";
import { memberTopBar, type TopBarWeek } from "./memberWeekPolicy";
import type { TableNow } from "./tableNow";
import styles from "./LeagueMemberPage.module.css";

/**
 * The member page's top bar: the team as the page's one heading, the gameweek in broadcast
 * capitals with its deadline, and the score bug.
 *
 * Every cell of the score bug is a published number or arithmetic the league table already
 * does: the rank among the league's members, the season total, the scored week net of the
 * hits taken (as the member list nets it; with the hit unknown there is no number), the bank
 * and the free transfers. A cell whose number is absent is left out, never shown as 0. The
 * scored week is called last week only while it is the week before the one the bar names;
 * otherwise the cell names it by its own week. While the week is being played and the game's
 * table has been read (`tableNow`), the rank, the total and the week so far are the table's;
 * before the deadline a forwarded league's member takes the last week from the league's board.
 *
 * The bar names the published week. Between the last match and publication it labels
 * the next week's deadline separately and continues counting down to it.
 *
 * LIVE opens this member's live week, whoever's page it is: the visitor's own, a rival's, a
 * forwarded league's member or a team on its own. It is there only on match days (the
 * owner's choice of 2026-12-18): while the live week is being played, from its first kickoff
 * until its last match's window ends, as the sidebar lists LIVE. It follows the score bug and
 * shares its line, so it never takes room from the team's name.
 */
export function MemberTopBar({
  squad,
  members,
  fixtures,
  scoreboard = null,
  tableNow = null,
  playedFunds,
  deadlinePassed,
  now,
}: {
  squad: LeagueViewEnvelope<EntrySquad>;
  members: EntryView[];
  /**
   * The game's table laid over the published rows while the week is being played, or a
   * forwarded league's rows with the last week from its board before the deadline.
   */
  tableNow?: TableNow | null;
  playedFunds?: Pick<FplSeasonWeek, "bank" | "value">;
  fixtures: FixturesPayload | null;
  /** The league's published scoreboard, which LIVE reads the played weeks from as well. */
  scoreboard?: Scoreboard | null;
  deadlinePassed: string | null;
  now?: number;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const view = squad.payload;
  const tabled =
    tableNow?.members.find((member) => member.entry_id === view.entry.entry_id) ?? null;
  const entry = tabled ?? view.entry;
  const scored = tabled !== null && tableNow ? tableNow.scored_gameweek : view.scored_gameweek;
  const { state, week } = memberTopBar(view, fixtures, scoreboard, deadlinePassed, now);
  const humans = members.filter((member) => member.member_kind === "human").length;
  // The bank and the free transfers are what the member had for this deadline. Once it has
  // passed the bank and team value come from the played week in the game's season document.
  const cells = scoreBugCells(
    entry,
    humans,
    deadlinePassed !== null || state.weeks.resources === null ? null : view,
    locale,
    copy,
    weekFigureLabel(scored, week.gameweek, {
      lastWeek: copy.lastWeekLabel,
      gameweekShort: messages.common.gameweekShort,
    }),
    playedFunds,
  );
  const leagueId = useLeagueId();
  const [mounted] = useState(Date.now);
  const liveWeek = livePhase(fixtures, now ?? mounted, scoreboard?.gameweeks).on;
  return (
    <header
      className={styles.topBar}
      data-zone="topbar"
      data-closed={deadlinePassed !== null ? "" : undefined}
    >
      <h1 className={styles.teamName}>{entry.team_name ?? copy.unknownTeam}</h1>
      <TopWeek {...week} now={now} />
      <ScoreBug cells={cells} />
      {liveWeek ? (
        <Link
          to={liveAddress(leagueId, view.entry.entry_id)}
          className={styles.liveLink}
          data-live-link
        >
          <span className={styles.liveLinkDot} aria-hidden="true" />
          {messages.shell.live}
        </Link>
      ) : null}
    </header>
  );
}

type CountdownUnits = ReturnType<typeof useLanguage>["messages"]["leagueMembers"]["countdownUnits"];

/** Minutes left in their largest unit and the next, dropped at zero: "2 gün 14 sa", "3 sa". */
function timeLeft(minutes: number, units: CountdownUnits): string {
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  const pair = (big: number, bigUnit: string, small: number, smallUnit: string) =>
    small > 0 ? `${big} ${bigUnit} ${small} ${smallUnit}` : `${big} ${bigUnit}`;
  if (days > 0) return pair(days, units.day, hours, units.hour);
  if (hours > 0) return pair(hours, units.hour, rest, units.minute);
  return minutes > 0 ? `${minutes} ${units.minute}` : units.underMinute;
}

/**
 * The gameweek in broadcast capitals and its deadline, long on wide screens and short on a
 * phone; with no stated deadline, the week alone. Given the page's clock, an open deadline
 * also shows the time left, rounded down to the minute: it changes once a minute, so it is
 * not a live region (a reader hears it where they reach it, not every minute), and in the
 * last hour it takes the warning tone. It takes the label's line, so the week is no wider
 * and the bar keeps its lines (the label stays for a screen reader); on a phone it stands
 * in for the date as well.
 */
export function TopWeek({
  gameweek,
  deadline,
  deadlineGameweek,
  passed,
  now,
}: TopBarWeek & { now?: number }) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const left = deadline && !passed && now !== undefined ? minutesLeft(deadline, now) : null;
  return (
    <div className={styles.topWeek}>
      <p className={styles.weekLabel}>{copy.weekLabel(gameweek)}</p>
      {deadline ? (
        <p className={styles.deadline}>
          <span
            className={
              left !== null && deadlineGameweek === undefined
                ? "visually-hidden"
                : styles.deadlineLabel
            }
          >
            {deadlineGameweek !== undefined
              ? copy.deadlineForWeek(deadlineGameweek, passed)
              : passed
                ? copy.deadlinePassedLabel
                : copy.deadlineLabel}
          </span>{" "}
          {left !== null ? (
            <time
              className={styles.countdown}
              dateTime={deadline}
              data-urgent={left < 60 ? "" : undefined}
              data-testid="deadline-countdown"
            >
              {copy.deadlineLeft(timeLeft(left, copy.countdownUnits))}
            </time>
          ) : null}
          <span className={styles.deadlineLong}>{deadlineLong(deadline, locale)}</span>
          <span className={styles.deadlineShort}>{deadlineShort(deadline, locale)}</span>
        </p>
      ) : null}
    </div>
  );
}

/** The score bug itself: label over figure, the labels in broadcast capitals. */
export function ScoreBug({ cells }: { cells: ScoreCell[] }) {
  return cells.length > 0 ? (
    <dl className={styles.scoreBug}>
      {cells.map((cell) => (
        <div key={cell.key} className={styles.scoreCell}>
          <dt>{cell.label}</dt>
          <dd>{cell.value}</dd>
        </div>
      ))}
    </dl>
  ) : null;
}

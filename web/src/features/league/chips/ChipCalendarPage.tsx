/**
 * The member's chip calendar page: the chips left with a week for each, and the chips already
 * played. The calendar is worked out on the member's own device as the page opens, beside the
 * plain plan, so a plan computed on the decision page has already brought it along.
 */

import { useEffect, useMemo } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import type { FixturesPayload } from "../../fixtures/types";
import { chipsLeft, heldChips } from "../chipShape";
import { calendarQuery, memberChipCalendar } from "../device/chipCalendar/member";
import { countingProgress, progressShare } from "../device/progress";
import type { DevicePlan } from "../device/useDevicePlan";
import type { DevicePlanTableRef } from "../directory";
import type { EntrySquad } from "../types";
import { ChipCalendarBoard } from "./ChipCalendarBoard";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { playedChips } from "./chipPoints";
import { PlayedChips } from "./PlayedChips";
import { useReminderChip } from "./useReminderChip";
import styles from "./ChipCalendar.module.css";

export function ChipCalendarPage({
  squad,
  device,
  table,
  fixtures,
  closed,
}: {
  squad: EntrySquad;
  /** The device's plain plan run, which brings the calendar with it. */
  device: DevicePlan;
  /** The capture's own table, for what the played chips brought. */
  table: DevicePlanTableRef | undefined;
  fixtures: FixturesPayload | null | undefined;
  /** The week's deadline has passed: its chips can no longer be changed. */
  closed: boolean;
}) {
  const { language, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const held = heldChips(squad.chips, squad.gameweek);
  const wanted = !closed && device.available && calendarQuery(squad, fixtures) !== null;
  const { state, run } = device;
  const start = wanted && state.phase === "idle";
  useEffect(() => {
    if (start) run();
  }, [start, run]);
  const solved = state.phase === "done" ? state.calendar : null;
  const calendar = useMemo(
    () => (solved ? memberChipCalendar(solved, fixtures) : null),
    [solved, fixtures],
  );
  useReminderChip(squad.entry.entry_id, calendar);
  const progress = countingProgress(state);
  // The chips alone, while there is no week to give them: the ones the half still holds, for
  // the next week once this one's deadline has passed.
  const left =
    chipsLeft(
      squad.season,
      squad.gameweek + (closed ? 1 : 0),
      playedChips(squad).map(({ name, gameweek }) => ({ name, event: gameweek })),
    ) ??
    held?.map(({ name }) => name) ??
    [];
  const unplaced =
    left.length === 0 ? null : (
      <section className={styles.played} aria-labelledby="chips-left-title">
        <h3 className={styles.playedTitle} id="chips-left-title">
          {copy.left}
        </h3>
        <ul className={styles.playedList}>
          {left.map((name) => (
            <li className={styles.playedChip} key={name} data-chip={name}>
              <b lang="en">{messages.leagueMembers.chipNames[name] ?? name}</b>
            </li>
          ))}
        </ul>
      </section>
    );
  const returns = calendarQuery({ ...squad, gameweek: squad.gameweek + 1 }, fixtures) !== null;

  return (
    <div className={styles.page}>
      <h2 className={styles.title} id="chip-calendar-title">
        {copy.title}
      </h2>
      {held === null ? (
        <EmptyState title={messages.leagueMembers.toolEmpty} />
      ) : closed ? (
        <>
          {unplaced}
          {returns ? <p className={styles.note}>{copy.closed(squad.gameweek + 1)}</p> : null}
        </>
      ) : calendar !== null ? (
        // A new solve starts from its own suggestion, not from a week picked on the last one.
        <ChipCalendarBoard key={calendar.inputs.weeks.join()} calendar={calendar} />
      ) : start || progress !== null ? (
        <div className={`${styles.waiting} board`}>
          <p id="chip-calendar-working">{copy.working}</p>
          <div
            className={styles.track}
            role="progressbar"
            aria-labelledby="chip-calendar-working"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round((progress === null ? 0 : progressShare(progress)) * 100)}
          >
            <span
              className={styles.bar}
              style={{ inlineSize: `${(progress === null ? 0 : progressShare(progress)) * 100}%` }}
            />
          </div>
        </div>
      ) : wanted ? (
        <div className={`${styles.waiting} board`} role="status">
          <p>{copy.failed}</p>
          <button type="button" className={styles.retry} onClick={run}>
            {copy.retry}
          </button>
        </div>
      ) : (
        unplaced
      )}
      <PlayedChips squad={squad} table={table} fixtures={fixtures} />
    </div>
  );
}

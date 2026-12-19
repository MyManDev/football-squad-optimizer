/**
 * The weeks of a season's second half under the chip calendar: the next five, the rest on a
 * tap, each with its chip and with what is special about it.
 */

import { useState } from "react";

import { useLanguage } from "../../../i18n/context";
import { dateShort } from "../../../lib/format";
import type { ChipName } from "../chipShape";
import type { ChipPlan } from "../device/chipCalendar/calendar";
import { CALENDAR_REACH, type CalendarWeek } from "../device/chipCalendar/member";
import { CHIP_CALENDAR_COPY, CHIP_LETTERS } from "./chipCalendarCopy";
import styles from "./ChipCalendar.module.css";

export function ChipWeeks({ weeks, plan }: { weeks: readonly CalendarWeek[]; plan: ChipPlan }) {
  const { language, locale, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const [all, setAll] = useState(false);
  const shown = all ? weeks : weeks.slice(0, CALENDAR_REACH);
  const chipIn = (gameweek: number) =>
    (Object.keys(plan) as ChipName[]).find((chip) => plan[chip] === gameweek);

  return (
    <div className={styles.ahead}>
      <ol className={styles.weeks} aria-label={copy.weeks}>
        {shown.map((week) => {
          const chip = chipIn(week.gameweek);
          const special = copy.specialShort(week);
          return (
            <li
              className={styles.aheadWeek}
              key={week.gameweek}
              data-gameweek={week.gameweek}
              data-special={special === null ? undefined : week.expected ? "expected" : "shown"}
            >
              <b>
                <span aria-hidden="true">{week.gameweek}</span>
                <span className="visually-hidden">
                  {messages.leagueMembers.weekLabel(week.gameweek)}
                </span>
              </b>
              <span className={styles.day}>{dateShort(week.deadline, locale)}</span>
              {chip === undefined ? null : (
                <span className={styles.aheadChip}>
                  <span aria-hidden="true">{CHIP_LETTERS[chip]}</span>
                  <span className="visually-hidden" lang="en">
                    {messages.leagueMembers.chipNames[chip] ?? chip}
                  </span>
                </span>
              )}
              {special === null ? null : <span className={styles.special}>{special}</span>}
            </li>
          );
        })}
      </ol>
      {weeks.length > CALENDAR_REACH ? (
        <button
          type="button"
          className={styles.more}
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {copy.laterWeeks}
          <span aria-hidden="true">{all ? "▴" : "▾"}</span>
        </button>
      ) : null}
    </div>
  );
}

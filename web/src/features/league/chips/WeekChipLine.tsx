/**
 * The chip calendar in one line, under this week's move: the chip to play now, with the way to
 * this week's plan under it, or the next chip and its week, and the way to the calendar
 * itself. It comes with the plan the device computed; without a calendar there is no line.
 */

import { useMemo } from "react";
import { Link } from "react-router";

import { useLanguage } from "../../../i18n/context";
import { signedPoints } from "../../../lib/format";
import type { FixturesPayload } from "../../fixtures/types";
import { CHIP_PARAMETER } from "../advice/chipChoice";
import type { ChipName } from "../chipShape";
import { chipGain } from "../device/chipCalendar/calendar";
import { memberChipCalendar, type SolvedCalendar } from "../device/chipCalendar/member";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { useReminderChip } from "./useReminderChip";
import styles from "./ChipCalendar.module.css";

export function WeekChipLine({
  entryId,
  solved,
  fixtures,
  calendarAddress,
}: {
  entryId: number;
  solved: SolvedCalendar | null | undefined;
  fixtures: FixturesPayload | null | undefined;
  calendarAddress: string;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const calendar = useMemo(
    () => (solved ? memberChipCalendar(solved, fixtures) : null),
    [solved, fixtures],
  );
  useReminderChip(entryId, calendar);
  if (calendar === null) return null;
  const { best, inputs } = calendar;
  const [first] = (Object.entries(best) as [ChipName, number][]).sort(([, a], [, b]) => a - b);
  if (first === undefined) return null;
  const [chip, gameweek] = first;
  const now = gameweek === inputs.weeks[0];
  const name = messages.leagueMembers.chipNames[chip] ?? chip;
  const gain = signedPoints(chipGain(inputs, best, chip), 1, locale);
  return (
    <p className={styles.weekLine} data-week-chip={now ? chip : ""} data-zone="chip-timing">
      {now ? (
        <>
          <strong className={styles.now} lang="en">
            {name}
          </strong>
          <span>
            <Link to={`?${CHIP_PARAMETER}=${chip}`}>{copy.playNow}</Link>,{" "}
            <b>{copy.points(gain, chip === "wildcard" ? inputs.weeks.at(-1)! : null)}</b>
          </span>
        </>
      ) : (
        <span>
          {copy.nothingNow}, {copy.next(name, gameweek)}
        </span>
      )}
      <Link className={styles.toCalendar} to={calendarAddress}>
        {copy.title} <span aria-hidden="true">›</span>
      </Link>
    </p>
  );
}

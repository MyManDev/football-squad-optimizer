/**
 * The chip calendar as a score board: a line for each chip the member holds, with the week to
 * play it in, what it adds there and the next best week. The arrows move a chip a week at a
 * time; a chip already in that week takes the one it left, and the board says what the new plan
 * costs beside the suggested one.
 */

import { useState } from "react";

import { useLanguage } from "../../../i18n/context";
import { dayShort, signedPoints, points } from "../../../lib/format";
import type { ChipName } from "../chipShape";
import { chipGain, moveChip, planWorth, type ChipPlan } from "../device/chipCalendar/calendar";
import type { ChipCalendar } from "../device/chipCalendar/member";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import styles from "./ChipCalendar.module.css";

/** A second week is named only while it is close enough to be a choice. */
const WORTH_NAMING = 3;

export function ChipCalendarBoard({ calendar }: { calendar: ChipCalendar }) {
  const { language, locale, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const { weeks, inputs, best } = calendar;
  const [plan, setPlan] = useState<ChipPlan>(best);
  const worth = planWorth(inputs, plan);
  const behind = planWorth(inputs, best) - worth;
  const signed = (value: number) => signedPoints(value, 1, locale);
  const nameOf = (chip: ChipName) => messages.leagueMembers.chipNames[chip] ?? chip;

  const line = (chip: ChipName) => {
    const at = weeks.findIndex((week) => week.gameweek === plan[chip]);
    const elsewhere = weeks
      .filter((_, index) => index !== at)
      .map(({ gameweek }) => ({
        gameweek,
        difference: planWorth(inputs, moveChip(plan, chip, gameweek)) - worth,
      }))
      .sort((a, b) => b.difference - a.difference)[0];
    const week = weeks[at];
    const before = at < 0 ? undefined : weeks[at - 1];
    const after = at < 0 ? weeks[0] : weeks[at + 1];
    const arrow = (to: (typeof weeks)[number] | undefined, sign: string) => (
      <button
        type="button"
        className={styles.arrow}
        disabled={to === undefined}
        aria-label={to === undefined ? undefined : copy.moveTo(nameOf(chip), to.gameweek)}
        aria-hidden={to === undefined || undefined}
        onClick={() => to !== undefined && setPlan(moveChip(plan, chip, to.gameweek))}
      >
        <span aria-hidden="true">{sign}</span>
      </button>
    );
    return (
      <li className={styles.line} key={chip} data-chip={chip} data-gameweek={plan[chip]}>
        <div className={styles.chip}>
          <h3 className={styles.name} lang="en">
            {nameOf(chip)}
          </h3>
          {elsewhere !== undefined && Math.abs(elsewhere.difference) <= WORTH_NAMING ? (
            <p className={styles.other}>
              {copy.orElse(
                elsewhere.gameweek,
                Math.abs(elsewhere.difference) < 0.05 ? null : signed(elsewhere.difference),
              )}
            </p>
          ) : null}
        </div>
        <div className={styles.pick}>
          {arrow(before, "‹")}
          <p className={styles.plate}>
            {week === undefined ? (
              <span className={styles.day}>{copy.noWeek}</span>
            ) : (
              <>
                <b className={styles.week}>
                  <span aria-hidden="true">{week.gameweek}</span>
                  <span className="visually-hidden">
                    {messages.leagueMembers.weekLabel(week.gameweek)}
                  </span>
                </b>
                <span className={styles.day}>{dayShort(week.deadline, locale)}</span>
              </>
            )}
          </p>
          {arrow(after, "›")}
        </div>
        <p className={styles.gain}>
          {week === undefined ? null : signed(chipGain(inputs, plan, chip))}
        </p>
      </li>
    );
  };

  return (
    <div className={`${styles.board} board`} data-chip-calendar>
      <ul className={styles.lines}>{inputs.chips.map(line)}</ul>
      <div className={styles.moved} role="status">
        {behind > 0.05 ? (
          <>
            <span>{copy.behind(points(behind, 1, locale))}</span>
            <button type="button" className={styles.reset} onClick={() => setPlan(best)}>
              {copy.backToBest}
            </button>
          </>
        ) : null}
      </div>
    </div>
  );
}

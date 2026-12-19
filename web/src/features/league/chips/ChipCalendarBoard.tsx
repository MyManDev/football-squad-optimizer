/**
 * The chip calendar as a score board: a line for each chip the member holds, with the week to
 * play it in, what it adds there and the next best week. The arrows move a chip a week at a
 * time. The chips nobody has moved take the best weeks left beside it, and the board says what
 * the new plan costs beside the suggested one. In a season's second half a chip can wait for a
 * week past the calendar's own, so the weeks stand under the lines, the next five and the rest
 * on a tap.
 */

import { useState } from "react";

import { useLanguage } from "../../../i18n/context";
import { dayShort, signedPoints, points } from "../../../lib/format";
import type { ChipName } from "../chipShape";
import {
  bestWith,
  chipGain,
  choose,
  weeksFor,
  type ChipPlan,
} from "../device/chipCalendar/calendar";
import type { ChipCalendar } from "../device/chipCalendar/member";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { ChipWeeks } from "./ChipWeeks";
import styles from "./ChipCalendar.module.css";

/** A second week is named only while it is close enough to be a choice. */
const WORTH_NAMING = 3;

export function ChipCalendarBoard({ calendar }: { calendar: ChipCalendar }) {
  const { language, locale, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const { weeks, inputs, plans, second } = calendar;
  /** The weeks the visitor has moved chips to. */
  const [chosen, setChosen] = useState<ChipPlan>({});
  const { plan, worth } = bestWith(plans, chosen) ?? plans[0]!;
  const behind = plans[0]!.worth - worth;
  const nameOf = (chip: ChipName) => messages.leagueMembers.chipNames[chip] ?? chip;

  const line = (chip: ChipName) => {
    const moves = weeksFor(inputs, chip).flatMap((gameweek) => {
      const moved = bestWith(plans, choose(chosen, chip, gameweek));
      return moved ? [{ gameweek, difference: moved.worth - worth }] : [];
    });
    const own = moves.map(({ gameweek }) => gameweek);
    const at = own.findIndex((gameweek) => gameweek === plan[chip]);
    const elsewhere = moves
      .filter((_, index) => index !== at)
      .sort((a, b) => b.difference - a.difference)[0];
    const week = weeks.find(({ gameweek }) => gameweek === plan[chip]);
    const before = at < 0 ? undefined : own[at - 1];
    const after = own[at + 1];
    // What a chip brings in a week that far is not known to a tenth of a point.
    const digits = (plan[chip] ?? 0) > inputs.weeks.at(-1)! ? 0 : 1;
    const special = second && week !== undefined ? copy.special(week) : null;
    const arrow = (to: number | undefined, sign: string) => (
      <button
        type="button"
        className={styles.arrow}
        disabled={to === undefined}
        aria-label={to === undefined ? undefined : copy.moveTo(nameOf(chip), to)}
        aria-hidden={to === undefined || undefined}
        onClick={() => to !== undefined && setChosen(choose(chosen, chip, to))}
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
          {special === null ? null : <p className={styles.other}>{special}</p>}
          {elsewhere !== undefined && Math.abs(elsewhere.difference) <= WORTH_NAMING ? (
            <p className={styles.other}>
              {copy.orElse(
                elsewhere.gameweek,
                Math.abs(elsewhere.difference) < 0.05
                  ? null
                  : signedPoints(elsewhere.difference, 1, locale),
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
          {week === undefined ? null : signedPoints(chipGain(inputs, plan, chip), digits, locale)}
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
            <button type="button" className={styles.reset} onClick={() => setChosen({})}>
              {copy.backToBest}
            </button>
          </>
        ) : null}
      </div>
      {second ? <ChipWeeks weeks={weeks} plan={plan} /> : null}
    </div>
  );
}

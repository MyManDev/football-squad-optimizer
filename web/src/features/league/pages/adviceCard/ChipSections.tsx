import { useLanguage } from "../../../../i18n/context";
import { points, signedPoints } from "../../../../lib/format";
import { CHIP_COPY } from "../../advice/chipCopy";
import type { EntryAdvice } from "../../types";
import styles from "../LeagueMemberPage.module.css";
import { STORY_ANCHORS } from "../storyPlan";
import { finiteNumber } from "./adviceFacts";

/**
 * A chip strategy the service planned: the chip this week (or hold), the plan week by
 * week, and for the automatic strategy its holding values.
 */
export function ChipStrategySection({ view }: { view: EntryAdvice }) {
  const { locale, messages } = useLanguage();
  const strategy = view.chip_strategy;
  if (!strategy) return null;
  const copy = messages.leagueMembers.chipStrategy;
  const name = (chip: string | null) =>
    chip ? (messages.leagueMembers.chipNames[chip] ?? chip) : copy.hold;
  return (
    <section className={styles.adviceSection} data-testid="chip-strategy">
      <h3 className={styles.lineupTitle}>{copy.title}</h3>
      <p>
        {strategy.mode === "auto" ? copy.autoThisWeek : copy.ownThisWeek}:{" "}
        <strong>{name(strategy.selected_chip)}</strong>
      </p>
      <p>
        {(view.plan_weeks ?? [])
          .map((week) => `${messages.common.gameweekShort(week.gameweek)}: ${name(week.chip)}`)
          .join(" · ")}
      </p>
      {strategy.mode === "auto" && (
        <ul>
          {strategy.reservations.map((reservation) => (
            <li key={`${reservation.chip}-${reservation.first_gameweek}`}>
              {name(reservation.chip)} · {copy.expiry}{" "}
              {messages.common.gameweekShort(reservation.last_gameweek)} · {copy.holdingValue}{" "}
              {points(reservation.holding_value, 1, locale)}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/**
 * A chip the member chose: what the chip week is expected to score above the member's own
 * plan without it. A gain, so it is never worded as something given up. Rendered only on a
 * chip document.
 */
export function ChipChoiceSection({ view }: { view: EntryAdvice }) {
  const { language, locale } = useLanguage();
  const copy = CHIP_COPY[language];
  const choice = view.chip_choice;
  if (!choice) return null;
  return (
    <section
      className={styles.adviceSection}
      data-testid="chip-choice"
      id={STORY_ANCHORS.chip}
      tabIndex={-1}
    >
      <h3 className={styles.lineupTitle}>{copy.title}</h3>
      {finiteNumber(choice.gain_vs_no_chip) ? (
        <p className={styles.planCost}>
          <strong className="num">
            {copy.gain(signedPoints(choice.gain_vs_no_chip, 1, locale))}
          </strong>
        </p>
      ) : null}
      {choice.chip === "freehit" ? <p className={styles.muted}>{copy.freeHit}</p> : null}
    </section>
  );
}

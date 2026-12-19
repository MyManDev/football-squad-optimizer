import type { ReactNode } from "react";

import { Card } from "../../../design/components/Card";
import { useLanguage } from "../../../i18n/context";
import { points } from "../../../lib/format";
import { PlayedWeekMark } from "../components/PlayedWeekMark";
import type { LastWeekMovement, LastWeekResult } from "./lastWeekResult";
import styles from "./LastWeekCard.module.css";

/** A rank that moved: the card draws no line for one that did not. */
type RankMoved = Exclude<LastWeekMovement, { movement: "same" }>;

/**
 * The member's latest finished week, one card above this week's decisions: the gameweek,
 * the member's net that week, what the published suggestion scored beside it, then a row of
 * the other figures the published files state for it (the rank movement as an arrow with the
 * places moved, and the league's mean). A rank that did not move has no line (the owner's
 * choice of 2026-12-18: the row read as empty), and a figure no file states has none either;
 * nothing stands in for it. The card is last week's only when its week is the one before the
 * week the page's top bar names; otherwise its title names its own week.
 */
export function LastWeekCard({
  result,
  barWeek,
}: {
  result: LastWeekResult;
  /** The week the page's top bar names. */
  barWeek: number;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  // A whole figure is written whole, as the scoreboard writes the week; anything else to one
  // decimal, so no figure reads rounder than the file states it.
  const figure = (value: number) => points(value, Number.isInteger(value) ? 0 : 1, locale);
  const movement = result.movement;
  const moved = movement !== null && movement.movement !== "same" ? movement : null;
  const cells = (
    [
      moved === null
        ? null
        : {
            key: "movement",
            label: copy.lastWeekMovement,
            value: (
              <RankMove movement={moved} words={copy.movementLabel(moved.movement, moved.places)} />
            ),
          },
      result.leagueMean === null
        ? null
        : {
            key: "mean",
            label: copy.lastWeekLeagueMean,
            value: points(result.leagueMean, 1, locale),
          },
    ] satisfies ({ key: string; label: string; value: ReactNode } | null)[]
  ).filter((cell) => cell !== null);

  return (
    <div className={`${styles.enter} board`} data-last-week={result.gameweek} data-zone="last-week">
      <Card
        title={
          !result.live && result.gameweek === barWeek - 1
            ? copy.lastWeekTitle
            : copy.weekResultTitle(result.gameweek)
        }
        aside={
          <span className={styles.week}>
            {messages.common.gameweekShort(result.gameweek)}{" "}
            {result.live ? <PlayedWeekMark /> : null}
          </span>
        }
      >
        <div className={styles.headline}>
          <p className={styles.score}>
            <span className={`${styles.figure} num`}>{figure(result.net)}</span>
            <span className={styles.unit}>{copy.lastWeekNet}</span>
          </p>
        </div>
        {result.suggested === null ? null : (
          <p className={styles.suggested} data-line="suggested">
            {copy.lastWeekSuggested(figure(result.suggested))}
          </p>
        )}
        {cells.length > 0 ? (
          <dl className={styles.facts}>
            {cells.map((cell) => (
              <div key={cell.key} className={styles.fact} data-fact={cell.key}>
                <dt>{cell.label}</dt>
                <dd className="num">{cell.value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
      </Card>
    </div>
  );
}

/**
 * The rank's movement for the eye: a green arrow up or a red arrow down with the places
 * moved. A screen reader hears the words.
 */
function RankMove({ movement, words }: { movement: RankMoved; words: string }) {
  const direction = movement.movement;
  return (
    <>
      <span className={styles.move} data-movement={direction} aria-hidden="true">
        <svg
          width="16"
          height="16"
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          strokeLinecap="square"
          focusable="false"
        >
          <path
            d={
              direction === "up"
                ? "M6 10.5V2M2.5 5.5L6 2l3.5 3.5"
                : "M6 1.5V10M2.5 6.5L6 10l3.5-3.5"
            }
          />
        </svg>
        {movement.places}
      </span>
      <span className="visually-hidden">{words}</span>
    </>
  );
}

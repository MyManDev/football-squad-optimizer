import type { ReactNode } from "react";
import { Link } from "react-router";

import { Badge, type BadgeTone } from "../../../design/components/Badge";
import { Card } from "../../../design/components/Card";
import { useLanguage } from "../../../i18n/context";
import { points, signedPoints } from "../../../lib/format";
import { PlayedWeekMark } from "../components/PlayedWeekMark";
import type { LastWeekMovement, LastWeekResult } from "./lastWeekResult";
import styles from "./LastWeekCard.module.css";

/**
 * The member's latest finished week, one card above this week's decisions: the gameweek,
 * the member's net that week and how it stands against the league's mean, what the
 * published suggestion scored beside it, then a row of the other figures the published
 * files state for it (the rank movement as an arrow with the places moved, the league's mean
 * and the game's average). A
 * figure no file states has no line; nothing stands in for it. The card is last week's only
 * when its week is the one before the week the page's top bar names; otherwise its title
 * names its own week.
 */
export function LastWeekCard({
  result,
  barWeek,
  historyHref,
}: {
  result: LastWeekResult;
  /** The week the page's top bar names. */
  barWeek: number;
  /** The member's history page, offered when the history holds this week's score. */
  historyHref: string | null;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const scoreboard = messages.leagueScoreboard;
  // A whole figure is written whole, as the scoreboard writes the week; anything else to one
  // decimal, so no figure reads rounder than the file states it.
  const figure = (value: number) => points(value, Number.isInteger(value) ? 0 : 1, locale);
  // The difference is taken from the mean as printed, so the two figures on the card add up.
  const against =
    result.leagueMean === null
      ? null
      : Math.round((result.net - Math.round(result.leagueMean * 10) / 10) * 10) / 10;
  const tone: BadgeTone =
    against === null || against === 0 ? "neutral" : against > 0 ? "good" : "bad";
  const movement = result.movement;
  const cells = (
    [
      movement === null
        ? null
        : {
            key: "movement",
            label: copy.lastWeekMovement,
            value: (
              <RankMove
                movement={movement}
                words={copy.movementLabel(movement.movement, movement.places)}
              />
            ),
          },
      result.leagueMean === null
        ? null
        : {
            key: "mean",
            label: copy.lastWeekLeagueMean,
            value: points(result.leagueMean, 1, locale),
          },
      result.gameAverage === null
        ? null
        : {
            key: "average",
            label: scoreboard.average,
            value: figure(result.gameAverage),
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
          {against === null ? null : (
            <Badge tone={tone}>{copy.lastWeekAgainstMean(signedPoints(against, 1, locale))}</Badge>
          )}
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
        {historyHref ? (
          <Link className={styles.more} to={historyHref}>
            {copy.lastWeekDetails}
          </Link>
        ) : null}
      </Card>
    </div>
  );
}

/**
 * The rank's movement for the eye: a green arrow up or a red arrow down with the places
 * moved, a level line for no change. A screen reader hears the words.
 */
function RankMove({ movement, words }: { movement: LastWeekMovement; words: string }) {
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
                : direction === "down"
                  ? "M6 1.5V10M2.5 6.5L6 10l3.5-3.5"
                  : "M2 6h8"
            }
          />
        </svg>
        {direction === "same" ? null : movement.places}
      </span>
      <span className="visually-hidden">{words}</span>
    </>
  );
}

import { useEffect, useId, useRef } from "react";

import { useLanguage } from "../../../i18n/context";
import { useInnerWidth } from "../../../lib/useInnerWidth";
import type { EntryView } from "../types";
import {
  placesMoved,
  RACE_LEFT as LEFT,
  RACE_RIGHT as RIGHT,
  raceColumn,
  type LeagueRace,
  type RaceLine,
} from "./leagueRace";
import styles from "./LeagueRaceCard.module.css";

/** Every place has its own row this many pixels apart, whatever the league's size. */
export const RACE_ROW = 20;
const TOP = 14;
const BOTTOM = 26;
/** Where the place numbers end, right-aligned left of the first gameweek. */
const PLACES_END = LEFT - 12;
/** The weeks are drawn from a little right of the place numbers. */
const PLOT_LEFT = PLACES_END + 4;

const y = (place: number) => TOP + (place - 1) * RACE_ROW;

/** The line through a member's places, broken where a week has no place. */
function path(line: RaceLine, x: (index: number) => number): string {
  let d = "";
  let drawing = false;
  line.ranks.forEach((place, index) => {
    if (place === null) {
      drawing = false;
      return;
    }
    d += `${drawing ? "L" : "M"}${x(index)} ${y(place)} `;
    drawing = true;
  });
  return d.trim();
}

/**
 * The league race (#1135): every human member's place after each of the latest settled
 * gameweeks as one line, one row per place and one column per gameweek, so a league of fifty
 * keeps its lines apart and weeks too wide for a phone scroll sideways inside the chart
 * rather than the page. The viewer's line, or the leader's where the page knows no viewer,
 * is drawn on top with its weeks marked where a place was gained or lost.
 */
export function LeagueRaceCard({
  race,
  members,
  viewerEntry = null,
}: {
  race: LeagueRace;
  members: readonly EntryView[];
  /** The viewer's entry, whose line is brought forward. */
  viewerEntry?: number | null;
}) {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  const titleId = useId();
  /** The place numbers and the weeks together, as wide as the card: the weeks fill it. */
  const frame = useRef<HTMLDivElement>(null);
  /** The weeks alone, which scroll sideways where they are wider than the card. */
  const chart = useRef<HTMLDivElement>(null);
  const highlighted = race.lines.find((line) => line.entryId === viewerEntry) ?? race.lines[0]!;
  const last = race.gameweeks.length - 1;
  const column = raceColumn(race.gameweeks.length, useInnerWidth(frame));
  const x = (index: number) => LEFT + index * column;

  // The latest weeks are the ones a member comes back for, so the chart opens on them.
  useEffect(() => {
    const element = chart.current;
    if (element) element.scrollLeft = element.scrollWidth;
  }, [last]);

  const member = members.find((row) => row.entry_id === highlighted.entryId);
  const name = member?.manager_name ?? member?.team_name ?? copy.unknownMember;
  const width = LEFT + last * column + RIGHT;
  const height = TOP + (race.places - 1) * RACE_ROW + BOTTOM;
  const others = race.lines.filter((line) => line !== highlighted);

  return (
    <section className={styles.race} aria-labelledby={titleId}>
      <h2 className={styles.title} id={titleId}>
        {copy.raceTitle}
      </h2>

      {/* The place numbers stand beside the weeks rather than among them, so only the weeks
          scroll: the places stay in view at whichever weeks the chart is, the latest ones a
          phone opens on as much as the first. The weeks are drawn from where the numbers end,
          so the two read as one chart. */}
      <div className={styles.frame} ref={frame}>
        <svg
          className={styles.places}
          width={PLOT_LEFT}
          height={height}
          viewBox={`0 0 ${PLOT_LEFT} ${height}`}
          aria-hidden="true"
        >
          {Array.from({ length: race.places }, (_, index) => (
            <text
              key={index}
              className={styles.place}
              x={PLACES_END}
              y={y(index + 1)}
              data-place={index + 1}
            >
              {index + 1}
            </text>
          ))}
        </svg>
        <div
          className={styles.chart}
          ref={chart}
          tabIndex={0}
          role="region"
          aria-label={copy.raceChart(name)}
        >
          <svg
            width={width - PLOT_LEFT}
            height={height}
            viewBox={`${PLOT_LEFT} 0 ${width - PLOT_LEFT} ${height}`}
            role="img"
            aria-label={copy.raceChart(name)}
          >
            {race.gameweeks.map((gameweek, index) => (
              <text key={gameweek} className={styles.gameweek} x={x(index)} y={height - 6}>
                {gameweek}
              </text>
            ))}
            {[...others, highlighted].map((line) => (
              <path
                key={line.entryId}
                className={styles.line}
                d={path(line, x)}
                data-entry={line.entryId}
                data-highlighted={line === highlighted ? "" : undefined}
              />
            ))}
            {highlighted.ranks.map((place, index) => {
              if (place === null) return null;
              const moved = placesMoved(highlighted, index);
              const kind =
                moved === null || moved === 0 ? undefined : moved > 0 ? "gained" : "lost";
              return (
                <circle
                  key={index}
                  className={styles.mark}
                  cx={x(index)}
                  cy={y(place)}
                  r={kind ? 5 : 3}
                  data-move={kind}
                />
              );
            })}
          </svg>
        </div>
      </div>
    </section>
  );
}

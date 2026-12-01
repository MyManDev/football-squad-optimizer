import { useEffect, useId, useRef, useState } from "react";

import { useLanguage } from "../../../i18n/context";
import { useInnerWidth } from "../../../lib/useInnerWidth";
import type { EntryView } from "../types";
import {
  placesMoved,
  RACE_COLUMN,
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
/** The plot starts a little right of the place numbers; the week's band is cut there. */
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

const signed = (moved: number) => `${moved > 0 ? "+" : "−"}${Math.abs(moved)}`;

/**
 * The league race (#1135): every human member's place after each settled gameweek as one
 * line, one row per place and one column per gameweek, so a league of fifty keeps its lines
 * apart and a long season scrolls sideways inside the chart rather than the page. Tapping a
 * line, or choosing the member, brings that line forward with its weeks marked where a place
 * was gained or lost; stepping through the gameweeks lists whose place changed. Under it,
 * the brought-forward member's place and total after each week.
 */
export function LeagueRaceCard({
  race,
  members,
  initialEntry = null,
}: {
  race: LeagueRace;
  members: readonly EntryView[];
  /** The member to bring forward first, the viewer where the page knows one. */
  initialEntry?: number | null;
}) {
  const { messages } = useLanguage();
  const copy = messages.leagueMembers;
  const titleId = useId();
  const memberId = useId();
  const plotId = useId();
  /** The place numbers and the weeks together, as wide as the card: the weeks fill it. */
  const frame = useRef<HTMLDivElement>(null);
  /** The weeks alone, which scroll sideways where the season is longer than the card. */
  const chart = useRef<HTMLDivElement>(null);
  const [chosen, setChosen] = useState<number | null>(null);
  const [weekIndex, setWeekIndex] = useState(race.gameweeks.length - 1);
  const highlighted =
    race.lines.find((line) => line.entryId === chosen) ??
    race.lines.find((line) => line.entryId === initialEntry) ??
    race.lines[0]!;
  const week = Math.min(weekIndex, race.gameweeks.length - 1);
  const column = raceColumn(race.gameweeks.length, useInnerWidth(frame));
  const x = (index: number) => LEFT + index * column;

  // The latest weeks are the ones a member comes back for, so the chart opens on them.
  useEffect(() => {
    const element = chart.current;
    if (element) element.scrollLeft = element.scrollWidth;
  }, []);

  const names = new Map(
    members.map((member) => [
      member.entry_id,
      member.manager_name ?? member.team_name ?? copy.unknownMember,
    ]),
  );
  const name = (entryId: number) => names.get(entryId) ?? copy.unknownMember;
  const width = LEFT + (race.gameweeks.length - 1) * column + RIGHT;
  const height = TOP + (race.places - 1) * RACE_ROW + BOTTOM;
  const bandHeight = height - BOTTOM + 6;
  const moves = race.lines
    .map((line) => ({ line, moved: placesMoved(line, week) }))
    .filter(
      (item): item is { line: RaceLine; moved: number } => item.moved !== null && item.moved !== 0,
    )
    .sort((a, b) => (a.line.ranks[week] ?? 0) - (b.line.ranks[week] ?? 0));
  const others = race.lines.filter((line) => line !== highlighted);

  return (
    <section className={styles.race} aria-labelledby={titleId}>
      <h2 className={styles.title} id={titleId}>
        {copy.raceTitle}
      </h2>

      <div className={styles.controls}>
        <label className={styles.memberPick} htmlFor={memberId}>
          <span>{copy.raceMember}</span>
          <select
            id={memberId}
            value={highlighted.entryId}
            onChange={(event) => setChosen(Number(event.target.value))}
          >
            {race.lines.map((line) => (
              <option key={line.entryId} value={line.entryId}>
                {name(line.entryId)}
              </option>
            ))}
          </select>
        </label>
        <div className={styles.stepper}>
          <button
            type="button"
            className={styles.step}
            aria-label={copy.racePrevious}
            disabled={week === 0}
            onClick={() => setWeekIndex(week - 1)}
          >
            ‹
          </button>
          <span className={`${styles.weekLabel} num`} aria-live="polite">
            {copy.raceWeek(race.gameweeks[week]!)}
          </span>
          <button
            type="button"
            className={styles.step}
            aria-label={copy.raceNext}
            disabled={week === race.gameweeks.length - 1}
            onClick={() => setWeekIndex(week + 1)}
          >
            ›
          </button>
        </div>
      </div>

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
          aria-label={copy.raceChart(name(highlighted.entryId))}
        >
          <svg
            width={width - PLOT_LEFT}
            height={height}
            viewBox={`${PLOT_LEFT} 0 ${width - PLOT_LEFT} ${height}`}
            role="img"
            aria-label={copy.raceChart(name(highlighted.entryId))}
          >
            {/* The selected week's band: the narrowest column wide, centred on its week, and cut
                where the plot starts so it never runs under the place numbers. Every column
                width draws a band of its own, so the first measurement of the page and a resize
                move nothing; only a step to another week slides it. */}
            <clipPath id={plotId}>
              <rect x={PLOT_LEFT} y={0} width={width - PLOT_LEFT} height={bandHeight} />
            </clipPath>
            <g clipPath={`url(#${plotId})`}>
              <rect
                key={column}
                className={styles.guide}
                x={-RACE_COLUMN / 2}
                y={0}
                width={RACE_COLUMN}
                height={bandHeight}
                style={{ transform: `translateX(${x(week)}px)` }}
              />
            </g>
            {race.gameweeks.map((gameweek, index) => (
              <text key={gameweek} className={styles.gameweek} x={x(index)} y={height - 6}>
                {gameweek}
              </text>
            ))}
            {[...others, highlighted].map((line) => (
              <g
                key={line.entryId}
                className={styles.member}
                data-entry={line.entryId}
                data-highlighted={line === highlighted ? "" : undefined}
                onClick={() => setChosen(line.entryId)}
              >
                <path className={styles.hit} d={path(line, x)} />
                <path className={styles.line} d={path(line, x)} />
              </g>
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

      {/* The first settled week has no week before it for a place to change from. */}
      {week === 0 ? null : (
        <div className={styles.week}>
          <h3 className={styles.weekTitle}>{copy.raceMoved(race.gameweeks[week]!)}</h3>
          {moves.length === 0 ? (
            <p className={styles.quiet}>{copy.raceNoMoves}</p>
          ) : (
            <ul className={styles.moves}>
              {moves.map(({ line, moved }) => (
                <li key={line.entryId} data-move={moved > 0 ? "gained" : "lost"}>
                  <span>
                    {copy.raceMove(name(line.entryId), line.ranks[week - 1]!, line.ranks[week]!)}
                  </span>
                  <span className={`${styles.moved} num`}>{signed(moved)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div
        className={styles.table}
        tabIndex={0}
        role="region"
        aria-label={name(highlighted.entryId)}
      >
        <table>
          <caption>{name(highlighted.entryId)}</caption>
          <thead>
            <tr>
              <th scope="row">{copy.raceGameweek}</th>
              {race.gameweeks.map((gameweek) => (
                <th key={gameweek} scope="col" className="num">
                  {gameweek}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">{copy.racePlaces}</th>
              {highlighted.ranks.map((place, index) => (
                <td key={index} className="num">
                  {place ?? "-"}
                </td>
              ))}
            </tr>
            <tr>
              <th scope="row">{copy.racePoints}</th>
              {highlighted.totals.map((total, index) => (
                <td key={index} className="num">
                  {total ?? "-"}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

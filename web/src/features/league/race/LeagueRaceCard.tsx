import { useEffect, useId, useRef, useState, type RefObject } from "react";

import { useLanguage } from "../../../i18n/context";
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

const y = (place: number) => TOP + (place - 1) * RACE_ROW;

/** The inner width of the element the ref points at, kept current as it resizes. */
function useInnerWidth(element: RefObject<HTMLElement | null>): number | null {
  const [width, setWidth] = useState<number | null>(null);
  useEffect(() => {
    const node = element.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const measure = () => setWidth(node.clientWidth || null);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [element]);
  return width;
}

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
  const chart = useRef<HTMLDivElement>(null);
  const [chosen, setChosen] = useState<number | null>(null);
  const [weekIndex, setWeekIndex] = useState(race.gameweeks.length - 1);
  const highlighted =
    race.lines.find((line) => line.entryId === chosen) ??
    race.lines.find((line) => line.entryId === initialEntry) ??
    race.lines[0]!;
  const week = Math.min(weekIndex, race.gameweeks.length - 1);
  const column = raceColumn(race.gameweeks.length, useInnerWidth(chart));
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

      <div
        className={styles.chart}
        ref={chart}
        tabIndex={0}
        role="region"
        aria-label={copy.raceChart(name(highlighted.entryId))}
      >
        <svg
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={copy.raceChart(name(highlighted.entryId))}
        >
          <rect
            className={styles.guide}
            x={-column / 2}
            y={0}
            width={column}
            height={height - BOTTOM + 6}
            style={{ transform: `translateX(${x(week)}px)` }}
          />
          {Array.from({ length: race.places }, (_, index) => (
            <text
              key={index}
              className={styles.place}
              x={LEFT - 12}
              y={y(index + 1)}
              data-place={index + 1}
            >
              {index + 1}
            </text>
          ))}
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
            const kind = moved === null || moved === 0 ? undefined : moved > 0 ? "gained" : "lost";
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

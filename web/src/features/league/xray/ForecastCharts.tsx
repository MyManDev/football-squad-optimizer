/**
 * The forecast tab's two pictures, inline SVG in the page's own colours and drawn one to one
 * at the width the page gives them, as the pictures of VS SQUADOPT are.
 *
 * `SeasonScatter` puts every player at his season's expected points across and his points
 * scored up, on one scale both ways, with the line where the two are equal. Its marks are
 * small and many, so a press or a pointer takes the mark nearest to it within `REACH`, a
 * target far larger than the mark; the list beside it is the precise reading.
 *
 * `WeekLines` draws each gameweek's figures over all players together as two lines: expected
 * dashed in SquadOpt's colour, scored solid in the chart's blue, each named in the legend.
 */

import { useRef, useState, type PointerEvent } from "react";

import { useInnerWidth } from "../../../lib/useInnerWidth";
import { axisMarks, type ComparedWeek, type PlayerSeason } from "./forecastModel";
import styles from "./ForecastTab.module.css";

/** The width a picture is drawn at before the page has laid it out. */
const UNMEASURED = 320;
/** How far from a mark a press or a pointer still takes it. */
const REACH = 24;
const MARK = 3;

function useChartWidth() {
  const frame = useRef<HTMLDivElement>(null);
  return { frame, width: useInnerWidth(frame) ?? UNMEASURED };
}

/** A pointer's place in the drawing's own pixels, whatever size the drawing is shown at. */
function placeIn(svg: SVGSVGElement, width: number, event: { clientX: number; clientY: number }) {
  const box = svg.getBoundingClientRect();
  const shown = box.width > 0 ? width / box.width : 1;
  return { x: (event.clientX - box.left) * shown, y: (event.clientY - box.top) * shown };
}

export function SeasonScatter({
  players,
  scale,
  chosen,
  onChoose,
  labels,
  format,
}: {
  players: readonly PlayerSeason[];
  /** What one point is in the expected figures. */
  scale: number;
  /** The chosen player's code, or null. */
  chosen: number | null;
  onChoose: (player: number | null) => void;
  labels: { name: string; expected: string; actual: string };
  /** A whole number of points as the page prints it. */
  format: (value: number) => string;
}) {
  const { frame, width } = useChartWidth();
  const svg = useRef<SVGSVGElement>(null);
  const [near, setNear] = useState<number | null>(null);

  const left = 36;
  const right = 12;
  const top = 24;
  const bottom = 40;
  const height = Math.round(Math.min(Math.max(width * 0.85, 260), 440));
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;

  const across = players.map((row) => row.expectedScaled / scale);
  const up = players.map((row) => row.actual);
  const marks = axisMarks(Math.min(0, ...across, ...up), Math.max(1, ...across, ...up));
  const low = marks[0]!;
  const span = marks[marks.length - 1]! - low;
  const x = (value: number) => left + ((value - low) / span) * plotWidth;
  const y = (value: number) => top + plotHeight - ((value - low) / span) * plotHeight;
  const places = players.map((row, index) => ({
    id: row.player.id,
    name: row.player.name,
    x: x(across[index]!),
    y: y(up[index]!),
  }));

  /** The mark nearest to the pointer within reach, or null. */
  const nearest = (event: { clientX: number; clientY: number }): number | null => {
    if (svg.current === null) return null;
    const at = placeIn(svg.current, width, event);
    let found: number | null = null;
    let best = REACH * REACH;
    for (const place of places) {
      const distance = (place.x - at.x) ** 2 + (place.y - at.y) ** 2;
      if (distance <= best) {
        best = distance;
        found = place.id;
      }
    }
    return found;
  };

  // The marks that carry their name: the one the pointer is near and the chosen one.
  const named = places.filter((place) => place.id === near || place.id === chosen);

  return (
    <div ref={frame} className={styles.frame}>
      <svg
        ref={svg}
        className={`${styles.chart} ${styles.scatter}`}
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={labels.name}
        data-testid="forecast-scatter"
        data-near={near ?? undefined}
        onPointerMove={(event: PointerEvent) => setNear(nearest(event))}
        onPointerLeave={() => setNear(null)}
        onClick={(event) => {
          const player = nearest(event);
          onChoose(player === chosen ? null : player);
        }}
      >
        {marks.map((mark) => (
          <g key={mark}>
            <line
              x1={left}
              x2={left + plotWidth}
              y1={y(mark)}
              y2={y(mark)}
              className={styles.grid}
            />
            <text x={left - 6} y={y(mark)} className={styles.tick} textAnchor="end">
              {format(mark)}
            </text>
            <text x={x(mark)} y={top + plotHeight + 14} className={styles.tick} textAnchor="middle">
              {format(mark)}
            </text>
          </g>
        ))}
        <line
          x1={x(low)}
          y1={y(low)}
          x2={x(low + span)}
          y2={y(low + span)}
          className={styles.equal}
        />
        <text x={left} y={12} className={styles.axis}>
          {labels.actual}
        </text>
        <text x={left + plotWidth} y={height - 6} className={styles.axis} textAnchor="end">
          {labels.expected}
        </text>
        {places.map((place) => (
          <circle
            key={place.id}
            cx={place.x}
            cy={place.y}
            r={MARK}
            className={styles.mark}
            data-player={place.id}
          />
        ))}
        {named.map((place) => {
          const toLeft = place.x > left + plotWidth / 2;
          return (
            <g key={place.id} className={styles.named}>
              <circle cx={place.x} cy={place.y} r={MARK + 3} className={styles.markChosen} />
              <text
                x={place.x + (toLeft ? -12 : 12)}
                y={Math.max(place.y - 8, top + 4)}
                className={styles.markName}
                textAnchor={toLeft ? "end" : "start"}
              >
                {place.name}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function WeekLines({
  weeks,
  scale,
  labels,
  weekName,
  format,
  formatExpected,
}: {
  weeks: readonly ComparedWeek[];
  scale: number;
  labels: { name: string; expected: string; actual: string; gameweek: string };
  weekName: (gameweek: number) => string;
  format: (value: number) => string;
  /** Expected points as the page prints them. */
  formatExpected: (week: ComparedWeek) => string;
}) {
  const { frame, width } = useChartWidth();
  const left = 48;
  const right = 16;
  const top = 12;
  const bottom = 40;
  const height = 220;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;

  const expected = weeks.map((week) => week.expectedScaled / scale);
  const actual = weeks.map((week) => week.actual);
  const marks = axisMarks(Math.min(...expected, ...actual), Math.max(...expected, ...actual), 3);
  const low = marks[0]!;
  const span = marks[marks.length - 1]! - low;
  const x = (index: number) =>
    left + (weeks.length === 1 ? plotWidth / 2 : (index / (weeks.length - 1)) * plotWidth);
  const y = (value: number) => top + plotHeight - ((value - low) / span) * plotHeight;
  const path = (values: readonly number[]) =>
    values.map((value, index) => `${x(index)},${y(value)}`).join(" ");
  // Every week is named where there is room; otherwise every other one, from the last back.
  const every = plotWidth / Math.max(weeks.length - 1, 1) < 28 ? 2 : 1;

  return (
    <div className={styles.frame}>
      <ul className={styles.key}>
        <li>
          <svg width={28} height={10} aria-hidden="true">
            <line x1={0} x2={28} y1={5} y2={5} className={styles.expectedLine} />
          </svg>
          {labels.expected}
        </li>
        <li>
          <svg width={28} height={10} aria-hidden="true">
            <line x1={0} x2={28} y1={5} y2={5} className={styles.actualLine} />
          </svg>
          {labels.actual}
        </li>
      </ul>
      <div ref={frame}>
        <svg
          className={styles.chart}
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={`${labels.name}. ${weeks
            .map(
              (week) =>
                `${weekName(week.gameweek)}: ${labels.expected} ${formatExpected(week)}, ${labels.actual} ${format(week.actual)}`,
            )
            .join("; ")}`}
          data-testid="forecast-week-lines"
        >
          {marks.map((mark) => (
            <g key={mark}>
              <line
                x1={left}
                x2={left + plotWidth}
                y1={y(mark)}
                y2={y(mark)}
                className={styles.grid}
              />
              <text x={left - 6} y={y(mark)} className={styles.tick} textAnchor="end">
                {format(mark)}
              </text>
            </g>
          ))}
          {weeks.map((week, index) =>
            (weeks.length - 1 - index) % every === 0 ? (
              <text
                key={week.gameweek}
                x={x(index)}
                y={top + plotHeight + 14}
                className={styles.tick}
                textAnchor="middle"
              >
                {week.gameweek}
              </text>
            ) : null,
          )}
          <text x={left + plotWidth} y={height - 6} className={styles.axis} textAnchor="end">
            {labels.gameweek}
          </text>
          <polyline points={path(expected)} className={styles.expectedLine} />
          <polyline points={path(actual)} className={styles.actualLine} />
          {weeks.map((week, index) => (
            <g key={week.gameweek}>
              <circle cx={x(index)} cy={y(expected[index]!)} r={3.5} className={styles.expectedDot}>
                <title>{`${weekName(week.gameweek)}: ${labels.expected} ${formatExpected(week)}`}</title>
              </circle>
              <circle cx={x(index)} cy={y(actual[index]!)} r={3.5} className={styles.actualDot}>
                <title>{`${weekName(week.gameweek)}: ${labels.actual} ${format(week.actual)}`}</title>
              </circle>
            </g>
          ))}
        </svg>
      </div>
    </div>
  );
}

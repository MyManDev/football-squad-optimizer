import { useLayoutEffect, useRef, type RefObject } from "react";

import { prefersReducedMotion } from "../../../design/motion";
import { useInnerWidth } from "../../../lib/useInnerWidth";
import type { Breakdown } from "./vsBreakdown";
import styles from "./VsCharts.module.css";

/**
 * The pictures of VS SQUADOPT, inline SVG in the page's own colours: the two nets as a pair of
 * bars, the week's difference split into signed bars from a zero line, and the compared weeks
 * as a strip of small bars that picks the week. SquadOpt is the green of the page's "good",
 * the member the amber of its "warn"; each bar carries its number, so colour is never alone.
 *
 * Both bar charts are drawn one to one at the width the page gives them, up to 420 px, so
 * their text keeps its size on every screen and is the same in both: the labels at the page's
 * smallest step, the figures at the body size.
 */

const BAR = 18;
const GAP = 10;
/** The width the bars are drawn at before the page has laid them out. */
const UNMEASURED = 320;
/** The labels' column; a label longer than LABEL_LINE characters takes two lines in it. */
const LABEL_COLUMN = 120;
const LABEL_LINE = 18;
/** The distance between the two lines of a label. */
const LABEL_LEADING = 13;

/** A chart's box and the width it gives the drawing, read before the first paint. */
function useChartWidth() {
  const frame = useRef<HTMLDivElement>(null);
  return { frame, width: useInnerWidth(frame) ?? UNMEASURED };
}

/** The room a figure takes beside its bar: a gap and a bold figure's width per character. */
function figureRoom(figures: readonly string[]): number {
  return 6 + 10 * Math.max(0, ...figures.map((figure) => figure.length));
}

/** A row label's lines: the label, or its two halves where it is too long for one line. */
function labelLines(label: string): string[] {
  if (label.length <= LABEL_LINE) return [label];
  const middle = label.length / 2;
  let split = -1;
  for (let space = label.indexOf(" "); space !== -1; space = label.indexOf(" ", space + 1)) {
    if (split === -1 || Math.abs(space - middle) < Math.abs(split - middle)) split = space;
  }
  return split === -1 ? [label] : [label.slice(0, split), label.slice(split + 1)];
}

function RowLabel({ x, y, label }: { x: number; y: number; label: string }) {
  const lines = labelLines(label);
  return (
    <text x={x} y={y} className={styles.rowLabel} textAnchor="end">
      {lines.length === 1
        ? label
        : lines.map((line, index) => (
            <tspan key={index} x={x} y={y + (index - 0.5) * LABEL_LEADING}>
              {line}
            </tspan>
          ))}
    </text>
  );
}

export function NetBars({
  suggested,
  actual,
  labels,
  format,
}: {
  suggested: number;
  actual: number;
  labels: { squadopt: string; you: string };
  format: (value: number) => string;
}) {
  const { frame, width } = useChartWidth();
  const max = Math.max(suggested, actual, 1);
  const labelWidth = 92;
  const plot = width - labelWidth - 56;
  const rows = [
    { key: "squadopt", label: labels.squadopt, value: suggested, className: styles.squadopt },
    { key: "you", label: labels.you, value: actual, className: styles.you },
  ];
  const height = rows.length * (BAR + GAP) + GAP;
  return (
    <div ref={frame} className={styles.frame}>
      <svg
        className={styles.chart}
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${labels.squadopt} ${format(suggested)}, ${labels.you} ${format(actual)}`}
        data-testid="vs-net-bars"
      >
        {rows.map((row, index) => {
          const y = GAP + index * (BAR + GAP);
          const length = Math.max(4, (row.value / max) * plot);
          return (
            <g key={row.key}>
              <RowLabel x={labelWidth - 8} y={y + BAR / 2} label={row.label} />
              <rect
                x={labelWidth}
                y={y}
                width={length}
                height={BAR}
                rx={4}
                className={row.className}
              >
                <title>{`${row.label}: ${format(row.value)}`}</title>
              </rect>
              <text x={labelWidth + length + 8} y={y + BAR / 2} className={styles.value}>
                {format(row.value)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function DifferenceBars({
  parts,
  labels,
  format,
}: {
  parts: Breakdown;
  labels: { captain: string; transfers: string; hits: string; lineup: string };
  format: (value: number) => string;
}) {
  const rows = (
    [
      ["captain", labels.captain, parts.captain],
      ["transfers", labels.transfers, parts.transfers],
      ["hits", labels.hits, parts.hits],
      ["lineup", labels.lineup, parts.lineup],
    ] as const
  ).map(([key, label, value]) => ({ key, label, value }));
  const { frame, width } = useChartWidth();
  const plot = width - LABEL_COLUMN - 16;
  const zero = LABEL_COLUMN + plot / 2;
  const max = Math.max(1, ...rows.map((row) => Math.abs(row.value)));
  const scale = Math.max(0, plot / 2 - figureRoom(rows.map((row) => format(row.value)))) / max;
  const height = rows.length * (BAR + GAP) + GAP;
  return (
    <div ref={frame} className={styles.frame}>
      <svg
        className={styles.chart}
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={rows.map((row) => `${row.label} ${format(row.value)}`).join(", ")}
        data-testid="vs-difference-bars"
      >
        <line x1={zero} x2={zero} y1={2} y2={height - 2} className={styles.zero} />
        {rows.map((row, index) => {
          const y = GAP + index * (BAR + GAP);
          const length = Math.abs(row.value) * scale;
          const positive = row.value >= 0;
          const x = positive ? zero + 1 : zero - 1 - length;
          const labelX = positive ? zero + 1 + length + 6 : zero - 1 - length - 6;
          return (
            <g key={row.key}>
              <RowLabel x={LABEL_COLUMN - 8} y={y + BAR / 2} label={row.label} />
              {length > 0 ? (
                <rect
                  x={x}
                  y={y}
                  width={Math.max(2, length)}
                  height={BAR}
                  rx={4}
                  className={positive ? styles.squadopt : styles.you}
                >
                  <title>{`${row.label}: ${format(row.value)}`}</title>
                </rect>
              ) : null}
              <text
                x={labelX}
                y={y + BAR / 2}
                className={styles.value}
                textAnchor={positive ? "start" : "end"}
              >
                {format(row.value)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/**
 * Keeps the chosen week in view where the weeks are wider than the strip, as on a phone. The
 * strip scrolls itself, never the page, so the week stands in its middle, or as near it as
 * the strip's ends allow. It is placed before the first paint, so the strip opens on it; a
 * later choice glides there, at once under reduced motion. Where every week fits, nothing moves.
 */
function useChosenWeekInView(strip: RefObject<HTMLDivElement | null>, chosen: number) {
  const shown = useRef<number | null>(null);
  useLayoutEffect(() => {
    const before = shown.current;
    shown.current = chosen;
    const element = strip.current;
    const week = element?.querySelector('[aria-pressed="true"]');
    if (!element || !week || element.scrollWidth <= element.clientWidth) return;
    const stripBox = element.getBoundingClientRect();
    const weekBox = week.getBoundingClientRect();
    // The week's middle along everything the strip holds, wherever it is scrolled to now.
    const middle =
      weekBox.left - stripBox.left - element.clientLeft + element.scrollLeft + weekBox.width / 2;
    const left = Math.min(
      element.scrollWidth - element.clientWidth,
      Math.max(0, middle - element.clientWidth / 2),
    );
    const glide = before !== null && before !== chosen && !prefersReducedMotion();
    element.scrollTo({ left, behavior: glide ? "smooth" : "instant" });
  }, [strip, chosen]);
}

export function WeekStrip({
  weeks,
  chosen,
  onSelect,
  label,
  weekName,
  format,
  noAdvice,
}: {
  /** ``difference`` is null for a week the system gave no advice for: no bar is drawn. */
  weeks: { gameweek: number; difference: number | null }[];
  chosen: number;
  onSelect: (gameweek: number) => void;
  label: string;
  weekName: (gameweek: number) => string;
  format: (value: number) => string;
  noAdvice: string;
}) {
  const max = Math.max(1, ...weeks.map((week) => Math.abs(week.difference ?? 0)));
  const strip = useRef<HTMLDivElement>(null);
  useChosenWeekInView(strip, chosen);
  return (
    <div
      ref={strip}
      className={styles.strip}
      role="group"
      aria-label={label}
      data-testid="vs-week-strip"
      data-zone="vs-weeks"
    >
      {[...weeks]
        .sort((a, b) => a.gameweek - b.gameweek)
        .map((week) => {
          const difference = week.difference;
          const share = Math.abs(difference ?? 0) / max;
          const positive = (difference ?? 0) >= 0;
          return (
            <button
              key={week.gameweek}
              type="button"
              className={styles.stripWeek}
              aria-pressed={week.gameweek === chosen}
              aria-label={`${weekName(week.gameweek)}, ${difference === null ? noAdvice : format(difference)}`}
              onClick={() => onSelect(week.gameweek)}
            >
              <span className={styles.stripBars} aria-hidden="true">
                {difference === null ? null : (
                  <span
                    className={`${styles.stripBar} ${positive ? styles.squadoptFill : styles.youFill} ${positive ? styles.up : styles.down}`}
                    style={{ height: `${Math.max(6, share * 40)}px` }}
                  />
                )}
              </span>
              <span className={styles.stripLabel} aria-hidden="true">
                {week.gameweek}
              </span>
            </button>
          );
        })}
    </div>
  );
}

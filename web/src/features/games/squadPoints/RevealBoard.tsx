import { useLayoutEffect, useRef, type CSSProperties } from "react";

import { countTo } from "../../../design/countMotion";
import { MOTION_MS } from "../../../design/motion";
import { earnedFor, meterPlace, rungOf } from "./scoring";
import type { SquadPointsCopy } from "./squadPointsCopy";
import styles from "./SquadPoints.module.css";

/**
 * The squad's real total, counted up to from nothing once the shirts have begun to open.
 * With motion turned down, or in a browser that cannot time it, the figure is written at
 * once. The text is written here and not rendered, so the count and React never write the
 * same node.
 */
function ActualFigure({ value }: { value: number }) {
  const figure = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const element = figure.current;
    if (element === null) return undefined;
    const count = countTo(
      element,
      0,
      value,
      (current) => String(Math.round(current)),
      undefined,
      MOTION_MS.data,
    );
    return () => void count?.stop();
  }, [value]);
  return <b ref={figure} className={styles.lit} data-squad-actual />;
}

/**
 * The scoreboard once a guess is locked: the real total beside the guess, the closeness
 * meter with its marker, how far the guess missed with a word for it, and the points it
 * earned.
 */
export function RevealBoard({
  actual,
  guess,
  copy,
}: {
  actual: number;
  guess: number;
  copy: SquadPointsCopy;
}) {
  const miss = Math.abs(guess - actual);
  const rung = rungOf(miss);
  const word = rung === null ? copy.beyond : rung === 0 ? null : copy.rungs[rung - 1]!;
  const marker = { "--at": Math.round(meterPlace(miss) * 1000) / 1000 } as CSSProperties;
  return (
    <section className={styles.board}>
      <div className={styles.versus}>
        <p>
          <span>{copy.actual}</span>
          <ActualFigure value={actual} />
        </p>
        <span className={styles.dot} aria-hidden="true">
          ·
        </span>
        <p>
          <span>{copy.yours}</span>
          <b>{guess}</b>
        </p>
      </div>
      <div className={styles.meter} aria-hidden="true">
        <span style={marker} />
      </div>
      <p className={styles.near} data-squad-verdict>
        <b>{word === null ? copy.exact : copy.missed(miss)}</b>
        {word === null ? null : <span>{` · ${word}`}</span>}
        <em>{copy.earnedPill(earnedFor(miss))}</em>
      </p>
    </section>
  );
}

import { useEffect, useLayoutEffect, useRef } from "react";
import { MOTION_MS } from "../../../design/motion";
import { type BoardMoment } from "../boardMoments";
import styles from "../GoalMoment.module.css";
import { MOMENT_TIMING } from "../goalMomentTiming";
import type { LiveMoment } from "../liveMoments";
import { animate, keepWatching, placeAcross } from "./boardFit";
import type { Copy } from "./copy";
import { lineText, shouted, signed, word } from "./copy";
import { giveBackFocus } from "./focus";

/** A card's LED line: it goes after a while, on a tap or on Escape, and then tells the page. */
export function SmallLine({
  moment,
  copy,
  locale,
  onLanded,
  onDone,
}: {
  moment: LiveMoment;
  copy: Copy;
  locale: string;
  onLanded?: (key: string) => void;
  onDone: () => void;
}) {
  const line = useRef<HTMLDivElement>(null);
  const leaving = useRef<(() => void) | null>(null);
  const done = useRef(onDone);
  const told = useRef(onLanded);
  useEffect(() => {
    done.current = onDone;
    told.current = onLanded;
  });
  useLayoutEffect(() => {
    placeAcross(line.current);
    const unplace = keepWatching(() => placeAcross(line.current));
    animate(
      line.current,
      [
        { transform: "translateY(-8px)", opacity: 0 },
        { transform: "translateY(0)", opacity: 1 },
      ],
      MOTION_MS.ui,
      { fill: "backwards" },
    );
    let gone = false;
    const finish = () => {
      told.current?.(moment.key);
      done.current();
    };
    const leave = () => {
      if (gone) return;
      gone = true;
      clearTimeout(timer);
      const away = animate(line.current, [{ opacity: 1 }, { opacity: 0 }], MOTION_MS.ui);
      if (away === null) finish();
      else away.finished.then(finish, finish);
    };
    leaving.current = leave;
    const timer = setTimeout(leave, MOMENT_TIMING.line);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") leave();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("keydown", onKey);
      unplace();
    };
  }, [moment.key]);
  return (
    <div
      ref={line}
      className={styles.line}
      data-goal-line={moment.kind}
      data-negative={moment.kind === "card" || undefined}
      aria-hidden="true"
      onClick={() => leaving.current?.()}
    >
      <span>{lineText(moment, copy, locale)}</span>
    </div>
  );
}

export function StillLine({
  moments,
  copy,
  locale,
  onDone,
}: {
  moments: BoardMoment[];
  copy: Copy;
  locale: string;
  onDone: () => void;
}) {
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  const line = useRef<HTMLDivElement>(null);
  // Where focus was when the line came: its close button gives it back as the line goes.
  const before = useRef<Element | null>(null);
  const close = useRef(() => {
    giveBackFocus(line.current, before.current);
    done.current();
  });
  useLayoutEffect(() => {
    before.current = document.activeElement;
    const owner = line.current;
    placeAcross(owner);
    const unplace = keepWatching(() => placeAcross(owner));
    const timer = setTimeout(() => close.current(), MOMENT_TIMING.still);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close.current();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("keydown", onKey);
      unplace();
      giveBackFocus(owner, before.current);
    };
  }, []);
  return (
    <div ref={line} className={styles.still} data-goal-still onClick={() => close.current()}>
      <p className={styles.stillText}>
        {moments.map((moment) => (
          <span key={moment.key} data-negative={moment.kind === "card" || undefined}>
            {moment.kind === "substitution"
              ? `${copy.substitution} · ${copy.out} ${moment.out} · ${copy.in} ${moment.in}`
              : `${shouted(moment, copy) === null ? word(moment, copy) : `${shouted(moment, copy)}${moment.count > 1 ? ` ×${moment.count}` : ""}`} · ${moment.name}${
                  moment.multiplier === 0
                    ? ` · ${copy.bench}`
                    : moment.points === null
                      ? ""
                      : ` · ${signed(moment.points, locale)}`
                }`}
          </span>
        ))}
      </p>
      <button
        type="button"
        className={styles.close}
        aria-label={copy.close}
        onClick={(event) => {
          // The line's own tap closes it once.
          event.stopPropagation();
          close.current();
        }}
      >
        <span aria-hidden="true">×</span>
      </button>
    </div>
  );
}

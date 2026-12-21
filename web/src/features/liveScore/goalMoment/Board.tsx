import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MOTION_MS } from "../../../design/motion";
import type { SubstitutionMoment } from "../boardMoments";
import styles from "../GoalMoment.module.css";
import { MOMENT_TIMING } from "../goalMomentTiming";
import type { LiveMoment } from "../liveMoments";
import {
  animate,
  fitLed,
  fitNames,
  fitNowAndOnFonts,
  keepPlaced,
  placeBoard,
  run,
} from "./boardFit";
import type { Copy } from "./copy";
import { shouted, signed, word } from "./copy";
import { giveBackFocus } from "./focus";

export function Board({
  queued,
  copy,
  locale,
  scoring = true,
  onLanded,
  onDone,
}: {
  queued: { moment: LiveMoment; order: string };
  copy: Copy;
  locale: string;
  scoring?: boolean;
  onLanded?: (key: string) => void;
  onDone: () => void;
}) {
  const onLandedRef = useRef(onLanded);
  useEffect(() => {
    onLandedRef.current = onLanded;
  });
  const { moment, order } = queued;
  const big = moment.size === "big";
  const doubled = big && moment.multiplier > 1 && moment.base !== null && moment.points !== null;
  const [digits, setDigits] = useState(() =>
    moment.points === null ? null : signed(doubled ? moment.base! : moment.points, locale),
  );
  const place = useRef<HTMLDivElement>(null);
  const board = useRef<HTMLButtonElement>(null);
  const shout = useRef<HTMLSpanElement>(null);
  const head = useRef<HTMLSpanElement>(null);
  const number = useRef<HTMLSpanElement>(null);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  const leaving = useRef<(() => void) | null>(null);
  const text = shouted(moment, copy) ?? word(moment, copy);

  // The whole shout fits the board at one size before its letters light, and the name its line.
  useLayoutEffect(
    () =>
      fitNowAndOnFonts(() => {
        fitLed(shout.current, head.current, true);
        fitNames(board.current);
      }),
    [text],
  );

  useLayoutEffect(() => {
    // Where focus was when the board rose, to give it back if a tap or a screen reader put it
    // on the board.
    const before = document.activeElement;
    const owner = board.current;
    const timers: ReturnType<typeof setTimeout>[] = [];
    const later = (ms: number, step: () => void) => timers.push(setTimeout(step, ms));
    let gone = false;
    const leave = () => {
      if (gone) return;
      gone = true;
      timers.forEach(clearTimeout);
      giveBackFocus(board.current, before);
      const received = moment.points === null ? null : signed(moment.points, locale);
      if (received !== null) setDigits(received);
      const release = () => onLandedRef.current?.(moment.key);
      // Points that run land on the score, and a stream that brings none (the replay) lets go
      // at once; points that cannot run (the score out of view) land as the board has fallen,
      // as the substitution board's do, so nothing below moves under its fall.
      const ran = scoring && run(number.current, moment.points === 0 ? null : received, release);
      if (!scoring) release();
      const fallen = () => {
        if (scoring && !ran) release();
        done.current();
      };
      const fall = animate(
        board.current,
        [
          { transform: "perspective(700px) rotateX(0deg)", opacity: 1 },
          { transform: "perspective(700px) rotateX(-90deg)", opacity: 0 },
        ],
        MOMENT_TIMING.fall,
      );
      if (fall === null) fallen();
      else fall.finished.then(fallen, fallen);
    };
    leaving.current = leave;
    placeBoard(place.current, board.current);
    const unplace = keepPlaced(place, board, () => {
      fitLed(shout.current, head.current, true);
      fitNames(board.current);
    });
    // Risen, the board and its letters let go of their motion: no 3D turn stays on them.
    animate(
      board.current,
      [
        { transform: "perspective(700px) rotateX(-90deg)", opacity: 0 },
        { transform: "perspective(700px) rotateX(0deg)", opacity: 1 },
      ],
      MOMENT_TIMING.rise,
      { fill: "backwards" },
    );
    shout.current?.querySelectorAll("span").forEach((letter, index) => {
      animate(letter, [{ opacity: 0 }, { opacity: 1 }], MOTION_MS.uiFast, {
        delay: MOMENT_TIMING.rise * 0.75 + index * MOMENT_TIMING.letter,
        easing: "linear",
        fill: "backwards",
      });
    });
    let hold = moment.kind === "goal" ? MOMENT_TIMING.holdGoal : MOMENT_TIMING.holdAssist;
    if (doubled) {
      // The goal's points, then the armband, then what the member receives.
      later(MOMENT_TIMING.rise + MOTION_MS.data, () => setDigits(`×${moment.multiplier}`));
      later(MOMENT_TIMING.rise + MOTION_MS.data * 3, () =>
        setDigits(signed(moment.points!, locale)),
      );
      hold += MOTION_MS.data;
    }
    later(MOMENT_TIMING.rise + hold, leave);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") leave();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      timers.forEach(clearTimeout);
      document.removeEventListener("keydown", onKey);
      unplace();
      // Taken down unplayed (a panel opened, the stream changed): focus does not fall with it.
      giveBackFocus(owner, before);
    };
  }, [big, doubled, locale, moment, scoring]);

  // Each change of the digits pops them once.
  useEffect(() => {
    animate(
      number.current,
      [
        { transform: "scale(1)" },
        { transform: "scale(1.14)", offset: 0.5 },
        { transform: "scale(1)" },
      ],
      MOTION_MS.data,
      { fill: "none" },
    );
  }, [digits]);

  return (
    <div ref={place} className={styles.place} data-size={moment.size}>
      <button
        ref={board}
        type="button"
        className={styles.board}
        tabIndex={-1}
        onMouseDown={(event) => event.preventDefault()}
        aria-label={copy.close}
        data-goal-board={moment.kind}
        onClick={() => leaving.current?.()}
      >
        <span ref={head} className={styles.head}>
          <span ref={shout} className={styles.shout} data-long={text.length > 4 || undefined}>
            {shouted(moment, copy) === null
              ? text
              : [...text].map((letter, index) => <span key={index}>{letter}</span>)}
          </span>
          {order || moment.count > 1 ? (
            <span className={styles.order}>
              {[moment.count > 1 ? `×${moment.count}` : "", order].filter(Boolean).join(" · ")}
            </span>
          ) : null}
        </span>
        <span className={styles.panel}>
          <span className={styles.name} data-board-name>
            {moment.name}
            {moment.multiplier >= 2 ? (
              <span className={styles.captain} data-board-chip>
                C
              </span>
            ) : null}
          </span>
          <span className={styles.meta}>
            {moment.team} · {copy.positions[moment.position]}
          </span>
        </span>
        {digits === null ? null : (
          <span ref={number} className={styles.digits} data-goal-points>
            {digits}
          </span>
        )}
      </button>
    </div>
  );
}

/**
 * The fourth official's board as it is meant: DEĞİŞİKLİK in LED letters, the starter going off on
 * the red panel and the reserve coming on on the green one. It rises, stays a step less than a
 * goal's board and goes down by itself, or at once on a tap or Escape. Once it has gone the
 * page is told (`onLanded`), so the live card takes the read that brought it.
 */
export function SubstitutionBoard({
  moment,
  copy,
  onLanded,
  onDone,
}: {
  moment: SubstitutionMoment;
  copy: Copy;
  onLanded?: (key: string) => void;
  onDone: () => void;
}) {
  const place = useRef<HTMLDivElement>(null);
  const board = useRef<HTMLButtonElement>(null);
  const word = useRef<HTMLSpanElement>(null);
  const head = useRef<HTMLSpanElement>(null);
  const done = useRef(onDone);
  const told = useRef(onLanded);
  useEffect(() => {
    done.current = onDone;
    told.current = onLanded;
  });
  const leaving = useRef<(() => void) | null>(null);
  useLayoutEffect(
    () =>
      fitNowAndOnFonts(() => {
        fitLed(word.current, head.current, false);
        fitNames(board.current);
      }),
    [copy.substitution],
  );
  useLayoutEffect(() => {
    const before = document.activeElement;
    const owner = board.current;
    let gone = false;
    const finish = () => {
      told.current?.(moment.key);
      done.current();
    };
    const leave = () => {
      if (gone) return;
      gone = true;
      clearTimeout(timer);
      giveBackFocus(board.current, before);
      const fall = animate(
        board.current,
        [
          { transform: "perspective(700px) rotateX(0deg)", opacity: 1 },
          { transform: "perspective(700px) rotateX(-90deg)", opacity: 0 },
        ],
        MOMENT_TIMING.fall,
      );
      if (fall === null) finish();
      else fall.finished.then(finish, finish);
    };
    leaving.current = leave;
    placeBoard(place.current, board.current);
    const unplace = keepPlaced(place, board, () => {
      fitLed(word.current, head.current, false);
      fitNames(board.current);
    });
    animate(
      board.current,
      [
        { transform: "perspective(700px) rotateX(-90deg)", opacity: 0 },
        { transform: "perspective(700px) rotateX(0deg)", opacity: 1 },
      ],
      MOMENT_TIMING.rise,
      { fill: "backwards" },
    );
    const timer = setTimeout(leave, MOMENT_TIMING.rise + MOMENT_TIMING.holdAssist);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") leave();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("keydown", onKey);
      unplace();
      giveBackFocus(owner, before);
    };
  }, [moment.key]);
  return (
    <div ref={place} className={styles.place} data-size="big">
      <button
        ref={board}
        type="button"
        className={`${styles.board} ${styles.swap}`}
        tabIndex={-1}
        onMouseDown={(event) => event.preventDefault()}
        aria-label={copy.close}
        data-goal-board="substitution"
        onClick={() => leaving.current?.()}
      >
        <span ref={head} className={styles.head}>
          <span ref={word} className={styles.shout} data-long="">
            {copy.substitution}
          </span>
        </span>
        <span className={`${styles.panel} ${styles.off}`}>
          <span className={styles.side}>{copy.out}</span>
          <span className={styles.name} data-board-name>
            {moment.out}
          </span>
        </span>
        <span className={styles.panel}>
          <span className={styles.side}>{copy.in}</span>
          <span className={styles.name} data-board-name>
            {moment.in}
          </span>
        </span>
      </button>
    </div>
  );
}

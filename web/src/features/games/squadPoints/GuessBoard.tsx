import { useId, type CSSProperties } from "react";

import type { SquadPointsCopy } from "./squadPointsCopy";
import styles from "./SquadPoints.module.css";
import { GUESS_MAX, GUESS_MIN } from "./squadRules";

/**
 * The scoreboard a guess is made on: the question, the guess in lit digits between a minus
 * and a plus button, the slider under them with its two ends and its middle, and the button
 * that locks the guess. The slider is the browser's own range control, so a finger, a mouse
 * and the arrow keys all move it; Enter on it locks the guess.
 */
export function GuessBoard({
  gameweek,
  guess,
  onSet,
  onNudge,
  onLock,
  copy,
}: {
  gameweek: number;
  guess: number;
  onSet: (value: number) => void;
  onNudge: (by: number) => void;
  onLock: () => void;
  copy: SquadPointsCopy;
}) {
  const question = useId();
  const filled = (guess - GUESS_MIN) / (GUESS_MAX - GUESS_MIN);
  return (
    <>
      <section className={styles.board}>
        <p id={question} className={styles.question}>
          {copy.ask(gameweek)}
        </p>
        <div className={styles.dial}>
          <button
            type="button"
            className={styles.step}
            aria-label={copy.fewer}
            onClick={() => onNudge(-1)}
          >
            <span aria-hidden="true">−</span>
          </button>
          <p className={styles.led} data-squad-guess>
            <b>{guess}</b>
            <span>{copy.unit}</span>
          </p>
          <button
            type="button"
            className={styles.step}
            aria-label={copy.more}
            onClick={() => onNudge(1)}
          >
            <span aria-hidden="true">+</span>
          </button>
        </div>
        <input
          type="range"
          className={styles.slider}
          min={GUESS_MIN}
          max={GUESS_MAX}
          step={1}
          value={guess}
          aria-labelledby={question}
          aria-valuetext={copy.guessValue(guess)}
          style={{ "--filled": filled } as CSSProperties}
          onChange={(event) => onSet(Number(event.target.value))}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.repeat) return;
            event.preventDefault();
            onLock();
          }}
        />
        <p className={styles.ends} aria-hidden="true">
          <span>{GUESS_MIN}</span>
          <span>{(GUESS_MIN + GUESS_MAX) / 2}</span>
          <span>{GUESS_MAX}</span>
        </p>
      </section>
      <button type="button" className={styles.go} onClick={onLock}>
        {copy.lock}
      </button>
    </>
  );
}

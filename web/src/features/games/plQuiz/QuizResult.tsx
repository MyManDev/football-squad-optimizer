import { useEffect, useRef, useState } from "react";

import type { GamesCopy } from "../gamesCopy";
import styles from "./PlQuiz.module.css";
import { QuizSteps } from "./QuizSteps";
import { RANKS, rankOf } from "./rank";
import type { Outcome } from "./roundState";
import { shareResult, type ShareBrowser } from "./shareResult";

/** How long the share button says the result was copied, in milliseconds. */
const COPIED_SHOWN_MS = 2000;

/**
 * The round's result: the score on a board with the title it earns, the ten segments, the
 * best score, the ladder of titles with the reached one marked, and the ways on: another
 * round, or the result shared. A game may add a line to the board and a way on of its own.
 */
export function QuizResult({
  outcomes,
  best,
  copy,
  shareText,
  note,
  leave,
  onReplay,
  browser,
}: {
  outcomes: readonly Outcome[];
  /** The best score on this device, this round's included. */
  best: number;
  copy: GamesCopy;
  /** The line a shared result is, in the game's own words. */
  shareText: (score: number, total: number, rank: string) => string;
  /** A line under the board's tag, such as the category the round was played in. */
  note?: string;
  /** A second way on, such as back to the categories. */
  leave?: { label: string; onLeave: () => void };
  onReplay: () => void;
  /** The browser's sharing, handed in by a test; the real one otherwise. */
  browser?: ShareBrowser;
}) {
  const total = outcomes.length;
  const score = outcomes.filter((outcome) => outcome === "right").length;
  const rank = rankOf(score);
  const [copied, setCopied] = useState(false);
  const figure = useRef<HTMLParagraphElement>(null);

  // The result takes the place of the last question: focus goes to the score, at the top.
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
    figure.current?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), COPIED_SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const share = () => {
    void shareResult(shareText(score, total, copy.ranks[rank]), browser).then((outcome) => {
      if (outcome === "copied") setCopied(true);
    });
  };

  return (
    <>
      <section className={styles.final}>
        <span className={styles.tag}>{copy.fullTime}</span>
        {note === undefined ? null : <p className={styles.note}>{note}</p>}
        <p ref={figure} tabIndex={-1} className={styles.big} data-quiz-score>
          {score}
          <i>/{total}</i>
        </p>
        <p className={styles.rank}>
          {rank === "captain" ? (
            <span className={styles.armband} aria-hidden="true">
              C
            </span>
          ) : null}
          {copy.ranks[rank]}
        </p>
        <QuizSteps total={total} outcomes={outcomes} open={null} copy={copy} />
        <p className={styles.best}>
          {copy.best}{" "}
          <b>
            {best}/{total}
          </b>
        </p>
      </section>
      <ul className={styles.ladder}>
        {RANKS.map(({ key, from, to }) => (
          <li key={key} aria-current={key === rank ? "true" : undefined}>
            <b>
              {from}-{to}
            </b>
            {copy.ranks[key]}
          </li>
        ))}
      </ul>
      <button type="button" className={styles.again} onClick={onReplay}>
        {copy.playAgain}
      </button>
      {leave === undefined ? null : (
        <button type="button" className={styles.share} onClick={leave.onLeave}>
          {leave.label}
        </button>
      )}
      <button type="button" className={styles.share} onClick={share}>
        {copied ? copy.copied : copy.share}
      </button>
      <p className="visually-hidden" role="status">
        {copied ? copy.copied : ""}
      </p>
    </>
  );
}

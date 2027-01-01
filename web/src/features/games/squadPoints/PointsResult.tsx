import { useEffect, useRef, useState } from "react";

import type { GamesCopy } from "../gamesCopy";
import quiz from "../plQuiz/PlQuiz.module.css";
import { shareResult, type ShareBrowser } from "../plQuiz/shareResult";
import { earnedFor, missOf, squadTotal, type RoundTotals, type Verdict } from "./scoring";
import { shareLine } from "./shareText";
import type { Squad } from "./squadBank";
import type { SquadPointsCopy } from "./squadPointsCopy";
import styles from "./PointsResult.module.css";

/** How long the share button says the result was copied, in milliseconds. */
const COPIED_SHOWN_MS = 2000;

/**
 * The round's result: the points earned over the most a round can bring on a board, a square
 * a squad in its colour with the points it earned, the average miss, then each squad's real
 * total beside the guess, and the two ways on: another round, or the result shared.
 */
export function PointsResult({
  squads,
  guesses,
  totals,
  verdicts,
  games,
  copy,
  locale,
  onReplay,
  browser,
}: {
  squads: readonly Squad[];
  guesses: readonly number[];
  totals: RoundTotals;
  verdicts: readonly Verdict[];
  games: GamesCopy;
  copy: SquadPointsCopy;
  locale: string;
  onReplay: () => void;
  /** The browser's sharing, handed in by a test; the real one otherwise. */
  browser?: ShareBrowser;
}) {
  const [copied, setCopied] = useState(false);
  const figure = useRef<HTMLParagraphElement>(null);

  // The result takes the place of the last squad: focus goes to the score, at the top.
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
    const text = shareLine(copy.shareName, totals.total, totals.best, verdicts);
    void shareResult(text, browser).then((outcome) => {
      if (outcome === "copied") setCopied(true);
    });
  };

  const average = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(
    totals.averageMiss,
  );

  return (
    <>
      <section className={quiz.final}>
        <span className={quiz.tag}>{games.fullTime}</span>
        <p ref={figure} tabIndex={-1} className={styles.total} data-squad-score>
          {totals.total}
          <i>/{totals.best}</i>
        </p>
        <ol className={styles.squares} aria-label={games.progress}>
          {verdicts.map((verdict, index) => (
            <li key={index} data-step={verdict}>
              <span className="visually-hidden">
                {index + 1}: {copy.steps[verdict]},{" "}
              </span>
              {copy.earnedPill(earnedFor(missOf(squads[index]!, guesses[index]!)))}
            </li>
          ))}
        </ol>
        <p className={styles.average}>{copy.averageMiss(average)}</p>
      </section>
      <ol className={styles.recap} aria-label={copy.recapLabel}>
        {squads.map((squad, index) => (
          <li key={squad.id} data-step={verdicts[index]}>
            <span>{copy.gameweek(squad.gw)}</span>
            <span>
              {copy.actual} <b>{squadTotal(squad)}</b>
              {" · "}
              {copy.yours} <b>{guesses[index]}</b>
            </span>
          </li>
        ))}
      </ol>
      <button type="button" className={quiz.again} onClick={onReplay}>
        {games.playAgain}
      </button>
      <button type="button" className={quiz.share} onClick={share}>
        {copied ? games.copied : games.share}
      </button>
      <p className="visually-hidden" role="status">
        {copied ? games.copied : ""}
      </p>
    </>
  );
}

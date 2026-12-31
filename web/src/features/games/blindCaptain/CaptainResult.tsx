import { useEffect, useRef, useState } from "react";

import type { GamesCopy } from "../gamesCopy";
import quiz from "../plQuiz/PlQuiz.module.css";
import { shareResult, type ShareBrowser } from "../plQuiz/shareResult";
import type { BlindCaptainCopy } from "./blindCaptainCopy";
import styles from "./BlindCaptain.module.css";
import { CaptainSteps } from "./CaptainSteps";
import type { RoundTotals, Verdict } from "./scoring";
import { shareLine } from "./shareText";

/** How long the share button says the result was copied, in milliseconds. */
const COPIED_SHOWN_MS = 2000;

/**
 * The round's result: the captain's points over the most they could have been on a board,
 * the five segments, the three totals side by side (the visitor's picks, the best pick
 * every time, recent form every time), and the two ways on: another round, or the result
 * shared.
 */
export function CaptainResult({
  totals,
  verdicts,
  games,
  copy,
  onReplay,
  browser,
}: {
  totals: RoundTotals;
  verdicts: readonly Verdict[];
  games: GamesCopy;
  copy: BlindCaptainCopy;
  onReplay: () => void;
  /** The browser's sharing, handed in by a test; the real one otherwise. */
  browser?: ShareBrowser;
}) {
  const [copied, setCopied] = useState(false);
  const figure = useRef<HTMLParagraphElement>(null);

  // The result takes the place of the last card: focus goes to the score, at the top.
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
    const text = shareLine(games.captainName, totals.total, totals.perfect, verdicts);
    void shareResult(text, browser).then((outcome) => {
      if (outcome === "copied") setCopied(true);
    });
  };

  return (
    <>
      <section className={quiz.final}>
        <span className={quiz.tag}>{games.fullTime}</span>
        <p ref={figure} tabIndex={-1} className={styles.total} data-captain-score>
          {totals.total}
          <i>/{totals.perfect}</i>
        </p>
        <CaptainSteps
          total={verdicts.length}
          verdicts={verdicts}
          open={null}
          label={games.progress}
          copy={copy}
        />
      </section>
      <ul className={styles.sums}>
        <li data-own>
          {copy.yourPicks}
          <b>{totals.total}</b>
        </li>
        <li>
          {copy.alwaysBest}
          <b>{totals.perfect}</b>
        </li>
        <li>
          {copy.alwaysForm}
          <b>{totals.form}</b>
        </li>
      </ul>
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

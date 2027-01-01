import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { useLanguage } from "../../i18n/context";
import {
  BLIND_CAPTAIN_ADDRESS,
  HOW_MANY_POINTS_ADDRESS,
  PL_HISTORY_ADDRESS,
  PL_QUIZ_ADDRESS,
} from "../../lib/leagueAddresses";
import { GAMES_COPY } from "./gamesCopy";
import styles from "./GamesPage.module.css";
import { ROUND_SIZE } from "./plQuiz/quizRules";
import { readBest } from "./plQuiz/quizStorage";

/** How many locked cards stand for the games still to come. */
const LOCKED_CARDS = 2;

/** A closed padlock, in the corner of a game that is not open yet. */
function LockIcon() {
  return (
    <svg className={styles.lock} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d="M7 11V8a5 5 0 0 1 10 0v3" />
      <rect x="5" y="11" width="14" height="10" rx="2" />
    </svg>
  );
}

/**
 * One open game on its board: its name and the way in. The
 * link is named after the game it starts, where the page prints the one word on each board.
 */
function GameBoard({
  id,
  mark,
  tag,
  name,
  to,
  start,
  children,
}: {
  id: string;
  /** The large character that stands behind the board's words. */
  mark: string;
  tag: string;
  name: string;
  to: string;
  start: string;
  children?: ReactNode;
}) {
  return (
    <section className={styles.game} aria-labelledby={id} data-mark={mark}>
      <span className={styles.tag}>{tag}</span>
      <h2 id={id} className={styles.name}>
        {name}
      </h2>
      {children}
      <Link to={to} className={styles.start} aria-label={`${start}: ${name}`}>
        {start}
      </Link>
    </section>
  );
}

/**
 * The games page: PL QUIZ on its board, with the visitor's best score once they have one,
 * Kör Kaptan on the second board, PL TARİHİ on the third, KAÇ PUAN? on the fourth, and the
 * locked cards of the games to come. The boards stand one under another on a phone and two
 * abreast where the page has the width. It needs no league and no member, and reads nothing
 * but this device's own best score.
 */
export function GamesPage() {
  const { language } = useLanguage();
  const copy = GAMES_COPY[language];
  const [best] = useState(readBest);
  return (
    <section className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{copy.title}</h1>
        <p className={styles.lede}>{copy.lede}</p>
      </header>
      <div className={styles.games}>
        <GameBoard
          id="games-pl-quiz"
          mark="?"
          tag={copy.newTag}
          name={copy.quizName}
          to={PL_QUIZ_ADDRESS}
          start={copy.start}
        >
          {best !== null ? (
            <p className={styles.best}>
              {copy.best}{" "}
              <b>
                {best}/{ROUND_SIZE}
              </b>
            </p>
          ) : null}
        </GameBoard>
        <GameBoard
          id="games-blind-captain"
          mark="C"
          tag={copy.newTag}
          name={copy.captainName}
          to={BLIND_CAPTAIN_ADDRESS}
          start={copy.start}
        />
        <GameBoard
          id="games-pl-history"
          mark="92"
          tag={copy.newTag}
          name={copy.historyName}
          to={PL_HISTORY_ADDRESS}
          start={copy.start}
        />
        <GameBoard
          id="games-how-many-points"
          mark="11"
          tag={copy.newTag}
          name={copy.pointsName}
          to={HOW_MANY_POINTS_ADDRESS}
          start={copy.start}
        />
      </div>
      <h2 className={styles.soonTitle}>{copy.soon}</h2>
      <ul className={styles.soon}>
        {Array.from({ length: LOCKED_CARDS }, (_, index) => (
          <li key={index}>
            <LockIcon />
            <span className="visually-hidden">{copy.locked}</span>
            <b aria-hidden="true">?</b>
            <span>{copy.newGame}</span>
          </li>
        ))}
      </ul>
      <p className={styles.coming}>{copy.comingLine}</p>
    </section>
  );
}

import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import { useLanguage } from "../../i18n/context";
import {
  BLIND_CAPTAIN_ADDRESS,
  HOW_MANY_POINTS_ADDRESS,
  PL_HISTORY_ADDRESS,
  PL_QUIZ_ADDRESS,
} from "../../lib/leagueAddresses";
import { CARD_COUNT, CARD_SEASON } from "./blindCaptain/bankInfo";
import {
  CANDIDATE_COUNT,
  CAPTAIN_MULTIPLIER,
  ROUND_SIZE as CAPTAIN_ROUND_SIZE,
} from "./blindCaptain/captainRules";
import { GAMES_COPY } from "./gamesCopy";
import styles from "./GamesPage.module.css";
import { HISTORY_QUESTION_COUNT } from "./plHistory/bankInfo";
import { HISTORY_CATEGORIES } from "./plHistory/historyRules";
import { BANK_QUESTION_COUNT, BANK_SEASON } from "./plQuiz/bankInfo";
import { QUESTION_FORMATS, QUESTION_SECONDS, ROUND_SIZE } from "./plQuiz/quizRules";
import { readBest } from "./plQuiz/quizStorage";
import { SQUAD_COUNT, SQUAD_SEASON } from "./squadPoints/bankInfo";
import { ROUND_BEST, ROUND_SIZE as SQUAD_ROUND_SIZE, SQUAD_SIZE } from "./squadPoints/squadRules";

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
 * One open game on its board: its name, one sentence, three figures and the way in. The
 * link is named after the game it starts, where the page prints the one word on each board.
 */
function GameBoard({
  id,
  mark,
  low = false,
  tag,
  name,
  line,
  stats,
  to,
  start,
  children,
}: {
  id: string;
  /** The large character that stands behind the board's words. */
  mark: string;
  /** The character stands under the name, for a name that fills its line. */
  low?: boolean;
  tag: string;
  name: string;
  line: string;
  stats: readonly (readonly [figure: number, label: string])[];
  to: string;
  start: string;
  children?: ReactNode;
}) {
  return (
    <section
      className={styles.game}
      aria-labelledby={id}
      data-mark={mark}
      data-mark-low={low ? "" : undefined}
    >
      <span className={styles.tag}>{tag}</span>
      <h2 id={id} className={styles.name}>
        {name}
      </h2>
      <p className={styles.line}>{line}</p>
      <ul className={styles.stats}>
        {stats.map(([figure, label]) => (
          <li key={label}>
            <b>{figure}</b>
            {label}
          </li>
        ))}
      </ul>
      {children}
      <Link to={to} className={styles.start} aria-label={`${start}: ${name}`}>
        {start}
      </Link>
    </section>
  );
}

/**
 * The games page: PL QUIZ on its board, with the visitor's best score once they have one,
 * Kör Kaptan on the board under it, PL TARİHİ on the third, KAÇ PUAN? on the fourth, and the
 * locked cards of the games to come. It needs no league and no member, and reads nothing but this device's own
 * best score.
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
      <GameBoard
        id="games-pl-quiz"
        mark="?"
        tag={copy.newTag}
        name={copy.quizName}
        line={copy.quizLine(BANK_SEASON, BANK_QUESTION_COUNT)}
        stats={[
          [ROUND_SIZE, copy.statQuestions],
          [QUESTION_FORMATS.length, copy.statFormats],
          [QUESTION_SECONDS, copy.statSeconds],
        ]}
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
        line={copy.captainLine(CARD_SEASON, CARD_COUNT)}
        stats={[
          [CAPTAIN_ROUND_SIZE, copy.statCards],
          [CANDIDATE_COUNT, copy.statCandidates],
          [CAPTAIN_MULTIPLIER, copy.statCaptain],
        ]}
        to={BLIND_CAPTAIN_ADDRESS}
        start={copy.start}
      />
      <GameBoard
        id="games-pl-history"
        mark="92"
        tag={copy.newTag}
        name={copy.historyName}
        line={copy.historyLine(HISTORY_QUESTION_COUNT, HISTORY_CATEGORIES.length)}
        stats={[
          [HISTORY_QUESTION_COUNT, copy.statQuestions],
          [HISTORY_CATEGORIES.length, copy.statCategories],
          [ROUND_SIZE, copy.statRound],
        ]}
        to={PL_HISTORY_ADDRESS}
        start={copy.start}
      />
      <GameBoard
        id="games-how-many-points"
        mark="11"
        low
        tag={copy.newTag}
        name={copy.pointsName}
        line={copy.pointsLine(SQUAD_SEASON, SQUAD_COUNT)}
        stats={[
          [SQUAD_ROUND_SIZE, copy.statSquads],
          [SQUAD_SIZE, copy.statPlayers],
          [ROUND_BEST, copy.statPoints],
        ]}
        to={HOW_MANY_POINTS_ADDRESS}
        start={copy.start}
      />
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

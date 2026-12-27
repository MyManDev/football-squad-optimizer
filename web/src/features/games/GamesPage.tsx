import { useState } from "react";
import { Link } from "react-router";

import { useLanguage } from "../../i18n/context";
import { PL_QUIZ_ADDRESS } from "../../lib/leagueAddresses";
import { GAMES_COPY } from "./gamesCopy";
import styles from "./GamesPage.module.css";
import { BANK_QUESTION_COUNT, BANK_SEASON } from "./plQuiz/bankInfo";
import { QUESTION_FORMATS, QUESTION_SECONDS, ROUND_SIZE } from "./plQuiz/quizRules";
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
 * The games page: PL QUIZ on its board, with the visitor's best score once they have one, and
 * the locked cards of the games to come. It needs no league and no member, and reads nothing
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
      <section className={styles.game} aria-labelledby="games-pl-quiz">
        <span className={styles.tag}>{copy.newTag}</span>
        <h2 id="games-pl-quiz" className={styles.name}>
          {copy.quizName}
        </h2>
        <p className={styles.line}>{copy.quizLine(BANK_SEASON, BANK_QUESTION_COUNT)}</p>
        <ul className={styles.stats}>
          <li>
            <b>{ROUND_SIZE}</b>
            {copy.statQuestions}
          </li>
          <li>
            <b>{QUESTION_FORMATS.length}</b>
            {copy.statFormats}
          </li>
          <li>
            <b>{QUESTION_SECONDS}</b>
            {copy.statSeconds}
          </li>
        </ul>
        {best !== null ? (
          <p className={styles.best}>
            {copy.best}{" "}
            <b>
              {best}/{ROUND_SIZE}
            </b>
          </p>
        ) : null}
        <Link to={PL_QUIZ_ADDRESS} className={styles.start}>
          {copy.start}
        </Link>
      </section>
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

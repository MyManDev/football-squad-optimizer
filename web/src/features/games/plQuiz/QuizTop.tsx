import { Link } from "react-router";

import { GAMES_ADDRESS } from "../../../lib/leagueAddresses";
import type { GamesCopy } from "../gamesCopy";
import styles from "./PlQuiz.module.css";

/** The quiz's top row: the way back to the games, its name, and the right answers so far. */
export function QuizTop({ score, copy }: { score: number; copy: GamesCopy }) {
  return (
    <div className={styles.top}>
      <Link to={GAMES_ADDRESS} className={styles.back}>
        <span aria-hidden="true">‹</span>
        {copy.back}
      </Link>
      <h1 className={styles.name}>{copy.quizName}</h1>
      <span className={styles.score}>{copy.rightCount(score)}</span>
    </div>
  );
}

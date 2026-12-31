import { Link } from "react-router";

import { GAMES_ADDRESS } from "../../../lib/leagueAddresses";
import type { GamesCopy } from "../gamesCopy";
import styles from "./PlQuiz.module.css";

/**
 * A quiz game's top row: the way back to the games, the game's name, and the right answers
 * so far. Before a round has started there is no score, and its place stays empty.
 */
export function QuizTop({
  name,
  score,
  copy,
}: {
  name: string;
  score: number | null;
  copy: GamesCopy;
}) {
  return (
    <div className={styles.top}>
      <Link to={GAMES_ADDRESS} className={styles.back}>
        <span aria-hidden="true">‹</span>
        {copy.back}
      </Link>
      <h1 className={styles.name}>{name}</h1>
      <span className={styles.score}>{score === null ? null : copy.rightCount(score)}</span>
    </div>
  );
}

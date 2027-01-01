import { useEffect, useRef } from "react";

import type { GamesCopy } from "../gamesCopy";
import quiz from "../plQuiz/PlQuiz.module.css";
import { ROUND_SIZE } from "../plQuiz/quizRules";
import { QuizTop } from "../plQuiz/QuizTop";
import { HISTORY_CATEGORIES, MIXED, type HistoryCategory, type HistoryPick } from "./historyRules";
import styles from "./PlHistory.module.css";
import type { PlHistoryCopy } from "./plHistoryCopy";

/**
 * The game's first screen: the bank's size on a board, the six categories as tiles with how
 * many questions each holds, and the mixed round under them. Every way in is a button. A
 * visitor who comes back here from a result finds focus on the screen's question, at the
 * top; one who has just opened the page is left where the site put them.
 */
export function CategoryScreen({
  counts,
  returned,
  copy,
  games,
  onPick,
}: {
  /** How many questions the loaded bank holds in each category. */
  counts: Record<HistoryCategory, number>;
  /** The visitor came back from a round, and did not just open the page. */
  returned: boolean;
  copy: PlHistoryCopy;
  games: GamesCopy;
  onPick: (pick: HistoryPick) => void;
}) {
  const ask = useRef<HTMLHeadingElement>(null);
  const total = HISTORY_CATEGORIES.reduce((sum, category) => sum + counts[category], 0);

  useEffect(() => {
    if (!returned) return;
    window.scrollTo({ top: 0, behavior: "instant" });
    ask.current?.focus({ preventScroll: true });
  }, [returned]);

  return (
    <div className={quiz.page}>
      <QuizTop name={games.historyName} score={null} copy={games} />
      <section className={`${quiz.board} ${styles.intro}`}>
        <div className={quiz.boardHead}>
          <span className={`${quiz.tag} ${styles.since}`}>{copy.since}</span>
          <p className={styles.total}>
            <span className={quiz.led}>
              {total} <small>{copy.questionsWord}</small>
            </span>
          </p>
        </div>
        <p className={styles.lede}>{copy.lede}</p>
      </section>
      <h2 ref={ask} tabIndex={-1} className={styles.ask}>
        {copy.pickCategory}
      </h2>
      <ul className={styles.tiles}>
        {HISTORY_CATEGORIES.map((category) => (
          <li key={category}>
            <button
              type="button"
              className={styles.tile}
              data-history-category={category}
              onClick={() => onPick(category)}
            >
              <b>{copy.categories[category].name}</b>
              <span>{copy.categories[category].line}</span>
              <em>{copy.questionCount(counts[category])}</em>
            </button>
          </li>
        ))}
      </ul>
      <button
        type="button"
        className={styles.mixed}
        data-history-category={MIXED}
        onClick={() => onPick(MIXED)}
      >
        <b>{copy.mixed}</b>
        <small>{copy.mixedLine(ROUND_SIZE)}</small>
      </button>
    </div>
  );
}

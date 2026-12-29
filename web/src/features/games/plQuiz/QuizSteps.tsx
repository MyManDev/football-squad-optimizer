import type { GamesCopy } from "../gamesCopy";
import styles from "./PlQuiz.module.css";
import type { Outcome } from "./roundState";

/**
 * The round as ten segments: green for a right answer, red for a wrong one, dark for the
 * question that is open. Each answered segment says its number and outcome to assistive
 * technology, where the page shows a colour.
 */
export function QuizSteps({
  total,
  outcomes,
  open,
  copy,
}: {
  total: number;
  outcomes: readonly Outcome[];
  /** The open question's place, or null when no question is open (the result). */
  open: number | null;
  copy: GamesCopy;
}) {
  return (
    <ol className={styles.steps} aria-label={copy.progress}>
      {Array.from({ length: total }, (_, index) => {
        const outcome = outcomes[index];
        return (
          <li key={index} data-step={outcome ?? (index === open ? "now" : "ahead")}>
            {outcome !== undefined ? (
              <span className="visually-hidden">
                {index + 1}: {outcome === "right" ? copy.stepRight : copy.stepWrong}
              </span>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

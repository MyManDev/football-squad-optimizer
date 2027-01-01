import type { Verdict } from "./scoring";
import type { SquadPointsCopy } from "./squadPointsCopy";
import styles from "./SquadPoints.module.css";

/**
 * The round as five segments: green for a close guess, amber for a near one, red for a far
 * one, dark for the squad that is open. Each played segment says its number and outcome to
 * assistive technology, where the page shows a colour.
 */
export function PointsSteps({
  total,
  verdicts,
  open,
  label,
  copy,
}: {
  total: number;
  verdicts: readonly Verdict[];
  /** The open squad's place, or null when no squad is open (the result). */
  open: number | null;
  /** The list's name: the games' word for a round's progress. */
  label: string;
  copy: SquadPointsCopy;
}) {
  return (
    <ol className={styles.steps} aria-label={label}>
      {Array.from({ length: total }, (_, index) => {
        const verdict = verdicts[index];
        return (
          <li key={index} data-step={verdict ?? (index === open ? "now" : "ahead")}>
            {verdict !== undefined ? (
              <span className="visually-hidden">
                {index + 1}: {copy.steps[verdict]}
              </span>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

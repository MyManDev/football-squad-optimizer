import type { BlindCaptainCopy } from "./blindCaptainCopy";
import styles from "./BlindCaptain.module.css";
import type { Verdict } from "./scoring";

/**
 * The round as five segments: green for the best pick, amber for a near miss, red for a
 * miss, dark for the card that is open. Each played segment says its number and outcome to
 * assistive technology, where the page shows a colour.
 */
export function CaptainSteps({
  total,
  verdicts,
  open,
  label,
  copy,
}: {
  total: number;
  verdicts: readonly Verdict[];
  /** The open card's place, or null when no card is open (the result). */
  open: number | null;
  /** The list's name: the games' word for a round's progress. */
  label: string;
  copy: BlindCaptainCopy;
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

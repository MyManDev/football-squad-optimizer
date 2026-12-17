import { useLanguage } from "../../../i18n/context";
import { CHIP_NAMES, type ChipName } from "../chipShape";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import styles from "./ChipBoxes.module.css";

/** The letters the game's players call the chips by. */
const LETTERS: Record<ChipName, string> = {
  wildcard: "WC",
  freehit: "FH",
  bboost: "BB",
  "3xc": "TC",
};

/**
 * The chips a team has left, as small plates in the game's order. In a column of their own a
 * chip already played keeps an empty place, so each chip stands under itself from row to row;
 * on a phone, beside the manager's name, only the ones left are drawn.
 */
export function ChipBoxes({
  left,
  places = false,
}: {
  left: readonly ChipName[];
  places?: boolean;
}) {
  const { language, messages } = useLanguage();
  const names = messages.leagueMembers.chipNames;
  if (left.length === 0 && !places) return null;
  return (
    <span className={styles.boxes}>
      {CHIP_NAMES.filter((chip) => places || left.includes(chip)).map((chip) => (
        <span
          key={chip}
          className={styles.box}
          data-left={left.includes(chip) || undefined}
          aria-hidden="true"
        >
          {left.includes(chip) ? LETTERS[chip] : null}
        </span>
      ))}
      <span className="visually-hidden">
        {left.length === 0
          ? CHIP_CALENDAR_COPY[language].noneLeft
          : left.map((chip) => names[chip] ?? chip).join(", ")}
      </span>
    </span>
  );
}

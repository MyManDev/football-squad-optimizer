/**
 * What narrows a list of players: the position, as radios, and a search by name. Lig Röntgeni's
 * lists draw it over their rows and hand in the page's own words.
 */

import { useLanguage } from "../../../i18n/context";
import { FixtureChoice } from "../../fixtures/FixtureChoice";
import styles from "./PlayerListControls.module.css";
import { POSITIONS, type PositionChoice } from "./positions";

export function PlayerListControls({
  name,
  copy,
  position,
  onPosition,
  sought,
  onSought,
}: {
  /** The radio group's name, its own on every list. */
  name: string;
  copy: { positionLegend: string; allPositions: string; search: string };
  position: PositionChoice;
  onPosition: (next: PositionChoice) => void;
  /** The text typed in the search. */
  sought: string;
  onSought: (next: string) => void;
}) {
  const { messages } = useLanguage();
  return (
    <div className={styles.controls}>
      <FixtureChoice<PositionChoice>
        legend={copy.positionLegend}
        name={name}
        options={[
          { value: "all", label: copy.allPositions },
          ...POSITIONS.map((code) => ({
            value: code,
            label: messages.positionCodes[code],
            title: messages.positions[code],
          })),
        ]}
        value={position}
        onChange={onPosition}
      />
      <input
        type="search"
        className={styles.search}
        aria-label={copy.search}
        placeholder={copy.search}
        autoComplete="off"
        autoCapitalize="off"
        autoCorrect="off"
        spellCheck={false}
        enterKeyHint="search"
        value={sought}
        onChange={(event) => onSought(event.target.value)}
      />
    </div>
  );
}

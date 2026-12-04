import { Card } from "../../../design/components/Card";
import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { CHIP_HALVES, CHIP_NAMES, isKnownWindow, knownChips } from "../chipShape";
import type { EntrySquad } from "../types";
import styles from "./MemberResourceCards.module.css";

/**
 * What the member can still use: the free transfers held before the deadline and the chips
 * as a table, a column a chip and a row a half of the season. A chip that was played shows a
 * tick and its week; any other window says where it stands. The member page shows both under
 * its closed "Chips and free transfers" section, so the cards themselves never collapse. A
 * count or a window the document does not state draws nothing: a chip with no window has no
 * column, a half with no window has no row, a card with nothing in it is left out, and with
 * neither card the section says it is empty, as an empty tool does.
 */
export function MemberResourceCards({ squad }: { squad: EntrySquad }) {
  const { messages, locale } = useLanguage();
  const copy = messages.memberResources;
  const chips = knownChips(squad);
  const windowOf = (chip: (typeof CHIP_NAMES)[number], half: (typeof CHIP_HALVES)[number]) => {
    const window = chips?.states[chip]?.[half];
    return isKnownWindow(window) ? window : null;
  };
  const columns = CHIP_NAMES.filter((chip) => CHIP_HALVES.some((half) => windowOf(chip, half)));
  const halves = CHIP_HALVES.filter((half) => columns.some((chip) => windowOf(chip, half)));
  const knownTransfers =
    squad.free_transfers_known === true &&
    Number.isSafeInteger(squad.free_transfers) &&
    squad.free_transfers >= 0;
  if (!knownTransfers && columns.length === 0)
    return <EmptyState title={messages.leagueMembers.toolEmpty} />;
  return (
    <>
      {knownTransfers ? (
        <Card title={copy.transfersTitle}>
          <p className={styles.count}>
            {new Intl.NumberFormat(locale).format(squad.free_transfers)}
          </p>
        </Card>
      ) : null}
      {columns.length > 0 ? (
        <Card title={copy.chipsTitle}>
          <div className={styles.wrap} tabIndex={0} role="region" aria-label={copy.chipsTitle}>
            <table className={styles.chips}>
              <thead>
                <tr>
                  <td />
                  {columns.map((chip) => (
                    <th key={chip} scope="col">
                      {messages.leagueMembers.chipNames[chip]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {halves.map((half) => (
                  <tr key={half}>
                    <th scope="row">{copy.halves[half]}</th>
                    {columns.map((chip) => {
                      const window = windowOf(chip, half);
                      return (
                        <td key={chip} data-state={window?.state}>
                          {window === null ? null : window.state === "used" ? (
                            <>
                              <span className={styles.tick} aria-hidden="true">
                                ✓
                              </span>
                              <span className="visually-hidden">{copy.states.used}</span>
                              {window.gameweek === null
                                ? null
                                : ` ${messages.leagueMembers.weekLabel(window.gameweek)}`}
                            </>
                          ) : (
                            copy.states[window.state]
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}
    </>
  );
}

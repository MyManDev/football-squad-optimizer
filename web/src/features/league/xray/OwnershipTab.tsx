/**
 * Sahiplik: the league's most-held players, most teams first. Each row is the player, the
 * bar and count of the teams holding him, the change since the week before, the points the
 * table expects of him, his price and, where the capture's player figures are published, the
 * share of all the game's teams that hold him; a column whose figure was not read is not
 * drawn. The expected points (the frontend owner's choice of 2026-12-23) are for the table's
 * own gameweek, so their heading names it: the week shown has been played. The points he
 * scored are not shown here (the owner's choice of 2026-12-18). Pressing a player opens who
 * holds him and who does not. On a phone each player is a card, and on a tablet too, whose
 * column is too narrow for the table at its narrow end.
 */

import { Fragment, useState } from "react";

import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import type { ClubCodes } from "../../../lib/clubs";
import { points } from "../../../lib/format";
import { DisclosureIcon } from "../components/memberIcons";
import { priceText } from "../components/plateFacts";
import { PlayerListControls } from "../components/PlayerListControls";
import type { PositionChoice } from "../components/positions";
import { useOpenRows } from "../components/useOpenRows";
import { foldedName } from "../pages/memberSearch";
import { ownedShare } from "./playerFigures";
import { XRAY_COPY } from "./xrayCopy";
import { listedRows, type OwnershipRow } from "./xrayModel";
import { CountChange, Holders, PlayerName, TeamsBar } from "./XrayParts";
import styles from "./XrayPage.module.css";

export function OwnershipTab({
  rows,
  total,
  week,
  tableWeek,
  codes,
}: {
  /** Every held player of the week, most teams first. */
  rows: readonly OwnershipRow[];
  /** The league's teams that week. */
  total: number;
  week: number;
  /** The gameweek the players' expected points are for. */
  tableWeek: number;
  codes: ClubCodes;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const cards = useShellLayout() !== "desktop";
  const [position, setPosition] = useState<PositionChoice>("all");
  const [sought, setSought] = useState("");
  const fold = useOpenRows();
  const listed = listedRows(rows, position, sought, foldedName);
  // A column stands when the week's rows carry its figure.
  const withChange = rows.some((row) => row.change !== null);
  const withGameOwned = rows.some((row) => row.gameOwnedTenths !== null);
  const weekLabel = messages.common.gameweekShort(week);
  const expectedLabel = `${copy.expected} ${messages.common.gameweekShort(tableWeek)}`;
  const columns = 4 + (withChange ? 1 : 0) + (withGameOwned ? 1 : 0);

  const opener = (row: OwnershipRow, detailsId: string) => {
    const open = fold.isOpen(row.player.elementId);
    return (
      <button
        type="button"
        className={styles.opener}
        aria-expanded={open}
        aria-controls={open ? detailsId : undefined}
        onClick={() => fold.toggle(row.player.elementId)}
      >
        <PlayerName player={row.player} codes={codes} />
        <span className="visually-hidden">, {copy.holders}</span>
        <DisclosureIcon className={styles.chevron} />
      </button>
    );
  };

  return (
    <section className={styles.tab} aria-label={copy.ownership} data-zone="xray-ownership">
      <PlayerListControls
        name="xray-position"
        copy={copy}
        position={position}
        onPosition={setPosition}
        sought={sought}
        onSought={setSought}
      />

      {rows.some((row) => row.mine) ? (
        <p className={styles.legend}>
          <span className={styles.swatch} aria-hidden="true" />
          {copy.inYourSquad}
        </p>
      ) : null}

      {cards ? (
        <ul className={styles.cards}>
          {listed.map((row) => {
            const detailsId = `xray-player-${row.player.elementId}`;
            return (
              <li key={row.player.elementId} className={styles.card}>
                {opener(row, detailsId)}
                <div className={styles.cardCount}>
                  <TeamsBar row={row} total={total} />
                  {row.change !== null ? <CountChange change={row.change} /> : null}
                </div>
                <dl className={styles.cardFigures}>
                  <div>
                    <dt>{expectedLabel}</dt>
                    <dd className="num">{points(row.player.expectedPoints, 2, locale)}</dd>
                  </div>
                  <div>
                    <dt>{copy.price}</dt>
                    <dd className="num">{priceText(row.player.priceTenths, locale)}</dd>
                  </div>
                  {row.gameOwnedTenths !== null ? (
                    <div>
                      <dt>{copy.gameOwnership}</dt>
                      <dd className="num">{ownedShare(row.gameOwnedTenths, locale)}</dd>
                    </div>
                  ) : null}
                </dl>
                {fold.isOpen(row.player.elementId) ? (
                  <div id={detailsId}>
                    <Holders row={row} />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : (
        <table className={styles.table}>
          <caption className="visually-hidden">{`${copy.ownership}, ${weekLabel}`}</caption>
          <thead>
            <tr>
              <th scope="col">{copy.player}</th>
              <th scope="col" className={styles.teamsColumn}>
                {copy.teams}
              </th>
              {withChange ? (
                <th scope="col" className={styles.changeColumn}>
                  {copy.change}
                </th>
              ) : null}
              <th scope="col" className={styles.wideColumn}>
                {expectedLabel}
              </th>
              <th scope="col" className={styles.figureColumn}>
                {copy.price}
              </th>
              {withGameOwned ? (
                <th scope="col" className={styles.wideColumn}>
                  {copy.gameOwnership}
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {listed.map((row) => {
              const detailsId = `xray-player-${row.player.elementId}`;
              return (
                <Fragment key={row.player.elementId}>
                  <tr>
                    <td>{opener(row, detailsId)}</td>
                    <td className={styles.teamsColumn}>
                      <TeamsBar row={row} total={total} />
                    </td>
                    {withChange ? (
                      <td className={styles.changeColumn}>
                        {row.change !== null ? <CountChange change={row.change} /> : null}
                      </td>
                    ) : null}
                    <td className={`${styles.wideColumn} num`}>
                      {points(row.player.expectedPoints, 2, locale)}
                    </td>
                    <td className={`${styles.figureColumn} num`}>
                      {priceText(row.player.priceTenths, locale)}
                    </td>
                    {withGameOwned ? (
                      <td className={`${styles.wideColumn} num`}>
                        {row.gameOwnedTenths !== null ? (
                          <>
                            {/* The sign keeps its ownership label beside it in the page's words. */}
                            <span className="visually-hidden">{copy.gameOwnership} </span>
                            {ownedShare(row.gameOwnedTenths, locale)}
                          </>
                        ) : null}
                      </td>
                    ) : null}
                  </tr>
                  {fold.isOpen(row.player.elementId) ? (
                    <tr id={detailsId} className={styles.detailRow}>
                      <td colSpan={columns}>
                        <Holders row={row} />
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

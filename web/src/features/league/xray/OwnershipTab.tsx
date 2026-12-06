/**
 * Sahiplik: the league's most-held players, most teams first. Each row is the player, the
 * bar and count of the teams holding him, the change since the week before, his price and
 * his points in the week shown, and, where the capture's player figures are published, his
 * points over the season and the share of all the game's teams that hold him; a column
 * whose figure was not read is not drawn. Pressing a
 * player opens who holds him and who does not. On a phone each player is a card, and on a
 * tablet too, whose column is too narrow for the table at its narrow end.
 */

import { Fragment, useState } from "react";

import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import type { ClubCodes } from "../../../lib/clubs";
import { FixtureChoice } from "../../fixtures/FixtureChoice";
import type { Position } from "../../liveScore/weekLive";
import { DisclosureIcon } from "../components/memberIcons";
import { priceText } from "../components/plateFacts";
import { useOpenRows } from "../components/useOpenRows";
import { foldedName } from "../pages/memberSearch";
import { ownedShare } from "./playerFigures";
import { XRAY_COPY } from "./xrayCopy";
import { listedRows, POSITIONS, type OwnershipRow } from "./xrayModel";
import { CountChange, Holders, PlayerName, TeamsBar } from "./XrayParts";
import styles from "./XrayPage.module.css";

type PositionChoice = Position | "all";

export function OwnershipTab({
  rows,
  total,
  week,
  codes,
}: {
  /** Every held player of the week, most teams first. */
  rows: readonly OwnershipRow[];
  /** The league's teams that week. */
  total: number;
  week: number;
  codes: ClubCodes;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const cards = useShellLayout() !== "desktop";
  const [position, setPosition] = useState<PositionChoice>("all");
  const [sought, setSought] = useState("");
  const fold = useOpenRows();
  const listed = listedRows(rows, position === "all" ? null : position, sought, foldedName);
  // A column stands when the week's rows carry its figure.
  const withChange = rows.some((row) => row.change !== null);
  const withPoints = rows.some((row) => row.weekPoints !== null);
  const withSeason = rows.some((row) => row.seasonPoints !== null);
  const withGameOwned = rows.some((row) => row.gameOwnedTenths !== null);
  const weekLabel = messages.common.gameweekShort(week);
  const columns =
    3 +
    (withChange ? 1 : 0) +
    (withPoints ? 1 : 0) +
    (withSeason ? 1 : 0) +
    (withGameOwned ? 1 : 0);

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
      <div className={styles.controls}>
        <FixtureChoice<PositionChoice>
          legend={copy.positionLegend}
          name="xray-position"
          options={[
            { value: "all", label: copy.allPositions },
            ...POSITIONS.map((code) => ({
              value: code,
              label: messages.positionCodes[code],
              title: messages.positions[code],
            })),
          ]}
          value={position}
          onChange={setPosition}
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
          onChange={(event) => setSought(event.target.value)}
        />
      </div>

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
                    <dt>{copy.price}</dt>
                    <dd className="num">{priceText(row.player.priceTenths, locale)}</dd>
                  </div>
                  {row.weekPoints !== null ? (
                    <div>
                      <dt>{weekLabel}</dt>
                      <dd className="num">{row.weekPoints.toLocaleString(locale)}</dd>
                    </div>
                  ) : null}
                  {row.seasonPoints !== null ? (
                    <div>
                      <dt>{copy.season}</dt>
                      <dd className="num">{row.seasonPoints.toLocaleString(locale)}</dd>
                    </div>
                  ) : null}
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
              <th scope="col" className={styles.figureColumn}>
                {copy.price}
              </th>
              {withPoints ? (
                <th scope="col" className={styles.figureColumn}>
                  {weekLabel}
                </th>
              ) : null}
              {withSeason ? (
                <th scope="col" className={styles.figureColumn}>
                  {copy.season}
                </th>
              ) : null}
              {withGameOwned ? (
                <th scope="col" className={styles.shareColumn}>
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
                    <td className={`${styles.figureColumn} num`}>
                      {priceText(row.player.priceTenths, locale)}
                    </td>
                    {withPoints ? (
                      <td className={`${styles.figureColumn} num`}>
                        {row.weekPoints?.toLocaleString(locale)}
                      </td>
                    ) : null}
                    {withSeason ? (
                      <td className={`${styles.figureColumn} num`}>
                        {row.seasonPoints?.toLocaleString(locale)}
                      </td>
                    ) : null}
                    {withGameOwned ? (
                      <td className={`${styles.shareColumn} num`}>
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

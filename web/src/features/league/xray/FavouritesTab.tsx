/**
 * Favoriler: the league's ten most-held players as shirt cards, and one figure for following
 * the crowd, the points the league's favourite eleven scored in the week shown. The eleven
 * is the most-held legal one (`favouriteEleven`); no armband is doubled, since the league
 * names no one captain. The figure is drawn once the week's points are read. Under them,
 * where the capture's player figures are published, the players with the most season
 * points that no team of the league holds.
 */

import { Stat } from "../../../design/components/Stat";
import { useLanguage } from "../../../i18n/context";
import type { ClubCodes } from "../../../lib/clubs";
import type { DevicePlanRules } from "../device/types";
import { XRAY_COPY } from "./xrayCopy";
import {
  elevenPoints,
  FAVOURITE_CARDS,
  favouriteEleven,
  type OwnershipRow,
  type UnheldPlayer,
} from "./xrayModel";
import { PlayerCard, ShirtCard } from "./XrayParts";
import styles from "./XrayPage.module.css";

export function FavouritesTab({
  rows,
  total,
  rules,
  codes,
  unheld,
}: {
  rows: readonly OwnershipRow[];
  total: number;
  rules: DevicePlanRules | null;
  codes: ClubCodes;
  /** The players nobody in the league holds, the most season points first. */
  unheld: readonly UnheldPlayer[];
}) {
  const { language, locale, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const eleven = rules === null ? null : favouriteEleven(rows, rules);
  const points = eleven === null ? null : elevenPoints(eleven);
  return (
    <section className={styles.tab} aria-label={copy.favourites} data-zone="xray-favourites">
      {points !== null ? (
        <div className={styles.figure}>
          <Stat
            label={copy.favouriteEleven}
            value={messages.live.points(points.toLocaleString(locale))}
          />
        </div>
      ) : null}
      <ol className={styles.shirts}>
        {rows.slice(0, FAVOURITE_CARDS).map((row) => (
          <ShirtCard key={row.player.elementId} row={row} total={total} codes={codes} />
        ))}
      </ol>
      {unheld.length > 0 ? (
        <div className={styles.block}>
          <h2 className={styles.heading}>{copy.heldByNoOne}</h2>
          <ol className={styles.shirts}>
            {unheld.map(({ player, seasonPoints }) => (
              <PlayerCard key={player.elementId} player={player} codes={codes}>
                <span className={styles.cardFigure}>
                  <span className={styles.cardFigureLabel}>{copy.season}</span>
                  <span className={`${styles.count} num`}>
                    {seasonPoints.toLocaleString(locale)}
                  </span>
                </span>
              </PlayerCard>
            ))}
          </ol>
        </div>
      ) : null}
    </section>
  );
}

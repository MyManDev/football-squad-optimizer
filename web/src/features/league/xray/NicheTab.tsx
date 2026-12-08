/**
 * Niş: who builds the most different squad, as each member's count of niche picks, and the
 * niche picks themselves as shirt cards with their owners' names. A niche pick is a player
 * two in fifteen of the league's teams or fewer hold. A league of more than twenty teams
 * draws the first of the ranking with the viewer's own row, and the picks with the most
 * season points.
 */

import { useLanguage } from "../../../i18n/context";
import type { ClubCodes } from "../../../lib/clubs";
import { XRAY_COPY } from "./xrayCopy";
import {
  listedNiche,
  listedRanking,
  nicheRanking,
  nicheRows,
  type OwnershipRow,
  type WeekSquads,
  type XrayMember,
} from "./xrayModel";
import { Owners, ShirtCard } from "./XrayParts";
import styles from "./XrayPage.module.css";

export function NicheTab({
  rows,
  total,
  members,
  squads,
  viewer,
  codes,
}: {
  rows: readonly OwnershipRow[];
  total: number;
  members: readonly XrayMember[];
  squads: WeekSquads;
  /** The viewer's entry id, or null. */
  viewer: number | null;
  codes: ClubCodes;
}) {
  const { language, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const unknown = messages.leagueMembers.unknownMember;
  const picks = listedNiche(nicheRows(rows, total), total);
  const everyone = nicheRanking(members, squads, rows);
  const ranking = listedRanking(everyone, viewer, total);
  return (
    <section className={styles.tab} aria-label={copy.niche} data-zone="xray-niche">
      <div className={styles.block}>
        <h2 className={styles.heading}>{copy.nicheRanking}</h2>
        <ol className={styles.ranking}>
          {ranking.map((rank) => {
            const { member, count } = rank;
            return (
              <li
                key={member.entryId}
                value={everyone.indexOf(rank) + 1}
                className={styles.rank}
                aria-current={member.entryId === viewer ? "true" : undefined}
              >
                <span className={styles.rankMember}>
                  <span className={styles.memberName}>
                    {member.managerName ?? member.teamName ?? unknown}
                  </span>
                  {member.managerName !== null && member.teamName !== null ? (
                    <span className={styles.memberTeam}>{member.teamName}</span>
                  ) : null}
                </span>
                <span className={`${styles.rankCount} num`}>{copy.nicheCount(count)}</span>
              </li>
            );
          })}
        </ol>
      </div>
      {picks.length > 0 ? (
        <div className={styles.block}>
          <h2 className={styles.heading}>{copy.nichePicks}</h2>
          <ul className={styles.shirts}>
            {picks.map((row) => (
              <ShirtCard key={row.player.elementId} row={row} total={total} codes={codes}>
                <Owners members={row.holders} />
              </ShirtCard>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

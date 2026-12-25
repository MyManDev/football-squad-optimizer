/**
 * The small parts Lig Röntgeni's tabs share: a player's name with his club's code, the bar
 * of how many teams hold him with the count beside it, the change in that count since the
 * week before, the two lists of who holds him and who does not, and a shirt card.
 */

import type { CSSProperties, ReactNode } from "react";

import { useLanguage } from "../../../i18n/context";
import { clubCode, type ClubCodes } from "../../../lib/clubs";
import { ClubShirt } from "../components/ClubShirt";
import { MoveArrow } from "../components/memberIcons";
import { XRAY_COPY } from "./xrayCopy";
import type { OwnershipRow, XrayMember, XrayPlayer } from "./xrayModel";
import styles from "./XrayPage.module.css";

/** The name as the game prints it and the club's code; the full name is the title. */
export function PlayerName({ player, codes }: { player: XrayPlayer; codes: ClubCodes }) {
  return (
    <span className={styles.player} title={player.name}>
      <span className={styles.playerName}>{player.shortName}</span>{" "}
      <span className={styles.club}>{clubCode(player.team, codes) ?? player.team}</span>
    </span>
  );
}

/**
 * How many teams hold a player: a bar as long as the count is of the league's teams, and the
 * count beside it. A player of the viewer's own squad takes the chart's colour for the
 * viewer, and says so in words for a reader who does not see the colour.
 */
export function TeamsBar({ row, total }: { row: OwnershipRow; total: number }) {
  const copy = XRAY_COPY[useLanguage().language];
  const filled = total > 0 ? Math.min(row.count / total, 1) : 0;
  return (
    <span className={styles.teams} data-mine={row.mine || undefined}>
      <span className={styles.track} aria-hidden="true">
        <span className={styles.bar} style={{ "--filled": filled } as CSSProperties} />
      </span>
      <span className={`${styles.count} num`}>{copy.teamsOf(row.count, total)}</span>
      {row.mine ? <span className="visually-hidden"> {copy.inYourSquad}</span> : null}
    </span>
  );
}

/** The change in a count since the week before: the league table's arrow and the teams. */
export function CountChange({ change }: { change: number }) {
  const copy = XRAY_COPY[useLanguage().language];
  const direction = change > 0 ? "up" : change < 0 ? "down" : "same";
  const teams = Math.abs(change);
  return (
    <>
      <span className={styles.change} data-direction={direction} aria-hidden="true">
        {direction === "same" ? (
          "="
        ) : (
          <>
            <MoveArrow direction={direction} />
            {teams}
          </>
        )}
      </span>
      <span className="visually-hidden">{copy.changeLabel(direction, teams)}</span>
    </>
  );
}

function memberName(member: XrayMember, unknown: string): string {
  return member.managerName ?? member.teamName ?? unknown;
}

function MemberList({ title, members }: { title: string; members: readonly XrayMember[] }) {
  const unknown = useLanguage().messages.leagueMembers.unknownMember;
  if (members.length === 0) return null;
  return (
    <div className={styles.memberGroup}>
      <h3 className={styles.memberTitle}>{title}</h3>
      <ul className={styles.memberList}>
        {members.map((member) => (
          <li key={member.entryId}>
            <span className={styles.memberName}>{memberName(member, unknown)}</span>
            {member.managerName !== null && member.teamName !== null ? (
              <span className={styles.memberTeam}>{member.teamName}</span>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Who holds a player and who does not, each by manager and team. */
export function Holders({ row }: { row: Pick<OwnershipRow, "holders" | "others"> }) {
  const copy = XRAY_COPY[useLanguage().language];
  return (
    <div className={styles.holders}>
      <MemberList title={copy.holders} members={row.holders} />
      <MemberList title={copy.notHolding} members={row.others} />
    </div>
  );
}

/**
 * A player as a shirt card: the shirt the pitch draws, his name and club under it, and
 * whatever the tab adds under them.
 */
export function PlayerCard({
  player,
  codes,
  mine = false,
  children,
}: {
  player: XrayPlayer;
  codes: ClubCodes;
  mine?: boolean;
  children?: ReactNode;
}) {
  return (
    <li className={styles.shirtCard} data-mine={mine || undefined}>
      <ClubShirt
        code={clubCode(player.team, codes)}
        name={player.name}
        keeper={player.position === "GK"}
        size="large"
      />
      <PlayerName player={player} codes={codes} />
      {children}
    </li>
  );
}

/**
 * A held player's shirt card: the count of teams under his name, and whatever the tab adds
 * (a niche pick's owners). The viewer's own player takes the viewer's colour on the card's
 * edge.
 */
export function ShirtCard({
  row,
  total,
  codes,
  children,
}: {
  row: OwnershipRow;
  total: number;
  codes: ClubCodes;
  children?: ReactNode;
}) {
  const copy = XRAY_COPY[useLanguage().language];
  return (
    <PlayerCard player={row.player} codes={codes} mine={row.mine}>
      <span className={`${styles.count} num`}>{copy.teamsOf(row.count, total)}</span>
      {row.mine ? <span className="visually-hidden">{copy.inYourSquad}</span> : null}
      {children}
    </PlayerCard>
  );
}

/** A niche pick's owners, by the manager's name. */
export function Owners({ members }: { members: readonly XrayMember[] }) {
  const unknown = useLanguage().messages.leagueMembers.unknownMember;
  return (
    <ul className={styles.owners}>
      {members.map((member) => (
        <li key={member.entryId}>{memberName(member, unknown)}</li>
      ))}
    </ul>
  );
}

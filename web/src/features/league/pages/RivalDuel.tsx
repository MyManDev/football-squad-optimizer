import { useId } from "react";

import { useLanguage } from "../../../i18n/context";
import { figure, signedPoints } from "../../../lib/format";
import { PointsUnit } from "../components/PointsUnit";
import type { EntrySquad, EntryView, LeagueViewEnvelope } from "../types";
import { duelOf, type DuelSide } from "./duelSides";
import styles from "./RivalDuel.module.css";

function Side({
  side,
  title,
  shared,
}: {
  side: DuelSide;
  title: string;
  shared: ReadonlySet<number>;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const titleId = useId();
  // The row leads with the short code, as the week's list does: the full word does not fit
  // the code's column. The word stays for a screen reader.
  const code = (position: string) =>
    Object.hasOwn(messages.positionCodes, position)
      ? messages.positionCodes[position as keyof typeof messages.positionCodes]
      : position;
  const word = (position: string) =>
    Object.hasOwn(messages.positions, position)
      ? messages.positions[position as keyof typeof messages.positions]
      : position;
  return (
    <section className={styles.side} aria-labelledby={titleId}>
      <h3 className={styles.sideTitle} id={titleId}>
        <span className={styles.team}>{title}</span>
        <span className={`${styles.total} num`}>
          {figure(side.total, locale)} <PointsUnit />
        </span>
      </h3>
      <ol className={styles.eleven}>
        {side.eleven.map((player) => {
          const both = shared.has(player.player_id);
          return (
            <li
              key={player.player_id}
              className={styles.player}
              data-shared={both ? "" : undefined}
            >
              <span className={styles.position}>
                <span aria-hidden="true">{code(player.position)}</span>
                <span className="visually-hidden">{word(player.position)}</span>
              </span>
              <span className={styles.name}>{player.short_name || player.name}</span>
              {player.is_captain ? (
                <>
                  <span className={styles.captain} aria-hidden="true">
                    {copy.captainMark}
                  </span>
                  <span className="visually-hidden">{messages.squad.captainLabel}</span>
                </>
              ) : null}
              {both ? <span className="visually-hidden">{copy.duelSharedMark}</span> : null}
              <span className={`${styles.points} num`}>
                {figure(player.expected_points, locale)}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/**
 * The member's eleven beside one rival's (#1133), both from this capture's entry documents:
 * the players both start are dimmed, the ones only one side starts stand out, and the strip
 * between them gives the expected-points difference with what the differing players and
 * the two captains each make of it. The rival is chosen from a list (the owner's choice of
 * 2026-12-18) and the layout stays; on a phone the two elevens stack with the strip between
 * them.
 */
export function RivalDuel({
  squad,
  candidates,
  selected,
  rival,
  issue,
  onSelect,
}: {
  squad: LeagueViewEnvelope<EntrySquad>;
  /** The other human members, in the league table's order. */
  candidates: EntryView[];
  selected: number | null;
  rival: LeagueViewEnvelope<EntrySquad> | null;
  issue?: "loading" | "unreadable";
  onSelect: (entryId: number) => void;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const pickId = useId();
  const duel = rival ? duelOf(squad, rival) : null;
  const own = squad.payload.entry;
  // The list shows a rival only when one of its own is chosen; otherwise it stands empty.
  const chosen = candidates.some((member) => member.entry_id === selected) ? selected : null;
  const nameOf = (entry: { team_name: string | null; manager_name: string | null }) =>
    entry.team_name ?? entry.manager_name ?? copy.unknownTeam;

  return (
    <div className={styles.duel} data-zone="duel">
      <div className={styles.picker}>
        <label className={styles.pickLabel} htmlFor={pickId}>
          {copy.duelPick}
        </label>
        <select
          id={pickId}
          className={styles.pick}
          value={chosen ?? ""}
          onChange={(event) => onSelect(Number(event.currentTarget.value))}
        >
          {chosen === null ? <option value="" disabled /> : null}
          {candidates.map((member) =>
            member.entry_id === null ? null : (
              <option key={member.entry_id} value={member.entry_id}>
                {nameOf(member)}
              </option>
            ),
          )}
        </select>
      </div>
      {selected === null ? null : issue === "loading" ? (
        <p className={styles.state}>{copy.duelLoading}</p>
      ) : issue === "unreadable" ? (
        <p className={styles.state}>{copy.duelUnreadable}</p>
      ) : !rival ? null : !duel ? (
        <p className={styles.state}>{copy.duelUnreadable}</p>
      ) : (
        <div className={styles.board} data-duel={duel.rival.entryId}>
          <Side side={duel.member} title={nameOf(own)} shared={duel.shared} />
          <dl className={styles.strip}>
            <div className={styles.headline}>
              <dt>{copy.duelDifference}</dt>
              <dd className="num">
                {signedPoints(duel.difference, 1, locale)} <PointsUnit />
              </dd>
            </div>
          </dl>
          <Side side={duel.rival} title={nameOf(rival!.payload.entry)} shared={duel.shared} />
        </div>
      )}
    </div>
  );
}

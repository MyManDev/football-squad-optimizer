import { type CSSProperties } from "react";
import { Badge } from "../../../../design/components/Badge";
import { useLanguage } from "../../../../i18n/context";
import { type ClubCodes } from "../../../../lib/clubs";
import { figure } from "../../../../lib/format";
import type { FixturesPayload } from "../../../fixtures/types";
import { clubWeeks, nextThree } from "../../clubFixtures";
import { ClubMark } from "../../components/ClubMark";
import { PointsUnit } from "../../components/PointsUnit";
import type { AdvicePlayer, EntryAdvice } from "../../types";
import board from "../MemberDecision.module.css";
import lineup from "../MemberLineup.module.css";
import { finiteNumber } from "./adviceFacts";

/**
 * The name a board or plate prints: the game's short name. Where the full name differs,
 * it is what a screen reader hears and what the page's text carries; the short name is
 * what the eye reads.
 */
export function PlayerName({ player }: { player: AdvicePlayer | null }) {
  if (!player) return null;
  if (player.short_name === player.name || player.short_name.trim() === "")
    return <span>{player.name}</span>;
  return (
    <>
      <span aria-hidden="true">{player.short_name}</span>
      <span className="visually-hidden">{player.name}</span>
    </>
  );
}

/**
 * The club's next three gameweeks as one line, each opponent's code with the venue's mark
 * (a house at home, a plane away), a dot between weeks: every opponent in
 * a double week, 'maç yok' in a blank one, and nothing at all when the calendar is absent
 * or does not list the weeks. The stylesheet shows it below 1180 px, where the fixture
 * rail is not beside the board.
 */
export function FixtureStrip({
  team,
  codes,
  fixtures,
  season,
  gameweek,
}: {
  team: string;
  codes: ClubCodes;
  fixtures: FixturesPayload | null;
  season: string;
  gameweek: number;
}) {
  const copy = useLanguage().messages.leagueMembers;
  const weeks = clubWeeks(fixtures, season, team, nextThree(gameweek), codes).filter(
    (week) => week !== null,
  );
  if (weeks.length === 0) return null;
  const text = weeks
    .map((week) =>
      week.matches.length === 0
        ? copy.fixtureNone
        : week.matches
            .map((match) => `${match.opponent} ${match.home ? copy.fixtureHome : copy.fixtureAway}`)
            .join(" / "),
    )
    .join(" · ");
  return (
    <span className={board.strip}>
      <span className="visually-hidden">
        {copy.fixtureStrip(weeks[0]!.gameweek, weeks[weeks.length - 1]!.gameweek)}:{" "}
      </span>
      {text}
    </span>
  );
}

/**
 * The rest of the decision as the squad section's list view (D-Phone-Kadro): the plan's
 * own total, the armband and the chip, then the eleven in pitch order and the bench in its
 * order, one row a player with the position (or the bench place), the name, the club, the
 * C, V and YENİ marks the pitch carries, and the expected points as a bar at a fixed scale
 * beside the figure. Rendered only when the producer published the whole lineup: a
 * document from before the producer carried the plan week shows the moves alone.
 */
export function LineupSection({ view, codes }: { view: EntryAdvice; codes: ClubCodes | null }) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const { captain, vice_captain: vice, starting_xi: eleven, bench } = view;
  if (!captain || !vice || !eleven || !bench) return null;
  const chipName = view.chip ? (copy.chipNames[view.chip] ?? view.chip) : null;
  const incoming = new Set(view.moves.map((move) => move.player_in?.player_id));
  const code = (position: string) =>
    Object.hasOwn(messages.positionCodes, position)
      ? messages.positionCodes[position as keyof typeof messages.positionCodes]
      : position;
  const word = (position: string) =>
    Object.hasOwn(messages.positions, position)
      ? messages.positions[position as keyof typeof messages.positions]
      : null;
  // One scale for every bar in the list: 20 px a point on the widest column, so eight
  // points fill the track; a list with a bigger figure widens the scale to hold it.
  const figures = [...eleven, ...bench]
    .map((player) => player.expected_points)
    .filter(finiteNumber);
  const scale = Math.max(8, Math.ceil(Math.max(0, ...figures)));
  return (
    <section
      className={lineup.list}
      aria-label={copy.lineupTitle}
      style={{ "--scale": scale } as CSSProperties}
    >
      <h3 className="visually-hidden">{copy.lineupTitle}</h3>
      {/* The total as the pitch's heading prints it, so switching views keeps the figure. */}
      {finiteNumber(view.expected_own_points) ? (
        <p className={lineup.own}>
          {copy.expectedOwnPoints(figure(view.expected_own_points, locale))}
        </p>
      ) : null}
      <dl className={lineup.armband}>
        <div>
          <dt>{copy.captainLabel}</dt>
          <dd>
            <span className={lineup.markCaptain} aria-hidden="true">
              {copy.captainMark}
            </span>
            <strong className={lineup.armName}>
              <PlayerName player={captain} />
            </strong>
            <ClubMark team={captain.team} codes={codes} />
          </dd>
        </div>
        <div>
          <dt>{copy.viceCaptainLabel}</dt>
          <dd>
            <span className={lineup.markVice} aria-hidden="true">
              {copy.viceMark}
            </span>
            <strong className={lineup.armName}>
              <PlayerName player={vice} />
            </strong>
            <ClubMark team={vice.team} codes={codes} />
          </dd>
        </div>
        <div>
          <dt>{copy.chipLabel}</dt>
          <dd>{chipName ? <Badge tone="good">{chipName}</Badge> : copy.chipNone}</dd>
        </div>
      </dl>
      <h4 className={lineup.title}>{copy.startingXiLabel}</h4>
      <ol className={lineup.rows}>
        {eleven.map((player, index) => (
          <LineupRow
            key={player.player_id}
            player={player}
            groupStart={index > 0 && eleven[index - 1]!.position !== player.position}
            lead={code(player.position)}
            detail={null}
            mark={
              player.player_id === captain.player_id
                ? "C"
                : player.player_id === vice.player_id
                  ? "V"
                  : null
            }
            isNew={incoming.has(player.player_id)}
            codes={codes}
          />
        ))}
      </ol>
      <h4 className={lineup.title}>{copy.benchOrderLabel}</h4>
      <ol className={lineup.rows}>
        {bench.map((player, index) => (
          <LineupRow
            key={player.player_id}
            player={player}
            groupStart={false}
            lead={String(index + 1)}
            detail={word(player.position)}
            mark={null}
            isNew={incoming.has(player.player_id)}
            codes={codes}
          />
        ))}
      </ol>
    </section>
  );
}

function LineupRow({
  player,
  groupStart,
  lead,
  detail,
  mark,
  isNew,
  codes,
}: {
  player: AdvicePlayer;
  /** The first of a new position in the eleven, set a little apart from the one before. */
  groupStart: boolean;
  /** The position code for the eleven, the published place for the bench. */
  lead: string;
  /** The position word, which the bench rows add after the club. */
  detail: string | null;
  mark: "C" | "V" | null;
  isNew: boolean;
  codes: ClubCodes | null;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.leagueMembers;
  const xp = finiteNumber(player.expected_points) ? player.expected_points : null;
  return (
    <li className={lineup.row} data-group={groupStart ? "" : undefined}>
      <span className={lineup.lead}>{lead}</span>
      <span className={lineup.player}>
        <span className={lineup.nameLine}>
          <strong className={lineup.name}>
            <PlayerName player={player} />
          </strong>
          {mark === "C" ? (
            <span
              className={lineup.markCaptain}
              role="img"
              aria-label={messages.squad.captainLabel}
            >
              {copy.captainMark}
            </span>
          ) : null}
          {mark === "V" ? (
            <span
              className={lineup.markVice}
              role="img"
              aria-label={messages.squad.viceCaptainLabel}
            >
              {copy.viceMark}
            </span>
          ) : null}
        </span>
        <span className={lineup.meta}>
          <ClubMark team={player.team} codes={codes} />
          {detail ? <span>{detail}</span> : null}
          {isNew ? <span className={lineup.new}>{copy.boardNew}</span> : null}
        </span>
      </span>
      {xp !== null ? (
        <span className={lineup.track} aria-hidden="true">
          <span className={lineup.bar} style={{ "--xp": Math.max(0, xp) } as CSSProperties} />
        </span>
      ) : (
        <span />
      )}
      <span className={lineup.value}>
        {xp !== null ? (
          <>
            {figure(xp, locale)} <PointsUnit />
          </>
        ) : null}
      </span>
    </li>
  );
}

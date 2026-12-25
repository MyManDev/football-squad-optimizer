/**
 * The list of the Oyuncular page: one player to a row, his figures in columns, and a heading
 * over each figure that orders the list by it. A figure of a gameweek has the gameweek under
 * its name, since they are not of the same one: the expected points and the matches are of the
 * week ahead, the league's squads and the top hundred's elevens of the last one locked.
 *
 * It is a table on every screen. A narrow one folds the columns it has no room for under the
 * row: the matches on a tablet, and on a phone the points for each million and the top
 * hundred's count as well. Pressing a player opens them, and with them who in the league holds
 * him; where nothing is folded only a held player opens.
 */

import { Fragment, type ReactNode } from "react";

import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import { clubCode } from "../../../lib/clubs";
import { points } from "../../../lib/format";
import { FIXTURES_COPY } from "../../fixtures/fixturesCopy";
import type { ClubWeek } from "../clubFixtures";
import { DisclosureIcon } from "../components/memberIcons";
import { priceText } from "../components/plateFacts";
import { RowDetailsFigures } from "../components/RowDetails";
import { SortHeading } from "../components/SortHeading";
import { useOpenRows } from "../components/useOpenRows";
import { playerFlag } from "../livePlayers/playerFlags";
import { XRAY_COPY } from "../xray/xrayCopy";
import styles from "../xray/XrayPage.module.css";
import { Holders } from "../xray/XrayParts";
import { PLAYERS_COPY } from "./playersCopy";
import {
  FIRST_PAGE_TEAMS,
  FOLDED_ON_A_PHONE,
  type PlayerColumn,
  type PlayerOrder,
  type PlayerRow,
} from "./playersModel";
import own from "./PlayersTable.module.css";
import type { Players } from "./usePlayers";

interface Column {
  key: PlayerColumn;
  label: string;
  /** The gameweek the figure is of; none for one of no gameweek. */
  gameweek: number | null;
  figure: (row: PlayerRow) => string;
}

export function PlayersTable({
  rows,
  players,
  order,
  onOrder,
}: {
  /** The players listed, in the list's order. */
  rows: readonly PlayerRow[];
  players: Players;
  order: PlayerOrder;
  onOrder: (next: PlayerOrder) => void;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = PLAYERS_COPY[language];
  const shared = XRAY_COPY[language];
  const layout = useShellLayout();
  const fold = useOpenRows();
  const { league, matchWeeks, clubCodes } = players;
  const weekName = messages.common.gameweekShort;

  const columns: Column[] = [
    {
      key: "expected",
      label: shared.expected,
      gameweek: players.gameweek,
      figure: (row) => points(row.player.expectedPoints, 2, locale),
    },
    {
      key: "price",
      label: shared.price,
      gameweek: null,
      figure: (row) => priceText(row.player.priceTenths, locale),
    },
    {
      key: "perMillion",
      label: copy.perMillion,
      gameweek: null,
      figure: (row) => points(row.perMillion, 2, locale),
    },
  ];
  if (league !== null) {
    columns.push({
      key: "league",
      label: league.firstPage ? copy.inFirst(FIRST_PAGE_TEAMS) : copy.inLeague,
      gameweek: league.gameweek,
      // Empty until the squads are read.
      figure: (row) =>
        league.teams === null
          ? ""
          : shared.teamsOf(league.teams.get(row.player.elementId)?.count ?? 0, league.total),
    });
  }
  if (players.top100Gameweek !== null) {
    columns.push({
      key: "top100",
      label: copy.top100,
      gameweek: players.top100Gameweek,
      figure: (row) => (row.top100 === null ? "—" : String(row.top100)),
    });
  }
  const isFolded = (column: Column) => layout === "phone" && FOLDED_ON_A_PHONE.includes(column.key);
  const drawn = columns.filter((column) => !isFolded(column));
  const folded = columns.filter(isFolded);
  const withMatches = matchWeeks.length > 0;
  const matchesDrawn = withMatches && layout === "desktop";
  /** The columns with nothing to show, by their names in the style sheet. */
  const missing = [
    ...(league === null ? ["league"] : []),
    ...(players.top100Gameweek === null ? ["top100"] : []),
    ...(withMatches ? [] : ["matches"]),
  ].join(" ");
  const matchesLabel = withMatches ? copy.gameweeks(matchWeeks[0]!, matchWeeks.at(-1)!) : "";
  const matchesOf = (row: PlayerRow) => (
    <Matches weeks={players.matches.get(row.player.team) ?? []} />
  );

  const foldedFigures = (row: PlayerRow): { label: string; value: ReactNode; wide?: boolean }[] => [
    ...folded.map(({ label, gameweek, figure }) => ({
      label: gameweek === null ? label : `${label} ${weekName(gameweek)}`,
      value: figure(row),
    })),
    ...(withMatches && !matchesDrawn
      ? [{ label: `${copy.fixtures} ${matchesLabel}`, value: matchesOf(row), wide: true }]
      : []),
  ];

  return (
    <table className={own.table} data-missing={missing || undefined}>
      <caption className="visually-hidden">{copy.title}</caption>
      <thead>
        <tr>
          <th scope="col">{shared.player}</th>
          {drawn.map(({ key, label, gameweek }) => (
            <SortHeading
              key={key}
              column={key}
              order={order}
              onOrder={onOrder}
              className={`${own.figure} ${own[key]}`}
            >
              <Heading label={label} weeks={gameweek === null ? null : weekName(gameweek)} />
            </SortHeading>
          ))}
          {matchesDrawn ? (
            <th scope="col" className={own.matches}>
              <Heading label={copy.fixtures} weeks={matchesLabel} />
            </th>
          ) : null}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const { player, code } = row;
          const owned = league?.teams?.get(player.elementId);
          const newest = players.newest?.get(code);
          const flag = newest === undefined ? null : playerFlag(newest, language);
          const held = owned !== undefined && owned.count > 0;
          const figures = foldedFigures(row);
          const opens = held || figures.length > 0;
          const open = opens && fold.isOpen(code);
          const detailsId = `player-${code}`;
          const name = (
            <span className={own.name} title={player.name}>
              <span className={`${styles.playerName} ${own.shortName}`}>{player.shortName}</span>{" "}
              <span className={own.facts}>
                <span className={styles.club}>
                  {clubCode(player.team, clubCodes) ?? player.team}
                </span>{" "}
                <span className={styles.club} title={messages.positions[player.position]}>
                  {messages.positionCodes[player.position]}
                </span>{" "}
                {flag === null ? null : (
                  <span className={own.flag} data-level={flag.level}>
                    {flag.word}
                  </span>
                )}
              </span>
              {league !== null && owned?.mine ? (
                <span className="visually-hidden">
                  , {shared.inYourSquad} {weekName(league.gameweek)}
                </span>
              ) : null}
            </span>
          );
          return (
            <Fragment key={code}>
              <tr data-mine={owned?.mine || undefined} data-open={open || undefined}>
                {/* Takes the focus when its player is the first a press on "Daha fazla" adds. */}
                <th scope="row" tabIndex={-1}>
                  {opens ? (
                    <button
                      type="button"
                      className={`${styles.opener} ${own.opener}`}
                      aria-expanded={open}
                      aria-controls={open ? detailsId : undefined}
                      onClick={() => fold.toggle(code)}
                    >
                      {name}
                      <span className="visually-hidden">
                        , {figures.length > 0 ? copy.details : shared.holders}
                      </span>
                      <DisclosureIcon className={styles.chevron} />
                    </button>
                  ) : (
                    name
                  )}
                </th>
                {drawn.map(({ key, figure }) => (
                  <td key={key} className={`${own.figure} num`}>
                    {figure(row)}
                  </td>
                ))}
                {matchesDrawn ? <td className={own.matches}>{matchesOf(row)}</td> : null}
              </tr>
              {open ? (
                <tr id={detailsId} className={own.details}>
                  <td colSpan={1 + drawn.length + (matchesDrawn ? 1 : 0)}>
                    <div className={own.fold}>
                      {figures.length > 0 ? <RowDetailsFigures figures={figures} /> : null}
                      {held ? <Holders row={owned} /> : null}
                    </div>
                  </td>
                </tr>
              ) : null}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

/** A column's name with the gameweeks its figures are of under it. */
function Heading({ label, weeks }: { label: string; weeks: string | null }) {
  return (
    <span className={own.heading}>
      <span>{label}</span>
      {weeks === null ? null : (
        <>
          {" "}
          <span>{weeks}</span>
        </>
      )}
    </span>
  );
}

/**
 * A club's matches, a gameweek to each place: the opponent and the venue, a home match filled
 * and an away one outlined as on the fixture pages. A double week holds two, a blank one says
 * so.
 */
function Matches({ weeks }: { weeks: readonly (ClubWeek | null)[] }) {
  const { language, messages } = useLanguage();
  const venue = FIXTURES_COPY[language];
  const mark = messages.leagueMembers;
  return (
    <ul className={own.weeks}>
      {weeks.map((week, index) => (
        <li key={index}>
          {week === null || week.matches.length === 0 ? (
            <span className={own.blank}>{mark.fixtureNone}</span>
          ) : (
            week.matches.map(({ opponent, home }, at) => (
              <span
                key={`${opponent}-${at}`}
                className={own.match}
                data-venue={home ? "home" : "away"}
              >
                {opponent}{" "}
                <span aria-hidden="true">{home ? mark.fixtureHome : mark.fixtureAway}</span>
                <span className="visually-hidden">{home ? venue.atHome : venue.away}</span>
              </span>
            ))
          )}
        </li>
      ))}
    </ul>
  );
}

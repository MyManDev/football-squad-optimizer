/**
 * The Oyuncular page's reads. A player's own figures are the capture's table
 * (`usePlayerTable.ts`), the league's count of him is Lig Röntgeni's over the squads frozen at
 * the last deadline (`useXrayWeek.ts`), and his club's coming matches are the site's fixture
 * calendar's. The page is drawn once the table and the calendar are read. The squads are read
 * ten to a request and fill their column in after it; where they cannot be read the page
 * stands without that column and offers to read them again.
 */

import { useMemo } from "react";

import type { ClubCodes } from "../../../lib/clubs";
import { useFixtures } from "../../fixtures/useFixtures";
import { clubWeeks, listedWeeks, nextThree, type ClubWeek } from "../clubFixtures";
import type { FplPlayer } from "../forwarder/documents";
import { useLongTable } from "../forwarded/useForwardedReads";
import type { RosterEntry } from "../identity/useLeagueIdentity";
import { useLeague } from "../useLeague";
import { useXrayWeek, type XrayDependencies } from "../xray/useXrayWeek";
import { ownershipRows, teamCount } from "../xray/xrayModel";
import { FIRST_PAGE_TEAMS, playerRows, type Ownership, type PlayerRow } from "./playersModel";

/** The league's column: whose squads it counts, and of which gameweek. */
export interface LeagueCount {
  gameweek: number;
  /** The teams counted. */
  total: number;
  /** The teams with a player and without him by element id; null until every squad is read. */
  teams: ReadonlyMap<number, Ownership> | null;
  /** Only the first page of a longer table is counted. */
  firstPage: boolean;
}

export interface Players {
  /** `loading` until the table and the calendar are read; `unreadable` without a table. */
  status: "loading" | "unreadable" | "ready";
  /** Every player, the most expected points first. */
  rows: readonly PlayerRow[];
  /** The gameweek the expected points are for. */
  gameweek: number;
  /** Whether that gameweek's deadline has passed. */
  closed: boolean;
  /** FPL's newest row of each player by code; null once the deadline passed, and until read. */
  newest: ReadonlyMap<number, FplPlayer> | null;
  /** Null where the league's squads cannot be read, and where no team had one that week. */
  league: LeagueCount | null;
  /** The gameweek whose elevens the top hundred's count is of; null where there is no count. */
  top100Gameweek: number | null;
  /** The gameweeks of the matches listed, in order; none where the calendar lists none. */
  matchWeeks: readonly number[];
  /** Each club's matches in those gameweeks, by the club's name in the table. */
  matches: ReadonlyMap<string, readonly (ClubWeek | null)[]>;
  clubCodes: ClubCodes;
  /** Reads the table again, by the directory's newest word. */
  retry: () => void;
  /** Reads the league's squads again; null unless their read failed. */
  retrySquads: (() => void) | null;
}

const NO_ROWS: readonly PlayerRow[] = [];

export function usePlayers(
  /** The claimed member. */
  viewer: RosterEntry | null,
  dependencies?: XrayDependencies,
): Players {
  const { league } = useLeague();
  const fixtures = useFixtures();
  const firstPage = useLongTable();
  const { status, week, members, squads, players, clubCodes, table, retry } = useXrayWeek(
    null,
    dependencies,
    "squads",
    viewer,
  );
  const { document } = table;
  const calendar = fixtures.data ?? null;

  const rows = useMemo(() => (document === null ? NO_ROWS : playerRows(document)), [document]);

  const viewerId = viewer?.entryId ?? null;
  const count = useMemo<LeagueCount | null>(() => {
    if (week === null || status === "unreadable" || status === "unavailable") return null;
    // Lig Röntgeni counts a viewer from further down a long table with its first page. The
    // column here is named after that page, so it counts the page's teams alone.
    const counted = firstPage ? members.slice(0, FIRST_PAGE_TEAMS) : members;
    if (status === "loading")
      return { gameweek: week, total: counted.length, teams: null, firstPage };
    const total = teamCount(counted, squads);
    if (total === 0) return null;
    const teams = new Map(
      ownershipRows({
        members: counted,
        squads,
        previous: null,
        players,
        viewer: viewerId,
        weekPoints: null,
      }).map((row) => [row.player.elementId, row]),
    );
    return { gameweek: week, total, teams, firstPage };
  }, [status, week, members, squads, players, viewerId, firstPage]);

  const { matchesFrom } = table;
  const matchWeeks = useMemo(
    () =>
      matchesFrom === null ? [] : listedWeeks(calendar, league.season, nextThree(matchesFrom)),
    [calendar, league.season, matchesFrom],
  );
  const matches = useMemo(
    () =>
      new Map(
        [...new Set(rows.map((row) => row.player.team))].map((team) => [
          team,
          clubWeeks(calendar, league.season, team, matchWeeks, clubCodes),
        ]),
      ),
    [rows, calendar, league.season, matchWeeks, clubCodes],
  );

  return {
    status:
      table.pending || fixtures.isPending
        ? "loading"
        : document === null || rows.length === 0
          ? "unreadable"
          : "ready",
    rows,
    gameweek: document?.gameweek ?? 0,
    closed: table.closed,
    newest: table.newest,
    league: count,
    top100Gameweek: rows.some((row) => row.top100 !== null)
      ? (document?.rules.top100?.picks_gameweek ?? null)
      : null,
    matchWeeks,
    matches,
    clubCodes,
    retry: table.retry,
    retrySquads: status === "unreadable" ? retry : null,
  };
}

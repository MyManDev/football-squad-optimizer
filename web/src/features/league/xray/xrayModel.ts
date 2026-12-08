/**
 * Lig Röntgeni's arithmetic: who holds whom in the league in one gameweek, counted over each
 * member's fifteen, bench included. Every figure is a count of squads read as they are, or a
 * sum of the week's own points; nothing here is a forecast.
 *
 * A squad is the fifteen element ids a member's picks name for the week. The capture's table
 * gives each element its name, club, position and price; an element the table does not name
 * is left out of the rows, and its holder still counts as a team of the league.
 */

import type { Position } from "../../liveScore/weekLive";
import type { DevicePlanDocument, DevicePlanRules } from "../device/types";
import type { FplEntryBundle } from "../forwarder/documents";
import type { PlayerFigures } from "./playerFigures";

export const POSITIONS: readonly Position[] = ["GK", "DEF", "MID", "FWD"];

/** The most-held players the ownership list and the favourites show. */
export const OWNERSHIP_ROWS = 20;
export const FAVOURITE_CARDS = 10;
/** The players nobody in the league holds that the favourites list, by season points. */
export const UNHELD_CARDS = 10;
/**
 * A niche pick is held by at most this share of the league's teams, two in fifteen: two
 * teams in a league of fifteen, so that the ownership list's last rows there, held by
 * three, are not niche picks as well, and six in a league of fifty.
 */
export const NICHE_SHARE = { teams: 2, of: 15 } as const;
/** A league of more teams than this is a large one: its niche tab draws part of its lists. */
export const LARGE_LEAGUE_TEAMS = 20;
/** The niche picks a large league's tab draws. */
export const NICHE_CARDS = 20;
/** The members a large league's niche ranking draws before the viewer's own row. */
export const NICHE_RANKS = 10;
/** The last gameweek a bundle can be asked for as its table gameweek. */
const LAST_TABLE_GAMEWEEK = 38;

export interface XrayPlayer {
  /** The season's element id, as the picks and the live points name the player. */
  elementId: number;
  name: string;
  shortName: string;
  team: string;
  position: Position;
  priceTenths: number;
}

export interface XrayMember {
  entryId: number;
  managerName: string | null;
  teamName: string | null;
}

/** One member's fifteen for a week, by entry id; a member with no squad that week is absent. */
export type WeekSquads = ReadonlyMap<number, readonly number[]>;

export interface OwnershipRow {
  player: XrayPlayer;
  /** The members holding the player, in the member list's order. */
  holders: XrayMember[];
  /** The members with a squad that week who do not hold the player, in the same order. */
  others: XrayMember[];
  count: number;
  /** The count less the week before's; null where that week is not known. */
  change: number | null;
  /** The player's points in the week shown; null where the week's points are not read. */
  weekPoints: number | null;
  /** His points over the season so far; null where the capture's figures are not there. */
  seasonPoints: number | null;
  /** The share of all the game's teams holding him, in tenths of a per cent; null likewise. */
  gameOwnedTenths: number | null;
  /** In the viewer's own fifteen. */
  mine: boolean;
}

/** The table gameweek whose bundle holds the picks of `week`. */
export function bundleGameweek(week: number): number {
  return Math.min(week + 1, LAST_TABLE_GAMEWEEK);
}

/**
 * The fifteen a bundle names for `week`: the picks frozen at that week's deadline, or the
 * member's current week when it is that week. Null where the bundle holds neither, as for a
 * member who joined later.
 */
export function squadOfWeek(bundle: FplEntryBundle, week: number): number[] | null {
  const picks = bundle.picks.find((document) => document.entry_history.event === week);
  if (picks !== undefined) return picks.picks.map((pick) => pick.element);
  const current = bundle.current_week;
  return current !== null && current.gameweek === week ? [...current.pick_order] : null;
}

/** The capture's table by element id; null for the tree's copy, which names no element ids. */
export function playersByElement(table: DevicePlanDocument): Map<number, XrayPlayer> | null {
  const players = new Map<number, XrayPlayer>();
  for (const row of table.players) {
    if (row.element_id === undefined) return null;
    if (!(POSITIONS as readonly string[]).includes(row.position)) continue;
    players.set(row.element_id, {
      elementId: row.element_id,
      name: row.name,
      shortName: row.short_name.trim() || row.name,
      team: row.team,
      position: row.position as Position,
      priceTenths: row.buy_tenths,
    });
  }
  return players;
}

function heldCounts(squads: WeekSquads): Map<number, number> {
  const counts = new Map<number, number>();
  for (const squad of squads.values()) {
    for (const element of new Set(squad)) counts.set(element, (counts.get(element) ?? 0) + 1);
  }
  return counts;
}

/** Most teams first; among equals the dearer player, then the name, then the id. */
function byCount(a: OwnershipRow, b: OwnershipRow): number {
  return (
    b.count - a.count ||
    b.player.priceTenths - a.player.priceTenths ||
    a.player.shortName.localeCompare(b.player.shortName, "en") ||
    a.player.elementId - b.player.elementId
  );
}

/**
 * Every player a member holds in the week, most teams first. `members` is the league's list
 * in its own order; only those with a squad that week count as its teams.
 */
export function ownershipRows({
  members,
  squads,
  previous,
  players,
  viewer,
  weekPoints,
  figures = null,
}: {
  members: readonly XrayMember[];
  squads: WeekSquads;
  /** The week before's squads, for the change in each count; null where not read. */
  previous: WeekSquads | null;
  players: ReadonlyMap<number, XrayPlayer>;
  /** The viewer's entry id, or null. */
  viewer: number | null;
  /** The week's points by element id; null where not read. */
  weekPoints: ReadonlyMap<number, number> | null;
  /** The capture's player figures; null where the site publishes none. */
  figures?: PlayerFigures | null;
}): OwnershipRow[] {
  const teams = members.filter((member) => squads.has(member.entryId));
  const before = previous === null ? null : heldCounts(previous);
  const own = new Set(viewer === null ? [] : (squads.get(viewer) ?? []));
  const rows: OwnershipRow[] = [];
  for (const [element] of heldCounts(squads)) {
    const player = players.get(element);
    if (player === undefined) continue;
    const holders = teams.filter((member) => squads.get(member.entryId)!.includes(element));
    rows.push({
      player,
      holders,
      others: teams.filter((member) => !holders.includes(member)),
      count: holders.length,
      change: before === null ? null : holders.length - (before.get(element) ?? 0),
      weekPoints: weekPoints?.get(element) ?? null,
      seasonPoints: figures?.get(element)?.totalPoints ?? null,
      gameOwnedTenths: figures?.get(element)?.selectedByTenths ?? null,
      mine: own.has(element),
    });
  }
  return rows.sort(byCount);
}

/** How many of the league's members have a squad in the week. */
export function teamCount(members: readonly XrayMember[], squads: WeekSquads): number {
  return members.filter((member) => squads.has(member.entryId)).length;
}

/**
 * The league's favourite eleven: the most-held players that make a legal eleven under the
 * game's formation rules (one goalkeeper, and each line within its bounds). Each line is
 * first filled to its least, then the places left go to the most-held players a line still
 * has room for. Null where the held players cannot fill an eleven.
 */
export function favouriteEleven(
  rows: readonly OwnershipRow[],
  rules: Pick<DevicePlanRules, "starting_size" | "starting_position_min" | "starting_position_max">,
): OwnershipRow[] | null {
  const ranked = [...rows].sort(byCount);
  const chosen = new Set<OwnershipRow>();
  const inLine = new Map<string, number>();
  const take = (row: OwnershipRow) => {
    chosen.add(row);
    inLine.set(row.player.position, (inLine.get(row.player.position) ?? 0) + 1);
  };
  for (const position of POSITIONS) {
    const least = rules.starting_position_min[position] ?? 0;
    const line = ranked.filter((row) => row.player.position === position).slice(0, least);
    if (line.length < least) return null;
    line.forEach(take);
  }
  for (const row of ranked) {
    if (chosen.size >= rules.starting_size) break;
    if (chosen.has(row)) continue;
    const most = rules.starting_position_max[row.player.position] ?? 0;
    if ((inLine.get(row.player.position) ?? 0) < most) take(row);
  }
  if (chosen.size !== rules.starting_size) return null;
  return ranked.filter((row) => chosen.has(row));
}

/** The eleven's points in the week, or null where any of its players' points are not known. */
export function elevenPoints(eleven: readonly OwnershipRow[]): number | null {
  let sum = 0;
  for (const row of eleven) {
    if (row.weekPoints === null) return null;
    sum += row.weekPoints;
  }
  return sum;
}

export interface UnheldPlayer {
  player: XrayPlayer;
  seasonPoints: number;
}

/**
 * The players no team of the league holds in the week, the most season points first; among
 * equals the dearer player, then the name, then the id. Empty where the capture's figures
 * are not there, since the season's points are what ranks them.
 */
export function unheldPlayers(
  players: ReadonlyMap<number, XrayPlayer>,
  squads: WeekSquads,
  figures: PlayerFigures | null,
): UnheldPlayer[] {
  if (figures === null) return [];
  const held = heldCounts(squads);
  const unheld: UnheldPlayer[] = [];
  for (const player of players.values()) {
    const figure = figures.get(player.elementId);
    if (figure === undefined || held.has(player.elementId)) continue;
    unheld.push({ player, seasonPoints: figure.totalPoints });
  }
  return unheld
    .sort(
      (a, b) =>
        b.seasonPoints - a.seasonPoints ||
        b.player.priceTenths - a.player.priceTenths ||
        a.player.shortName.localeCompare(b.player.shortName, "en") ||
        a.player.elementId - b.player.elementId,
    )
    .slice(0, UNHELD_CARDS);
}

/** The most teams that may hold a niche pick in a league of `teams`: never fewer than one. */
export function nicheTeams(teams: number): number {
  return Math.max(1, Math.floor((teams * NICHE_SHARE.teams) / NICHE_SHARE.of));
}

/** The niche picks of a league of `teams`: held by `nicheTeams` or fewer, the rarest first. */
export function nicheRows(rows: readonly OwnershipRow[], teams: number): OwnershipRow[] {
  const most = nicheTeams(teams);
  return rows.filter((row) => row.count <= most).sort((a, b) => a.count - b.count || byCount(a, b));
}

/**
 * The niche picks the tab draws. A league of `LARGE_LEAGUE_TEAMS` or fewer draws them all
 * as they come. A larger one draws the `NICHE_CARDS` with the most season points, the most
 * first; a pick whose season points are not read comes after those that have them, and
 * equals keep the order they came in.
 */
export function listedNiche(picks: readonly OwnershipRow[], teams: number): OwnershipRow[] {
  if (teams <= LARGE_LEAGUE_TEAMS) return [...picks];
  const points = (row: OwnershipRow) => row.seasonPoints ?? Number.NEGATIVE_INFINITY;
  return [...picks]
    .sort((a, b) => (points(a) === points(b) ? 0 : points(b) - points(a)))
    .slice(0, NICHE_CARDS);
}

export interface NicheRank {
  member: XrayMember;
  /** How many niche picks the member holds. */
  count: number;
}

/** Who holds the most niche picks, most first; equals keep the member list's order. */
export function nicheRanking(
  members: readonly XrayMember[],
  squads: WeekSquads,
  rows: readonly OwnershipRow[],
): NicheRank[] {
  const niche = nicheRows(rows, teamCount(members, squads));
  return members
    .filter((member) => squads.has(member.entryId))
    .map((member) => ({
      member,
      count: niche.filter((row) => row.holders.includes(member)).length,
    }))
    .sort((a, b) => b.count - a.count);
}

/**
 * The ranking the tab draws. A league of `LARGE_LEAGUE_TEAMS` or fewer draws every member.
 * A larger one draws the first `NICHE_RANKS` and, where they are not among those, the
 * viewer's own row after them.
 */
export function listedRanking(
  ranking: readonly NicheRank[],
  viewer: number | null,
  teams: number,
): NicheRank[] {
  if (teams <= LARGE_LEAGUE_TEAMS) return [...ranking];
  const first = ranking.slice(0, NICHE_RANKS);
  const own = ranking.find((rank) => rank.member.entryId === viewer);
  return own === undefined || first.includes(own) ? first : [...first, own];
}

/**
 * The ownership list as the page draws it: the players of the chosen position, cut to the
 * `OWNERSHIP_ROWS` most held, or, when a name is typed, every held player of that position
 * whose name carries it. `fold` is how a name is compared.
 */
export function listedRows(
  rows: readonly OwnershipRow[],
  position: Position | null,
  sought: string,
  fold: (text: string) => string,
): OwnershipRow[] {
  const inPosition =
    position === null ? rows : rows.filter((row) => row.player.position === position);
  const text = fold(sought);
  if (text === "") return inPosition.slice(0, OWNERSHIP_ROWS);
  return inPosition.filter(
    (row) => fold(row.player.name).includes(text) || fold(row.player.shortName).includes(text),
  );
}

/**
 * The squad bank's document and the reader that checks it.
 *
 * The bank is one JSON file (`squads.json`) written outside this code, so nothing in it is
 * trusted: `readSquadBank` checks the whole document once, when the game opens, and the game
 * then plays from squads it knows are complete. A document that fails is refused whole, with
 * the first fault named, and the page shows that it could not load.
 *
 * The file writes a player as a row of four (name, club, position, points) to stay small;
 * the reader hands each on as a named record. Whom each club played is written once for the
 * whole bank (`fixtures`: by gameweek, by club, a row of the other club and H or A for each
 * match), and the reader hands it on with every player.
 */
import {
  CAPTAIN_MULTIPLIER,
  FORMATIONS,
  GUESS_MAX,
  GUESS_MIN,
  MAX_PER_CLUB,
  POSITIONS,
  ROUND_SIZE,
  SQUAD_SIZE,
  type Formation,
  type Position,
} from "./squadRules";

/** A club a player's club met in the squad's gameweek, and where. */
export interface Opponent {
  /** The other club's three letters. */
  club: string;
  /** The player's club played at home. */
  home: boolean;
}

/** One of a squad's eleven: who he is, where he plays, and his points that gameweek. */
export interface Player {
  /** The name FPL prints on his shirt. */
  name: string;
  /** His club's three letters. */
  club: string;
  pos: Position;
  points: number;
  /** The clubs his club played that gameweek, in the order they were played: one or more. */
  opponents: readonly Opponent[];
}

/** Whom each club played, by gameweek and then by club. */
type Fixtures = ReadonlyMap<number, ReadonlyMap<string, readonly Opponent[]>>;

export interface Squad {
  id: string;
  /** The gameweek the eleven played. */
  gw: number;
  formation: Formation;
  /** The captain's place among the players. */
  captain: number;
  /** Forwards first, then midfielders, defenders and the goalkeeper. */
  players: readonly Player[];
}

export interface SquadBank {
  season: string;
  from_gameweek: number;
  through_gameweek: number;
  squads: readonly Squad[];
}

/** Why a document is not a squad bank: the first fault found, with where it is. */
export class SquadBankError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SquadBankError";
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isWords(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}

function isWhole(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isClub(value: unknown): value is string {
  return typeof value === "string" && /^[A-Z]{3}$/.test(value);
}

/** One gameweek of the bank's fixtures: every club with the clubs it met, each met back. */
function readWeek(value: unknown, at: string): Map<string, Opponent[]> {
  if (!isRecord(value)) throw new SquadBankError(`${at} is not a list of clubs`);
  const week = new Map<string, Opponent[]>();
  for (const [club, rows] of Object.entries(value)) {
    if (!isClub(club)) throw new SquadBankError(`${at}: a club is not three letters`);
    if (!Array.isArray(rows) || rows.length === 0) {
      throw new SquadBankError(`${at}.${club} has no match`);
    }
    week.set(
      club,
      (rows as unknown[]).map((row) => {
        if (!Array.isArray(row) || row.length !== 2) {
          throw new SquadBankError(`${at}.${club}: a match is not a club and H or A`);
        }
        const [other, venue] = row as unknown[];
        if (!isClub(other) || other === club) {
          throw new SquadBankError(`${at}.${club}: the other club is not three letters`);
        }
        if (venue !== "H" && venue !== "A") {
          throw new SquadBankError(`${at}.${club}: a match is neither H nor A`);
        }
        return { club: other, home: venue === "H" };
      }),
    );
  }
  for (const [club, opponents] of week) {
    for (const { club: other, home } of opponents) {
      const back = week.get(other)?.filter((met) => met.club === club && met.home !== home);
      const there = opponents.filter((met) => met.club === other && met.home === home);
      if (back?.length !== there.length) {
        throw new SquadBankError(`${at}: ${club} met ${other}, who did not meet ${club}`);
      }
    }
  }
  return week;
}

/** The bank's fixtures: a gameweek for each of the bank's, none outside them. */
function readFixtures(value: unknown, from: number, through: number): Fixtures {
  if (!isRecord(value)) throw new SquadBankError("fixtures is not a list of gameweeks");
  const fixtures = new Map<number, Map<string, Opponent[]>>();
  for (const [key, week] of Object.entries(value)) {
    const gw = Number(key);
    if (!isWhole(gw) || gw < from || gw > through || String(gw) !== key) {
      throw new SquadBankError(`fixtures.${key} is outside the bank's gameweeks`);
    }
    fixtures.set(gw, readWeek(week, `fixtures.${key}`));
  }
  return fixtures;
}

function readPlayer(
  value: unknown,
  at: string,
  week: ReadonlyMap<string, readonly Opponent[]> | undefined,
): Player {
  if (!Array.isArray(value) || value.length !== 4) {
    throw new SquadBankError(`${at} is not a name, a club, a position and points`);
  }
  const [name, club, place, points] = value as unknown[];
  if (!isWords(name)) throw new SquadBankError(`${at}: name is empty`);
  if (!isClub(club)) throw new SquadBankError(`${at}: club is not three letters`);
  const pos = POSITIONS.find((known) => known === place);
  if (pos === undefined) throw new SquadBankError(`${at}: unknown position`);
  if (!isWhole(points)) throw new SquadBankError(`${at}: points is not a whole number`);
  const opponents = week?.get(club);
  if (opponents === undefined) {
    throw new SquadBankError(`${at}: his club has no match that gameweek`);
  }
  return { name, club, pos, points, opponents };
}

/** How many of the players stand at a position. */
function countAt(players: readonly Player[], pos: Position): number {
  return players.filter((player) => player.pos === pos).length;
}

function readSquad(
  value: unknown,
  index: number,
  from: number,
  through: number,
  fixtures: Fixtures,
): Squad {
  const place = `squads[${index}]`;
  if (!isRecord(value)) throw new SquadBankError(`${place} is not a squad`);
  if (!isWords(value.id)) throw new SquadBankError(`${place}.id is empty`);
  const at = `squad ${value.id}`;
  const gw = value.gw;
  if (!isWhole(gw) || gw < from || gw > through) {
    throw new SquadBankError(`${at}: its gameweek is outside the bank's`);
  }
  const formation = FORMATIONS.find((known) => known === value.formation);
  if (formation === undefined) throw new SquadBankError(`${at}: unknown formation`);
  if (!Array.isArray(value.players) || value.players.length !== SQUAD_SIZE) {
    throw new SquadBankError(`${at}: a squad has ${SQUAD_SIZE} players`);
  }
  const players = (value.players as unknown[]).map((player, spot) =>
    readPlayer(player, `${at}.players[${spot}]`, fixtures.get(gw)),
  );
  const order = players.map((player) => POSITIONS.indexOf(player.pos));
  if (order.some((rank, spot) => spot > 0 && rank < order[spot - 1]!)) {
    throw new SquadBankError(`${at}: players are not listed forwards first`);
  }
  if (countAt(players, "GK") !== 1) throw new SquadBankError(`${at}: not one goalkeeper`);
  const shape = `${countAt(players, "DEF")}-${countAt(players, "MID")}-${countAt(players, "FWD")}`;
  if (shape !== formation) throw new SquadBankError(`${at}: its players stand ${shape}`);
  const clubs = players.map((player) => player.club);
  if (clubs.some((club) => clubs.filter((other) => other === club).length > MAX_PER_CLUB)) {
    throw new SquadBankError(`${at}: more than ${MAX_PER_CLUB} players of one club`);
  }
  if (new Set(players.map((player) => `${player.name} ${player.club}`)).size !== SQUAD_SIZE) {
    throw new SquadBankError(`${at}: a player twice`);
  }
  const captain = value.captain;
  if (!isWhole(captain) || captain < 0 || captain >= SQUAD_SIZE) {
    throw new SquadBankError(`${at}: the captain is not one of its players`);
  }
  if (players[captain]!.pos === "GK") throw new SquadBankError(`${at}: the goalkeeper is captain`);
  const total =
    players.reduce((sum, player) => sum + player.points, 0) +
    players[captain]!.points * (CAPTAIN_MULTIPLIER - 1);
  if (total < GUESS_MIN || total > GUESS_MAX) {
    throw new SquadBankError(`${at}: its ${total} points are outside what a guess can be`);
  }
  return { id: value.id, gw, formation, captain, players };
}

/**
 * The document as a squad bank, or a `SquadBankError` naming its first fault: a missing
 * field, a formation or position the game does not know, a squad that is not eleven players
 * in its formation with one goalkeeper, more than three of a club, a captain who is not an
 * outfield player of the squad, a total no guess can reach, an id used twice, fewer squads
 * than one round takes, a match only one of its two clubs lists, or a player whose club has
 * no match in his squad's gameweek.
 */
export function readSquadBank(document: unknown): SquadBank {
  if (!isRecord(document)) throw new SquadBankError("the bank is not an object");
  if (!isWords(document.season)) throw new SquadBankError("season is empty");
  const from = document.from_gameweek;
  const through = document.through_gameweek;
  if (!isWhole(from) || from < 1) throw new SquadBankError("from_gameweek is not a gameweek");
  if (!isWhole(through) || through < from) {
    throw new SquadBankError("through_gameweek is before from_gameweek");
  }
  const fixtures = readFixtures(document.fixtures, from, through);
  if (!Array.isArray(document.squads)) throw new SquadBankError("squads is not a list");
  const squads = (document.squads as unknown[]).map((squad, index) =>
    readSquad(squad, index, from, through, fixtures),
  );
  if (squads.length < ROUND_SIZE) {
    throw new SquadBankError(`the bank holds fewer than ${ROUND_SIZE} squads`);
  }
  const ids = new Set<string>();
  for (const { id } of squads) {
    if (ids.has(id)) throw new SquadBankError(`squad ${id}: the id is used twice`);
    ids.add(id);
  }
  return { season: document.season, from_gameweek: from, through_gameweek: through, squads };
}

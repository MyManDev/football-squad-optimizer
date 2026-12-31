/**
 * The card bank's document and the reader that checks it.
 *
 * The bank is one JSON file (`cards.json`) written outside this code, so nothing in it is
 * trusted: `readCardBank` checks the whole document once, when the game opens, and the game
 * then plays from cards it knows are complete. A document that fails is refused whole, with
 * the first fault named, and the page shows that it could not load.
 */
import {
  CANDIDATE_COUNT,
  FORM_WEEKS,
  OPPONENT_TIERS,
  POSITIONS,
  ROUND_SIZE,
  type OpponentTier,
  type Position,
} from "./captainRules";

/** One of a card's three, as he stood going into the gameweek and what he then scored. */
export interface Candidate {
  pos: Position;
  home: boolean;
  /** The opponent's third of the table from the results before the gameweek. */
  opp: OpponentTier;
  /** His points in the four gameweeks before, oldest first. */
  form: readonly number[];
  /**
   * His share of his club's minutes before the gameweek, a whole number out of a hundred. A
   * bank states it for every candidate or for none.
   */
  minutes?: number;
  /** Goals and assists before the gameweek. */
  goals: number;
  assists: number;
  /** Shown once the armband is given: who he is and what he scored that gameweek. */
  name: string;
  club: string;
  points: number;
}

export interface Card {
  id: string;
  /** The gameweek the card is from. */
  gw: number;
  candidates: readonly Candidate[];
}

export interface CardBank {
  season: string;
  from_gameweek: number;
  through_gameweek: number;
  cards: readonly Card[];
}

/** Why a document is not a card bank: the first fault found, with where it is. */
export class CardBankError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "CardBankError";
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

/** A whole number that is not negative. */
function count(value: unknown, at: string): number {
  if (!isWhole(value) || value < 0) throw new CardBankError(`${at} is not a count`);
  return value;
}

function readCandidate(value: unknown, at: string): Candidate {
  if (!isRecord(value)) throw new CardBankError(`${at} is not a candidate`);
  const pos = POSITIONS.find((known) => known === value.pos);
  if (pos === undefined) throw new CardBankError(`${at}: unknown position`);
  if (typeof value.home !== "boolean") throw new CardBankError(`${at}: home is not true or false`);
  const opp = OPPONENT_TIERS.find((known) => known === value.opp);
  if (opp === undefined) throw new CardBankError(`${at}: unknown opponent third`);
  const form: unknown = value.form;
  if (!Array.isArray(form) || form.length !== FORM_WEEKS || !form.every(isWhole)) {
    throw new CardBankError(`${at}: form is not ${FORM_WEEKS} gameweeks of points`);
  }
  if (!isWords(value.name)) throw new CardBankError(`${at}: name is empty`);
  if (!isWords(value.club)) throw new CardBankError(`${at}: club is empty`);
  if (!isWhole(value.points)) throw new CardBankError(`${at}: points is not a whole number`);
  const candidate: Candidate = {
    pos,
    home: value.home,
    opp,
    form: form as number[],
    goals: count(value.goals, `${at}.goals`),
    assists: count(value.assists, `${at}.assists`),
    name: value.name,
    club: value.club,
    points: value.points,
  };
  if (value.minutes === undefined) return candidate;
  const minutes = count(value.minutes, `${at}.minutes`);
  if (minutes > 100) throw new CardBankError(`${at}: minutes is more than the whole`);
  return { ...candidate, minutes };
}

function readCard(value: unknown, index: number, from: number, through: number): Card {
  const place = `cards[${index}]`;
  if (!isRecord(value)) throw new CardBankError(`${place} is not a card`);
  if (!isWords(value.id)) throw new CardBankError(`${place}.id is empty`);
  const at = `card ${value.id}`;
  const gw = value.gw;
  if (!isWhole(gw) || gw < from || gw > through) {
    throw new CardBankError(`${at}: its gameweek is outside the bank's`);
  }
  if (!Array.isArray(value.candidates) || value.candidates.length !== CANDIDATE_COUNT) {
    throw new CardBankError(`${at}: a card has ${CANDIDATE_COUNT} candidates`);
  }
  const candidates = (value.candidates as unknown[]).map((candidate, place) =>
    readCandidate(candidate, `${at}.candidates[${place}]`),
  );
  if (new Set(candidates.map((candidate) => candidate.club)).size !== CANDIDATE_COUNT) {
    throw new CardBankError(`${at}: two candidates of one club`);
  }
  if (new Set(candidates.map((candidate) => candidate.points)).size === 1) {
    throw new CardBankError(`${at}: every candidate scored the same`);
  }
  return { id: value.id, gw, candidates };
}

/**
 * The document as a card bank, or a `CardBankError` naming its first fault: a missing field,
 * a position or opponent third the game does not know, a card without three candidates of
 * three clubs, three equal scores, minutes stated for some candidates only, an id used
 * twice, or fewer cards than one round takes.
 */
export function readCardBank(document: unknown): CardBank {
  if (!isRecord(document)) throw new CardBankError("the bank is not an object");
  if (!isWords(document.season)) throw new CardBankError("season is empty");
  const from = document.from_gameweek;
  const through = document.through_gameweek;
  if (!isWhole(from) || from <= FORM_WEEKS) {
    throw new CardBankError(`from_gameweek leaves no ${FORM_WEEKS} gameweeks before it`);
  }
  if (!isWhole(through) || through < from) {
    throw new CardBankError("through_gameweek is before from_gameweek");
  }
  if (!Array.isArray(document.cards)) throw new CardBankError("cards is not a list");
  const cards = (document.cards as unknown[]).map((card, index) =>
    readCard(card, index, from, through),
  );
  if (cards.length < ROUND_SIZE) {
    throw new CardBankError(`the bank holds fewer than ${ROUND_SIZE} cards`);
  }
  const ids = new Set<string>();
  for (const { id } of cards) {
    if (ids.has(id)) throw new CardBankError(`card ${id}: the id is used twice`);
    ids.add(id);
  }
  const stated = new Set(
    cards.flatMap((card) => card.candidates.map((candidate) => candidate.minutes !== undefined)),
  );
  if (stated.size > 1) throw new CardBankError("minutes is stated for some candidates only");
  return { season: document.season, from_gameweek: from, through_gameweek: through, cards };
}

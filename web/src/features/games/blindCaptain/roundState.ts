/**
 * One round as it is played: which card is open and who was given the armband on each. A
 * plain reducer, so the rules are tested without a page: a card takes one pick, the pick
 * opens its names, and the round ends after its last card.
 */
import type { Card } from "./cardBank";

export interface RoundState {
  cards: readonly Card[];
  /** The open card's place in the round. */
  index: number;
  /** One pick per card so far, the open one included once it is made. */
  picks: readonly number[];
  /** The last card's names have been left: the round shows its result. */
  finished: boolean;
}

export type RoundAction = { type: "pick"; candidate: number } | { type: "next" };

export function startRound(cards: readonly Card[]): RoundState {
  return { cards, index: 0, picks: [], finished: false };
}

/** The pick made on the open card, or null while it waits for one. */
export function openPick(state: RoundState): number | null {
  return state.picks[state.index] ?? null;
}

export function roundReducer(state: RoundState, action: RoundAction): RoundState {
  const card = state.cards[state.index];
  if (state.finished || card === undefined) return state;
  const picked = openPick(state);
  switch (action.type) {
    case "pick": {
      const { candidate } = action;
      if (picked !== null) return state;
      if (!Number.isInteger(candidate) || candidate < 0 || candidate >= card.candidates.length) {
        return state;
      }
      return { ...state, picks: [...state.picks, candidate] };
    }
    case "next": {
      if (picked === null) return state;
      if (state.index === state.cards.length - 1) return { ...state, finished: true };
      return { ...state, index: state.index + 1 };
    }
  }
}

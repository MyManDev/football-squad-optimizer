/**
 * One round as it is played: which squad is open, where the guess stands and what was
 * guessed on each. A plain reducer, so the rules are tested without a page: the guess moves
 * inside its range until it is locked, a squad takes one guess, the guess opens its points,
 * and the round ends after its last squad.
 */
import { clampGuess } from "./scoring";
import type { Squad } from "./squadBank";
import { GUESS_START } from "./squadRules";

export interface RoundState {
  squads: readonly Squad[];
  /** The open squad's place in the round. */
  index: number;
  /** Where the guess stands on the open squad. */
  guess: number;
  /** One locked guess per squad so far, the open one included once it is made. */
  guesses: readonly number[];
  /** The last squad's points have been left: the round shows its result. */
  finished: boolean;
}

export type RoundAction =
  | { type: "set"; value: number }
  | { type: "nudge"; by: number }
  | { type: "lock" }
  | { type: "next" }
  /** The way on, whichever it is: locks an open guess, leaves an opened squad. */
  | { type: "onward" };

export function startRound(squads: readonly Squad[]): RoundState {
  return { squads, index: 0, guess: GUESS_START, guesses: [], finished: false };
}

/** The guess locked on the open squad, or null while it waits for one. */
export function lockedGuess(state: RoundState): number | null {
  return state.guesses[state.index] ?? null;
}

export function roundReducer(state: RoundState, action: RoundAction): RoundState {
  if (state.finished || state.squads[state.index] === undefined) return state;
  const locked = lockedGuess(state) !== null;
  switch (action.type) {
    case "set":
      return locked ? state : { ...state, guess: clampGuess(action.value) };
    case "nudge":
      return locked ? state : { ...state, guess: clampGuess(state.guess + action.by) };
    case "lock":
      return locked ? state : { ...state, guesses: [...state.guesses, state.guess] };
    case "next": {
      if (!locked) return state;
      if (state.index === state.squads.length - 1) return { ...state, finished: true };
      return { ...state, index: state.index + 1, guess: GUESS_START };
    }
    case "onward":
      return roundReducer(state, { type: locked ? "next" : "lock" });
  }
}

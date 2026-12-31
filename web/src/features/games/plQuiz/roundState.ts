/**
 * One round as it is played: which question is open, what was answered, and the open
 * question's clock. A plain reducer, so the rules are tested without a page: the clock only
 * runs down while a question waits, a question answered or timed out is locked, time running
 * out counts as wrong, and the round ends after its last question.
 */
import { QUESTION_SECONDS, type QuestionCategory } from "./quizRules";
import type { ShownQuestion } from "./round";

export type Outcome = "right" | "wrong";

/** What the visitor did with the open question: an option's place, or the clock ran out. */
export type Pick = number | "timeout";

export interface RoundState<Category extends string = QuestionCategory> {
  questions: readonly ShownQuestion<Category>[];
  /** The open question's place in the round. */
  index: number;
  /** One outcome per question answered so far, the open one included once it is locked. */
  outcomes: readonly Outcome[];
  /** Null while the open question waits for an answer. */
  picked: Pick | null;
  /** What is left on the open question's clock. It stops where it stood once locked. */
  remainingMs: number;
  /** The last question's result has been left: the round shows its result. */
  finished: boolean;
}

export type RoundAction =
  { type: "tick"; elapsedMs: number } | { type: "pick"; option: number } | { type: "next" };

export const QUESTION_MS = QUESTION_SECONDS * 1000;

export function startRound<Category extends string>(
  questions: readonly ShownQuestion<Category>[],
): RoundState<Category> {
  return {
    questions,
    index: 0,
    outcomes: [],
    picked: null,
    remainingMs: QUESTION_MS,
    finished: false,
  };
}

export function roundReducer<Category extends string>(
  state: RoundState<Category>,
  action: RoundAction,
): RoundState<Category> {
  const question = state.questions[state.index];
  if (state.finished || question === undefined) return state;
  switch (action.type) {
    case "tick": {
      if (state.picked !== null || !(action.elapsedMs > 0)) return state;
      const remainingMs = Math.max(0, state.remainingMs - action.elapsedMs);
      if (remainingMs > 0) return { ...state, remainingMs };
      return { ...state, remainingMs, picked: "timeout", outcomes: [...state.outcomes, "wrong"] };
    }
    case "pick": {
      if (state.picked !== null) return state;
      const { option } = action;
      if (!Number.isInteger(option) || option < 0 || option >= question.tr.options.length) {
        return state;
      }
      const outcome: Outcome = option === question.answer ? "right" : "wrong";
      return { ...state, picked: option, outcomes: [...state.outcomes, outcome] };
    }
    case "next": {
      if (state.picked === null) return state;
      if (state.index === state.questions.length - 1) return { ...state, finished: true };
      return { ...state, index: state.index + 1, picked: null, remainingMs: QUESTION_MS };
    }
  }
}

/** Right answers so far. */
export function scoreOf(state: { outcomes: readonly Outcome[] }): number {
  return state.outcomes.filter((outcome) => outcome === "right").length;
}

/** The whole seconds the clock shows: 15 at the start, 0 only when time has run out. */
export function secondsLeft(remainingMs: number): number {
  return Math.ceil(remainingMs / 1000);
}

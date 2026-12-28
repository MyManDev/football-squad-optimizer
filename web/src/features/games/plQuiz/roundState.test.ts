import { describe, expect, it } from "vitest";

import { sampleBank } from "../../../testSupport/quizBank";
import { showQuestion } from "./round";
import {
  QUESTION_MS,
  roundReducer,
  scoreOf,
  secondsLeft,
  startRound,
  type RoundAction,
  type RoundState,
} from "./roundState";

/** The test bank's ten questions, shown as written. */
const QUESTIONS = sampleBank().questions.map((question) => showQuestion(question, () => 0.99));

const play = (state: RoundState, ...actions: RoundAction[]) => actions.reduce(roundReducer, state);
const right = (state: RoundState): RoundAction => ({
  type: "pick",
  option: state.questions[state.index]!.answer,
});
const wrong = (state: RoundState): RoundAction => ({
  type: "pick",
  option: (state.questions[state.index]!.answer + 1) % 2,
});
const NEXT: RoundAction = { type: "next" };

describe("a round as it is played", () => {
  it("opens on the first question with a full clock", () => {
    expect(startRound(QUESTIONS)).toEqual({
      questions: QUESTIONS,
      index: 0,
      outcomes: [],
      picked: null,
      remainingMs: 15_000,
      finished: false,
    });
    expect(QUESTION_MS).toBe(15_000);
  });

  it("runs the clock down while the question waits", () => {
    const state = play(
      startRound(QUESTIONS),
      { type: "tick", elapsedMs: 100 },
      { type: "tick", elapsedMs: 2400 },
    );
    expect(state.remainingMs).toBe(12_500);
    expect(state.picked).toBeNull();
    expect(state.outcomes).toEqual([]);
  });

  it("counts the question as wrong when the clock runs out, and locks it", () => {
    const timedOut = play(
      startRound(QUESTIONS),
      { type: "tick", elapsedMs: 14_900 },
      { type: "tick", elapsedMs: 100 },
    );
    expect(timedOut).toMatchObject({ remainingMs: 0, picked: "timeout", outcomes: ["wrong"] });
    expect(scoreOf(timedOut)).toBe(0);
    // A pick after the whistle changes nothing, and neither does more time.
    expect(play(timedOut, right(timedOut))).toBe(timedOut);
    expect(play(timedOut, { type: "tick", elapsedMs: 5000 })).toBe(timedOut);
  });

  it("times out on one late tick that passes the whole clock", () => {
    const state = play(startRound(QUESTIONS), { type: "tick", elapsedMs: 60_000 });
    expect(state).toMatchObject({ remainingMs: 0, picked: "timeout", outcomes: ["wrong"] });
  });

  it("locks a pick, right or wrong, and stops the clock where it stood", () => {
    const start = play(startRound(QUESTIONS), { type: "tick", elapsedMs: 4000 });
    const good = play(start, right(start));
    expect(good).toMatchObject({ picked: start.questions[0]!.answer, outcomes: ["right"] });
    const bad = play(start, wrong(start));
    expect(bad).toMatchObject({ outcomes: ["wrong"] });
    expect(bad.picked).not.toBe(start.questions[0]!.answer);
    // The first pick stands: another pick or a tick is dropped.
    expect(play(bad, right(bad))).toBe(bad);
    expect(play(good, { type: "tick", elapsedMs: 9000 })).toBe(good);
    expect(good.remainingMs).toBe(11_000);
  });

  it.each([-1, 1.5, Number.NaN, 4, 99])("drops a pick of option %s", (option) => {
    const start = startRound(QUESTIONS);
    expect(play(start, { type: "pick", option })).toBe(start);
  });

  it("drops an option a two-option question does not have", () => {
    const pair = QUESTIONS.findIndex((question) => question.tr.options.length === 2);
    const start = startRound(QUESTIONS.slice(pair));
    expect(play(start, { type: "pick", option: 2 })).toBe(start);
    expect(play(start, { type: "pick", option: 1 }).picked).toBe(1);
  });

  it.each([0, -50, Number.NaN])("drops a tick of %s milliseconds", (elapsedMs) => {
    const start = startRound(QUESTIONS);
    expect(play(start, { type: "tick", elapsedMs })).toBe(start);
  });

  it("goes on only once the question is locked, to a fresh clock", () => {
    const start = play(startRound(QUESTIONS), { type: "tick", elapsedMs: 3000 });
    expect(play(start, NEXT)).toBe(start);
    const second = play(start, right(start), NEXT);
    expect(second).toMatchObject({
      index: 1,
      picked: null,
      remainingMs: QUESTION_MS,
      outcomes: ["right"],
      finished: false,
    });
  });

  it("ends after its last question, with the score counted", () => {
    let state = startRound(QUESTIONS);
    for (let turn = 0; turn < QUESTIONS.length; turn += 1) {
      // Seven right, the third, seventh and ninth wrong, the ninth by the clock.
      const action: RoundAction =
        turn === 8
          ? { type: "tick", elapsedMs: QUESTION_MS }
          : [2, 6].includes(turn)
            ? wrong(state)
            : right(state);
      state = play(state, action);
      expect(state.finished).toBe(false);
      state = play(state, NEXT);
    }
    expect(state.finished).toBe(true);
    expect(state.index).toBe(QUESTIONS.length - 1);
    expect(scoreOf(state)).toBe(7);
    expect(state.outcomes).toEqual([
      "right",
      "right",
      "wrong",
      "right",
      "right",
      "right",
      "wrong",
      "right",
      "wrong",
      "right",
    ]);
    // A finished round takes nothing more.
    expect(play(state, NEXT, right(state), { type: "tick", elapsedMs: 1000 })).toBe(state);
  });

  it("shows whole seconds: 15 at the start, 0 only at the end", () => {
    expect(secondsLeft(15_000)).toBe(15);
    expect(secondsLeft(14_999)).toBe(15);
    expect(secondsLeft(14_000)).toBe(14);
    expect(secondsLeft(1)).toBe(1);
    expect(secondsLeft(0)).toBe(0);
  });
});

import { describe, expect, it } from "vitest";

import { sampleSquadBank } from "../../../testSupport/squadBank";
import { lockedGuess, roundReducer, startRound, type RoundAction } from "./roundState";
import { GUESS_MAX, GUESS_MIN, GUESS_START } from "./squadRules";

const squads = sampleSquadBank().squads.slice(0, 5);
const play = (...actions: RoundAction[]) => actions.reduce(roundReducer, startRound(squads));

describe("a round as it is played", () => {
  it("opens on its first squad with the guess at the slider's start and nothing locked", () => {
    const state = startRound(squads);
    expect(state).toMatchObject({ index: 0, guess: GUESS_START, guesses: [], finished: false });
    expect(lockedGuess(state)).toBeNull();
  });

  it("moves the guess by the slider and a point at a time by the buttons", () => {
    expect(play({ type: "set", value: 83 }).guess).toBe(83);
    expect(play({ type: "nudge", by: 1 }, { type: "nudge", by: 1 }).guess).toBe(GUESS_START + 2);
    expect(play({ type: "nudge", by: -1 }).guess).toBe(GUESS_START - 1);
  });

  it("keeps the guess a whole number inside the slider", () => {
    expect(play({ type: "set", value: 500 }).guess).toBe(GUESS_MAX);
    expect(play({ type: "set", value: -4 }).guess).toBe(GUESS_MIN);
    expect(play({ type: "set", value: 47.6 }).guess).toBe(48);
    expect(play({ type: "set", value: GUESS_MAX }, { type: "nudge", by: 1 }).guess).toBe(GUESS_MAX);
    expect(play({ type: "set", value: GUESS_MIN }, { type: "nudge", by: -1 }).guess).toBe(
      GUESS_MIN,
    );
  });

  it("locks the guess where it stands, once", () => {
    const state = play({ type: "set", value: 71 }, { type: "lock" });
    expect(lockedGuess(state)).toBe(71);
    expect(state.index).toBe(0);
    // A locked guess does not move, and is not locked again.
    const after = [
      { type: "set", value: 30 } as const,
      { type: "nudge", by: 5 } as const,
      { type: "lock" } as const,
    ].reduce(roundReducer, state);
    expect(after).toBe(state);
  });

  it("does not go on before a guess is locked", () => {
    const state = startRound(squads);
    expect(roundReducer(state, { type: "next" })).toBe(state);
  });

  it("goes on to the next squad with the guess back at the start", () => {
    const state = play({ type: "set", value: 71 }, { type: "lock" }, { type: "next" });
    expect(state).toMatchObject({ index: 1, guess: GUESS_START, guesses: [71], finished: false });
    expect(lockedGuess(state)).toBeNull();
  });

  it("takes the way on as a lock first and a step on after it", () => {
    const locked = play({ type: "set", value: 44 }, { type: "onward" });
    expect(lockedGuess(locked)).toBe(44);
    expect(locked.index).toBe(0);
    expect(roundReducer(locked, { type: "onward" }).index).toBe(1);
  });

  it("ends after its last squad, and takes nothing more", () => {
    let state = startRound(squads);
    for (let turn = 0; turn < 5; turn += 1) {
      state = roundReducer(state, { type: "set", value: 40 + turn });
      state = roundReducer(state, { type: "lock" });
      expect(state.finished).toBe(false);
      state = roundReducer(state, { type: "next" });
    }
    expect(state.finished).toBe(true);
    expect(state.guesses).toEqual([40, 41, 42, 43, 44]);
    expect(state.index).toBe(4);
    expect(roundReducer(state, { type: "onward" })).toBe(state);
    expect(roundReducer(state, { type: "set", value: 99 })).toBe(state);
  });
});

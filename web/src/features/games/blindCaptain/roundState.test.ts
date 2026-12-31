import { describe, expect, it } from "vitest";

import { sampleCardBank } from "../../../testSupport/captainCards";
import {
  openPick,
  roundReducer,
  startRound,
  type RoundAction,
  type RoundState,
} from "./roundState";

const cards = sampleCardBank().cards.slice(0, 5);
const play = (actions: RoundAction[], from: RoundState = startRound(cards)) =>
  actions.reduce(roundReducer, from);
const pick = (candidate: number): RoundAction => ({ type: "pick", candidate });
const next: RoundAction = { type: "next" };

describe("a round as it is played", () => {
  it("starts on its first card with nothing picked", () => {
    const state = startRound(cards);
    expect(state).toEqual({ cards, index: 0, picks: [], finished: false });
    expect(openPick(state)).toBeNull();
  });

  it("takes one pick a card", () => {
    const state = play([pick(1)]);
    expect(state.picks).toEqual([1]);
    expect(openPick(state)).toBe(1);
    expect(play([pick(2)], state)).toBe(state);
  });

  it("drops a pick the card does not offer", () => {
    const start = startRound(cards);
    for (const candidate of [-1, 3, 1.5, Number.NaN]) {
      expect(roundReducer(start, pick(candidate))).toBe(start);
    }
  });

  it("goes on only once the armband is given", () => {
    const start = startRound(cards);
    expect(roundReducer(start, next)).toBe(start);
    const second = play([pick(0), next]);
    expect(second.index).toBe(1);
    expect(openPick(second)).toBeNull();
    expect(second.picks).toEqual([0]);
  });

  it("ends after its last card, and then takes nothing more", () => {
    const moves = cards.flatMap(() => [pick(2), next]);
    const before = play(moves.slice(0, -1));
    expect(before.finished).toBe(false);
    expect(before.index).toBe(4);
    const done = play(moves);
    expect(done.finished).toBe(true);
    expect(done.picks).toEqual([2, 2, 2, 2, 2]);
    expect(roundReducer(done, pick(0))).toBe(done);
    expect(roundReducer(done, next)).toBe(done);
  });
});

/**
 * What LIVE has told the visitor so far, and what a new board adds to it: the plain rules the
 * page's motion follows (`LiveShown.tsx`), apart from React.
 */

import { advanceRecap, lookedAt, recapFrom, type LiveBoard, type LiveRecap } from "./liveBoard";
import { type LiveDuel } from "./liveDuel";
import { readLook } from "./liveLooks";
import {
  duelMotion,
  lookKey,
  lookOf,
  planMotion,
  type DuelLook,
  type LiveLook,
  type MotionPlan,
} from "./liveMotion";
import type { LiveRivalView } from "./LiveView";

/**
 * The rival's side while the board holds the read before: the duel that read drew, or, for a
 * rival whose duel it did not draw (picked, or first read, while the board plays), its room out
 * of sight until the board has played out, so the duel never mixes two reads.
 */
export function heldRival(
  rival: LiveRivalView,
  settled: { rivalId: number | null; rivalBoard: LiveBoard | null; rivalDuel: LiveDuel | null },
): LiveRivalView {
  if (settled.rivalId === rival.entryId && settled.rivalDuel !== null) {
    return { ...rival, board: settled.rivalBoard, duel: settled.rivalDuel, pending: null };
  }
  const room =
    rival.duel !== null && rival.board !== null
      ? { duel: rival.duel, rivalNet: rival.board.net }
      : rival.pending;
  return { ...rival, board: null, duel: null, pending: room };
}

/** What LIVE has told of a member's week: the board drawn, the recap, the look and its motion. */
export interface Told {
  board: LiveBoard | null;
  recap: LiveRecap | null;
  look: LiveLook | null;
  plan: MotionPlan | null;
  /** The look the plan was made from: a duel drawn late for the same read moves from it. */
  from: LiveLook | null;
}

export const onVisibility = (listener: () => void) => {
  document.addEventListener("visibilitychange", listener);
  return () => document.removeEventListener("visibilitychange", listener);
};

export const tabShown = () => document.visibilityState !== "hidden";

/**
 * Where LIVE starts for the board it opens on: from what the visitor last saw of the week, kept
 * in this browser, so a newer board moves what changed since and the recap tells it; from
 * nothing, where nothing was seen.
 */
export function toldAtOpen(board: LiveBoard): Told {
  const kept = readLook(lookKey(board));
  return kept === null
    ? { board: null, recap: null, look: null, plan: null, from: null }
    : { board: null, recap: recapFrom(kept.marks), look: kept.look, plan: null, from: null };
}

/**
 * `drawn` taken in: the recap advanced (cleared first when the visitor looked since), the look,
 * and the read's motion against the look before. A copy of the same read keeps the motion it
 * has; another week has none.
 */
export function tell(told: Told, drawn: LiveBoard, duel: DuelLook | null, clear: boolean): Told {
  const recap = advanceRecap(clear ? lookedAt(told.recap) : told.recap, drawn);
  const look = lookOf(drawn, duel);
  const before = told.look;
  const same = before !== null && before.key === look.key;
  if (same && look.time > before.time) {
    const plan = planMotion(before, look, recap.fresh, told.board === null);
    return { board: drawn, recap, look, plan, from: plan === null ? null : before };
  }
  return same && look.time === before.time
    ? { board: drawn, recap, look, plan: told.plan, from: told.from }
    : { board: drawn, recap, look, plan: null, from: null };
}

/**
 * The duel drawn after its read (the rival answered after the member): the read's plan moves
 * it from the duel the plan's look had, as it moves the rows, where it has no duel yet.
 */
export function duelLate(told: Told, duel: DuelLook | null): MotionPlan | null {
  const { plan, from } = told;
  if (plan === null || plan.duel !== null || from === null) return plan;
  const moves = duelMotion(from.rival, duel);
  return moves === null ? plan : { ...plan, duel: moves };
}

/** The duel as drawn beside `board`, or null while none is: no rival, or one still read. */
export function duelLook(board: LiveBoard, rival: LiveRivalView | null): DuelLook | null {
  if (rival === null || rival.entryId === null || rival.duel === null || rival.board === null) {
    return null;
  }
  return {
    rivalId: rival.entryId,
    rivalNet: rival.board.net,
    memberNet: board.net,
    margin: rival.duel.margin,
  };
}

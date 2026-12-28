/**
 * What PL QUIZ keeps on this device: the questions already seen and the best score. A
 * browser that refuses storage (private mode, a full or blocked store) loses nothing but
 * that memory: every read answers as if nothing was kept and every write is dropped.
 */
import { ROUND_SIZE } from "./quizRules";

export const SEEN_STORAGE_KEY = "squadopt.plQuiz.seen";
export const BEST_STORAGE_KEY = "squadopt.plQuiz.best";

/** The ids of the questions seen on this device; empty when none are kept or readable. */
export function readSeen(): string[] {
  try {
    const kept: unknown = JSON.parse(window.localStorage.getItem(SEEN_STORAGE_KEY) ?? "[]");
    if (!Array.isArray(kept)) return [];
    return (kept as unknown[]).filter((id): id is string => typeof id === "string");
  } catch {
    return [];
  }
}

export function writeSeen(ids: readonly string[]): void {
  try {
    window.localStorage.setItem(SEEN_STORAGE_KEY, JSON.stringify([...new Set(ids)]));
  } catch {
    // A round that is not remembered may ask a question again; nothing else is lost.
  }
}

/** The best score kept, a whole number from 0 to a round's size; null when there is none. */
export function readBest(): number | null {
  try {
    const kept = window.localStorage.getItem(BEST_STORAGE_KEY);
    if (kept === null || !/^\d+$/.test(kept)) return null;
    const score = Number(kept);
    return score <= ROUND_SIZE ? score : null;
  } catch {
    return null;
  }
}

/** Keeps the score when it beats the one kept, and answers with the best of the two. */
export function keepBest(score: number): number {
  const best = Math.max(score, readBest() ?? 0);
  try {
    window.localStorage.setItem(BEST_STORAGE_KEY, String(best));
  } catch {
    // The score still shows on this result; it is only not there next time.
  }
  return best;
}

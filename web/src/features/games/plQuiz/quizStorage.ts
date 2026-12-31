/**
 * What a quiz game keeps on this device: the questions already seen and the best score. A
 * browser that refuses storage (private mode, a full or blocked store) loses nothing but
 * that memory: every read answers as if nothing was kept and every write is dropped.
 *
 * Each game keeps its own, under its own family of keys, so what one game has asked is
 * never counted against another. PL QUIZ's is `squadopt.plQuiz`.
 */
import { ROUND_SIZE } from "./quizRules";

/** One game's memory on this device. */
export interface QuizMemory {
  seenKey: string;
  bestKey: string;
  /** The ids of the questions seen on this device; empty when none are kept or readable. */
  readSeen: () => string[];
  writeSeen: (ids: readonly string[]) => void;
  /** The best score kept, a whole number from 0 to a round's size; null when there is none. */
  readBest: () => number | null;
  /** Keeps the score when it beats the one kept, and answers with the best of the two. */
  keepBest: (score: number) => number;
}

/** The memory of the game whose keys start with `family`, such as `squadopt.plQuiz`. */
export function quizMemory(family: string): QuizMemory {
  const seenKey = `${family}.seen`;
  const bestKey = `${family}.best`;

  function readSeen(): string[] {
    try {
      const kept: unknown = JSON.parse(window.localStorage.getItem(seenKey) ?? "[]");
      if (!Array.isArray(kept)) return [];
      return (kept as unknown[]).filter((id): id is string => typeof id === "string");
    } catch {
      return [];
    }
  }

  function writeSeen(ids: readonly string[]): void {
    try {
      window.localStorage.setItem(seenKey, JSON.stringify([...new Set(ids)]));
    } catch {
      // A round that is not remembered may ask a question again; nothing else is lost.
    }
  }

  function readBest(): number | null {
    try {
      const kept = window.localStorage.getItem(bestKey);
      if (kept === null || !/^\d+$/.test(kept)) return null;
      const score = Number(kept);
      return score <= ROUND_SIZE ? score : null;
    } catch {
      return null;
    }
  }

  function keepBest(score: number): number {
    const best = Math.max(score, readBest() ?? 0);
    try {
      window.localStorage.setItem(bestKey, String(best));
    } catch {
      // The score still shows on this result; it is only not there next time.
    }
    return best;
  }

  return { seenKey, bestKey, readSeen, writeSeen, readBest, keepBest };
}

/** What PL QUIZ keeps. */
export const PL_QUIZ_MEMORY = quizMemory("squadopt.plQuiz");

export const SEEN_STORAGE_KEY = PL_QUIZ_MEMORY.seenKey;
export const BEST_STORAGE_KEY = PL_QUIZ_MEMORY.bestKey;
export const { readSeen, writeSeen, readBest, keepBest } = PL_QUIZ_MEMORY;

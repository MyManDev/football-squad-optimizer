import { useLoadedBank, type BankRead as LoadedBank } from "../useLoadedBank";
import type { QuestionBank } from "./questionBank";

export type BankRead = LoadedBank<QuestionBank>;

/**
 * The question bank as the page waits for it: loading, ready, or failed with a way to ask
 * again. A read that answers after a newer one was asked for, or after the page is gone, is
 * dropped.
 */
export function useQuestionBank(load: () => Promise<QuestionBank>): BankRead & {
  retry: () => void;
} {
  return useLoadedBank(load);
}

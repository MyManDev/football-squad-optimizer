import { useCallback, useEffect, useState } from "react";

import type { QuestionBank } from "./questionBank";

export type BankRead =
  { status: "loading" } | { status: "ready"; bank: QuestionBank } | { status: "failed" };

/**
 * The question bank as the page waits for it: loading, ready, or failed with a way to ask
 * again. A read that answers after a newer one was asked for, or after the page is gone, is
 * dropped.
 */
export function useQuestionBank(load: () => Promise<QuestionBank>): BankRead & {
  retry: () => void;
} {
  const [attempt, setAttempt] = useState(0);
  const [answer, setAnswer] = useState<{ attempt: number; read: BankRead } | null>(null);
  useEffect(() => {
    let wanted = true;
    load().then(
      (bank) => {
        if (wanted) setAnswer({ attempt, read: { status: "ready", bank } });
      },
      () => {
        if (wanted) setAnswer({ attempt, read: { status: "failed" } });
      },
    );
    return () => {
      wanted = false;
    };
  }, [load, attempt]);
  const retry = useCallback(() => setAttempt((count) => count + 1), []);
  const read: BankRead = answer?.attempt === attempt ? answer.read : { status: "loading" };
  return { ...read, retry };
}

import { useCallback, useEffect, useState } from "react";

export type BankRead<Bank> =
  { status: "loading" } | { status: "ready"; bank: Bank } | { status: "failed" };

/**
 * A game's bank as its page waits for it: loading, ready, or failed with a way to ask again.
 * A read that answers after a newer one was asked for, or after the page is gone, is
 * dropped.
 */
export function useLoadedBank<Bank>(load: () => Promise<Bank>): BankRead<Bank> & {
  retry: () => void;
} {
  const [attempt, setAttempt] = useState(0);
  const [answer, setAnswer] = useState<{ attempt: number; read: BankRead<Bank> } | null>(null);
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
  const read: BankRead<Bank> = answer?.attempt === attempt ? answer.read : { status: "loading" };
  return { ...read, retry };
}

/** Where the attempts are kept: the store the host page offers, or else this browser. */
import type { PhoneAttempt } from "./plan";

export interface PhoneStore {
  attempts(phone: string): Promise<PhoneAttempt[]>;
  /** Replaces the attempt of this cell and number. */
  save(phone: string, attempt: PhoneAttempt): Promise<void>;
  describe(phone: string, details: Record<string, unknown>): Promise<void>;
}

declare global {
  interface Window {
    /** Set by the page that hosts the reading, before this page's script runs. */
    phoneStore?: Promise<PhoneStore | null>;
  }
}

export const attemptKey = (attempt: PhoneAttempt) => `${attempt.cell}-a${attempt.attempt}`;

function browserStore(): PhoneStore {
  const prefix = (phone: string) => `phone-reading:${phone}:`;
  return {
    attempts: async (phone) =>
      Object.keys(localStorage)
        .filter((key) => key.startsWith(prefix(phone)))
        .sort()
        .map((key) => JSON.parse(localStorage.getItem(key)!) as PhoneAttempt),
    save: async (phone, attempt) =>
      localStorage.setItem(prefix(phone) + attemptKey(attempt), JSON.stringify(attempt)),
    describe: async () => undefined,
  };
}

export async function openStore(): Promise<PhoneStore> {
  return (await window.phoneStore) ?? browserStore();
}

/** A write that fails is tried again, so a short loss of signal costs no attempt. */
export async function saved(write: () => Promise<void>, waits = [1, 3, 10, 30]): Promise<void> {
  for (const wait of waits) {
    try {
      return await write();
    } catch {
      await new Promise((done) => setTimeout(done, wait * 1000));
    }
  }
  return write();
}

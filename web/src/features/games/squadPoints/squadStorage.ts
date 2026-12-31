/**
 * What KAÇ PUAN? keeps on this device: the squads already seen. A browser that refuses
 * storage (private mode, a full or blocked store) loses nothing but that memory: the read
 * answers as if nothing was kept and the write is dropped.
 */
export const SEEN_STORAGE_KEY = "squadopt.squadPoints.seen";

/** The ids of the squads seen on this device; empty when none are kept or readable. */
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
    // A round that is not remembered may show a squad again; nothing else is lost.
  }
}

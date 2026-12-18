/**
 * FPL's newest word on every player (the forwarder's `fpl_players_v1`), read once for the whole
 * page and kept ten minutes, as the forwarder keeps it. A read that gives nothing stands for a
 * minute, so a forwarder that is down or not yet deployed is asked once for the page and its
 * plan, not once for each; until a read succeeds the page shows the published tree's numbers
 * and flags nothing.
 */

import { useEffect, useState } from "react";

import { forwarder } from "../forwarder/client";
import type { FplPlayers } from "../forwarder/documents";

/** How long one read stands for the whole site: the forwarder's own copy lives as long. */
export const LIVE_PLAYERS_FRESH_MS = 10 * 60 * 1000;

/** How long a read that gave nothing stands before the next one asks again. */
export const LIVE_PLAYERS_RETRY_MS = 60 * 1000;

/** How long a plan waits for the read before it solves on the published table alone. */
export const LIVE_PLAYERS_WAIT_MS = 3000;

type Read = () => Promise<FplPlayers | null>;

const defaultRead: Read = async () => {
  const result = await forwarder.players({ lane: "page" });
  return result.ok ? result.document : null;
};

let held: { at: number; value: Promise<FplPlayers | null>; empty: boolean } | null = null;

/**
 * The players document, from the copy read in the last ten minutes, or nothing from a read that
 * gave nothing in the last minute, or a new read.
 */
export function livePlayers(read: Read = defaultRead, now: () => number = Date.now) {
  if (
    held !== null &&
    now() - held.at < (held.empty ? LIVE_PLAYERS_RETRY_MS : LIVE_PLAYERS_FRESH_MS)
  )
    return held.value;
  const value = read().catch(() => null);
  const entry = { at: now(), value, empty: false };
  held = entry;
  void value.then((document) => {
    if (document === null) entry.empty = true;
  });
  return value;
}

/** The players document, or null when it has not come within `ms`. */
export async function livePlayersWithin(
  ms: number = LIVE_PLAYERS_WAIT_MS,
  read: Read = defaultRead,
): Promise<FplPlayers | null> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), ms);
  });
  try {
    return await Promise.race([livePlayers(read), late]);
  } finally {
    clearTimeout(timer);
  }
}

/** Forget the kept copy: for tests. */
export function forgetLivePlayers() {
  held = null;
}

/**
 * The players document for a page: null until the first read answers, then read again when the
 * tab comes back after the copy has aged out.
 */
export function useLivePlayers(read: Read = defaultRead): FplPlayers | null {
  const [document, setDocument] = useState<FplPlayers | null>(null);
  useEffect(() => {
    let alive = true;
    const refresh = () => {
      void livePlayers(read).then((next) => {
        if (alive && next !== null) setDocument(next);
      });
    };
    refresh();
    // Back on the tab: the kept copy if it is still fresh, otherwise a new read.
    const onVisible = () => {
      if (globalThis.document?.visibilityState === "visible") refresh();
    };
    globalThis.document?.addEventListener("visibilitychange", onVisible);
    return () => {
      alive = false;
      globalThis.document?.removeEventListener("visibilitychange", onVisible);
    };
  }, [read]);
  return document;
}

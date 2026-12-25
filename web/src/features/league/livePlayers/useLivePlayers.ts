/** The live players' figures as a page reads them: the hook over the plain reads of `livePlayers.ts`. */

import { useEffect, useState } from "react";
import type { FplPlayers } from "../forwarder/documents";
import type { Read } from "./livePlayers";
import { defaultRead, livePlayers } from "./livePlayers";

/**
 * The players document for a page: null until the first read answers, then read again when the
 * tab comes back after the copy has aged out. Nothing is read while `enabled` is false.
 */
export function useLivePlayers(read: Read = defaultRead, enabled = true): FplPlayers | null {
  const [document, setDocument] = useState<FplPlayers | null>(null);
  useEffect(() => {
    if (!enabled) return;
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
  }, [read, enabled]);
  return document;
}

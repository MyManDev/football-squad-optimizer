import { useEffect, useState } from "react";

import type { ForwarderClient } from "../forwarder/client";

/**
 * The game's own average score for `gameweek`, from the forwarder's events, once FPL calls
 * that week finished; null while it is read, when it cannot be read, before the week is
 * finished, and whenever no week is asked for. Nothing is read without a week.
 */
export function useGameAverage(
  gameweek: number | null,
  source: Partial<Pick<ForwarderClient, "events">> | undefined,
): number | null {
  const [found, setFound] = useState<{ gameweek: number; average: number } | null>(null);
  useEffect(() => {
    if (gameweek === null || source?.events === undefined) return undefined;
    const read = new AbortController();
    source.events({ signal: read.signal }).then(
      (result) => {
        if (read.signal.aborted || !result.ok) return;
        const event = result.document.events.find((row) => row.id === gameweek);
        if (event?.finished === true && Number.isFinite(event.average_entry_score)) {
          setFound({ gameweek, average: event.average_entry_score });
        }
      },
      () => undefined,
    );
    return () => read.abort();
  }, [gameweek, source]);
  return found !== null && found.gameweek === gameweek ? found.average : null;
}

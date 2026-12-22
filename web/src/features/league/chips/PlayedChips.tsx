/**
 * The chips the member has already played, each with its week and what it brought. The picks
 * of those weeks and their points come from the forwarder, one read of each a chip; a chip
 * whose week cannot be read keeps its week and shows no number.
 */

import { useQueries } from "@tanstack/react-query";
import { memo, useMemo } from "react";

import { useLanguage } from "../../../i18n/context";
import { signedPoints } from "../../../lib/format";
import type { FixturesPayload } from "../../fixtures/types";
import type { DevicePlanTableRef } from "../directory";
import { entryBundleQuery, liveWeekQuery } from "../forwarded/reads";
import { useCaptureTable } from "../forwarded/useForwardedReads";
import { LAST_GAMEWEEK } from "../forwarder/documents";
import { LEAGUE_READ } from "../queries";
import type { EntrySquad } from "../types";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { chipPoints, playedChips } from "./chipPoints";
import styles from "./ChipCalendar.module.css";

export const PlayedChips = memo(function PlayedChips({
  squad,
  table: reference,
  fixtures,
}: {
  squad: EntrySquad;
  /** The capture's own table, which names every player of the game. */
  table: DevicePlanTableRef | undefined;
  fixtures: FixturesPayload | null | undefined;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = CHIP_CALENDAR_COPY[language];
  const played = useMemo(() => playedChips(squad), [squad]);
  const counted = reference === undefined ? [] : played.filter(({ name }) => name !== "wildcard");
  const table = useCaptureTable(counted.length > 0 ? reference! : null).data?.payload;
  const bundles = useQueries({
    queries: counted.map(({ gameweek }) => ({
      ...entryBundleQuery(squad.entry.entry_id, Math.min(gameweek + 1, LAST_GAMEWEEK)),
      ...LEAGUE_READ,
    })),
  });
  const weeks = useQueries({
    queries: counted.map(({ gameweek }) => ({
      ...liveWeekQuery(squad.season, gameweek),
      ...LEAGUE_READ,
    })),
  });
  if (played.length === 0) return null;

  const brought = (index: number): number | null => {
    const bundle = bundles[index]?.data?.document;
    const live = weeks[index]?.data;
    return bundle && live && table && fixtures
      ? chipPoints(counted[index]!, bundle, { live, table, fixtures })
      : null;
  };
  return (
    <section className={styles.played} aria-labelledby="played-chips-title">
      <h3 className={styles.playedTitle} id="played-chips-title">
        {copy.playedTitle}
      </h3>
      <ul className={styles.playedList}>
        {played.map((chip) => {
          const index = counted.indexOf(chip);
          const points = brought(index);
          const reading = bundles[index]?.isPending || weeks[index]?.isPending;
          return (
            <li className={styles.playedChip} key={`${chip.name}-${chip.gameweek}`}>
              <span>
                {copy.played(
                  messages.leagueMembers.chipNames[chip.name] ?? chip.name,
                  chip.gameweek,
                )}
              </span>
              <b data-brought={points ? (points > 0 ? "gain" : "loss") : undefined}>
                {points !== null ? signedPoints(points, 0, locale) : reading ? "\u00a0" : "-"}
              </b>
            </li>
          );
        })}
      </ul>
    </section>
  );
});

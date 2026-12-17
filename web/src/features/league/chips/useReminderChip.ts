/**
 * Hands the chip the visitor's own calendar plays this week to the deadline reminder, which
 * names it in the week's notification. Somebody else's calendar, or a browser whose reminder is
 * off, sends nothing.
 */

import { useEffect } from "react";

import { useLanguage } from "../../../i18n/context";
import { reminderStore, sharedPageBrowser } from "../../reminder/reminderStore";
import type { ChipName } from "../chipShape";
import type { ChipCalendar } from "../device/chipCalendar/member";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { useLeagueId } from "../useLeague";

export function useReminderChip(entryId: number, calendar: ChipCalendar | null): void {
  const leagueId = useLeagueId();
  const { language } = useLanguage();
  const own = useLeagueIdentity(leagueId).member?.entryId === entryId;
  const gameweek = calendar?.inputs.weeks[0];
  const played = (Object.entries(calendar?.best ?? {}) as [ChipName, number][]).find(
    ([, week]) => week === gameweek,
  )?.[0];
  useEffect(() => {
    if (!own || gameweek === undefined) return;
    const store = reminderStore(sharedPageBrowser());
    store.tell(
      { leagueId, entryId, language },
      played === undefined ? null : { gameweek, name: played },
    );
  }, [own, leagueId, entryId, language, gameweek, played]);
}

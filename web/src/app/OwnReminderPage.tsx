import { useParams } from "react-router";

import { useClaimedEntry } from "../features/league/identity/useLeagueIdentity";
import type { ReminderBrowser } from "../features/reminder/deadlineReminder";
import { ReminderPage } from "./pages";

/**
 * The reminder's page, told which team the visitor has claimed in the address's league, so the
 * squad news is offered on the visitor's own page only. The page stands outside the league gate,
 * so the claim is read as it is kept.
 */
export function OwnReminderPage({ browser }: { browser?: ReminderBrowser }) {
  const { leagueId } = useParams();
  const claimed = useClaimedEntry(Number(leagueId));
  return <ReminderPage browser={browser} claimed={claimed} />;
}

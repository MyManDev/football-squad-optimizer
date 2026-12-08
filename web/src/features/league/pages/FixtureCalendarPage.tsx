import { useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

import { FixturesPage } from "../../fixtures/FixturesPage";
import { useLeagueIdentity } from "../identity/useLeagueIdentity";
import { leagueKeys } from "../queries";
import type { LeagueViewEnvelope, Scoreboard } from "../types";

/** Join held league flags at the composition boundary, keeping fixtures independent. */
export function FixtureCalendarPage() {
  const { leagueId } = useLeagueIdentity();
  const client = useQueryClient();
  const held = useSyncExternalStore(
    (notify) => client.getQueryCache().subscribe(() => notify()),
    () =>
      leagueId === null
        ? null
        : (client.getQueryData<LeagueViewEnvelope<Scoreboard>>(leagueKeys.scoreboard(leagueId)) ??
          null),
  );
  const payload = held?.payload;
  return (
    <FixturesPage
      heldEvents={
        payload?.league_id === leagueId
          ? { season: payload.season, events: payload.gameweeks }
          : null
      }
    />
  );
}

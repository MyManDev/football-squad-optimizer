import { useQuery } from "@tanstack/react-query";

import type { AdviceClient } from "../advice/adviceClient";
import { CAPABILITIES_READ, leagueKeys } from "../queries";
import type { EntrySquad } from "../types";

/** Restoring unfinished work requires a current release decision, even with a warm cache. */
export function useRestoredPlanCapabilities(
  client: AdviceClient,
  origin: string,
  publicTeams: boolean,
  squad: EntrySquad,
  enabled: boolean,
) {
  return useQuery({
    queryKey: leagueKeys.restoredPlanCapabilities(origin, publicTeams, squad),
    queryFn: async ({ signal }) =>
      (publicTeams
        ? await client.readPublicCapabilities?.(squad.league_id, squad.entry.entry_id, { signal })
        : await client.readCapabilities?.(squad.league_id, { signal })) ?? null,
    enabled: !!origin && enabled,
    ...CAPABILITIES_READ,
    refetchOnMount: "always",
  });
}

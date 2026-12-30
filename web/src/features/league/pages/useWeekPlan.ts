import { useQuery } from "@tanstack/react-query";
import { checkedAdvice } from "../advice/adviceResponse";
import { resolvePublishedAdvice } from "../advice/adviceSelection";
import { entryAdviceKey } from "../advice/adviceKeys";
import { LEAGUE_READ } from "../queries";
import type { EntryAdviceIndex, EntrySquad } from "../types";
import { useLeague } from "../useLeague";

const ONE_WEEK = new URLSearchParams("window=1");

/** A review always compares the original one-week advice, even if the visitor selected
 * another window. The normal selection and this read share a cache key. */
export function useWeekPlan(
  squad: EntrySquad | undefined,
  index: EntryAdviceIndex | null,
  enabled: boolean,
) {
  const { league, tree } = useLeague();
  const entry = squad?.entry.entry_id ?? 0;
  const selected = resolvePublishedAdvice(ONE_WEEK, league.leagueId, entry, index, {
    season: league.season,
    gameweek: league.gameweek,
  });
  const ready =
    enabled &&
    tree.holds.suggestions &&
    selected.status === "ready" &&
    selected.request.window === 1;
  const advice = useQuery({
    queryKey: entryAdviceKey(selected, squad?.source_snapshot_id),
    queryFn: ({ signal }) => tree.entryAdvice(entry, "saf-puan", 1, null, { signal }),
    enabled: ready,
    ...LEAGUE_READ,
    select: (envelope) =>
      checkedAdvice(envelope, {
        ...selected.request,
        managersWord: false,
        top100Weight: 0,
        chip: null,
      }).payload,
  });
  return ready && !advice.isError ? (advice.data ?? null) : null;
}

import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { useMinuteClock } from "../../../lib/useMinuteClock";
import { FIXTURES_QUERY } from "../../fixtures/data";
import { checkedAdvice } from "../advice/adviceResponse";
import { resolvePublishedAdvice } from "../advice/adviceSelection";
import { gameweekDeadline } from "../advice/deadline";
import { useCaptureTable, useEntryBundle, ForwarderRefused } from "../forwarded/reads";
import { liveWeek } from "../forwarder/client";
import { LEAGUE_READ, leagueKeys } from "../queries";
import { useLeague } from "../useLeague";
import type { SuggestionHistory, WeekReview } from "./historyData";
import { recordedReviewPlan } from "./playedReview";
import { scorePlayedReview } from "./scorePlayedReview";

const ONE_WEEK = new URLSearchParams("window=1");

/** A display-only comparison between consecutive deadlines. The published row remains the fallback. */
export function usePlayedReview(history: SuggestionHistory): WeekReview | null {
  const { league, tree, forwarded } = useLeague();
  const { gameweek, season, leagueId } = league;
  const { entry_id: entryId, weeks } = history.payload;
  const row = weeks.find((week) => week.gameweek === gameweek);
  const recordedDeadline = row?.deadline_utc ? Date.parse(row.deadline_utc) : null;
  const [boundary, setBoundary] = useState(recordedDeadline);
  const now = useMinuteClock(Date.now, boundary);
  const candidate =
    !forwarded &&
    league.devicePlan !== undefined &&
    history.payload.season === season &&
    history.payload.league_id === leagueId &&
    row?.status !== "available" &&
    !row?.actual;
  const calendar = useQuery({
    ...FIXTURES_QUERY,
    enabled: candidate && (recordedDeadline === null || now >= recordedDeadline),
    ...LEAGUE_READ,
  });
  const start = gameweekDeadline(calendar.data, season, gameweek);
  const end = gameweekDeadline(calendar.data, season, gameweek + 1);
  const opens = start === null ? recordedDeadline : Date.parse(start);
  const closes = end === null ? null : Date.parse(end);
  const nextBoundary = opens !== null && now < opens ? opens : closes;
  if (boundary !== nextBoundary) setBoundary(nextBoundary);
  const wanted =
    candidate &&
    start !== null &&
    now >= Date.parse(start) &&
    (closes === null ? gameweek === 38 : now < closes);
  const capture = league.devicePlan?.path.split("/")[1];
  const recorded =
    row?.status === "unsettled" &&
    row.recorded_lineup != null &&
    row.advice_snapshot_id === capture;
  const index = useQuery({
    queryKey: leagueKeys.adviceIndex(leagueId, entryId),
    queryFn: () => tree.entryAdviceIndex(entryId),
    enabled: wanted && !recorded,
    ...LEAGUE_READ,
  });
  const selection = useMemo(
    () =>
      resolvePublishedAdvice(ONE_WEEK, leagueId, entryId, index.data?.payload, {
        season,
        gameweek,
      }),
    [leagueId, entryId, index.data, season, gameweek],
  );
  const ready =
    wanted &&
    !recorded &&
    !index.isError &&
    selection.status === "ready" &&
    selection.request.window === 1;
  const advice = useQuery({
    queryKey: leagueKeys.entryAdvice(selection, capture),
    queryFn: ({ signal }) => tree.entryAdvice(entryId, "saf-puan", 1, null, { signal }),
    enabled: ready,
    ...LEAGUE_READ,
  });
  const scoreable = wanted && (recorded || ready);
  const bundle = useEntryBundle(entryId, scoreable ? gameweek : null);
  const read =
    scoreable &&
    !bundle.isError &&
    bundle.data?.ok &&
    bundle.data.document.current_week?.gameweek === gameweek;
  const table = useCaptureTable(read ? league.devicePlan! : null);
  const live = useQuery({
    queryKey: ["played-review-live", season, gameweek],
    queryFn: async ({ signal }) => {
      const answer = await liveWeek(gameweek, { signal });
      if (!answer.ok) throw new ForwarderRefused(answer.reason);
      return answer.document;
    },
    enabled: read === true,
    ...LEAGUE_READ,
  });
  return useMemo(() => {
    if (
      !read ||
      !bundle.data?.ok ||
      (!recorded && (advice.isError || !advice.data)) ||
      table.isError ||
      !table.data ||
      live.isError ||
      !live.data ||
      !calendar.data ||
      table.data.payload.source_snapshot_id !== capture
    )
      return null;
    try {
      const plan = recorded
        ? recordedReviewPlan(history, row, table.data.payload)
        : checkedAdvice(advice.data, {
            ...selection.request,
            managersWord: false,
            top100Weight: 0,
            chip: null,
          }).payload;
      if (!plan) return null;
      return scorePlayedReview(
        row,
        plan,
        recorded ? `history/${entryId}.json` : selection.path!,
        bundle.data.document,
        live.data,
        table.data.payload,
        calendar.data,
      );
    } catch {
      return null;
    }
  }, [
    read,
    row,
    selection,
    bundle.data,
    advice.isError,
    advice.data,
    table.isError,
    table.data,
    live.isError,
    live.data,
    calendar.data,
    capture,
    history,
    recorded,
    entryId,
  ]);
}
